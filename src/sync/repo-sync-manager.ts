import fs from 'node:fs';
import path from 'node:path';
import { minimatch } from 'minimatch';
import type { CompanyKbConfig, GitLabProject, RepositoryRecord, SyncScope, SyncSummary } from '../types.js';
import { resolveGitLabAuth, gitHttpEnv } from '../auth/gitlab-auth.js';
import { GitLabClient } from '../gitlab/client.js';
import { parseMarkdown, materializeChunkRecords } from '../indexer/markdown-parser.js';
import { makeDocumentRecord, type KnowledgeDatabase } from '../storage/sqlite.js';
import type { Logger } from '../telemetry/logger.js';
import { CompanyKbError, toSafeError } from '../utils/errors.js';
import { sha256, shortHash } from '../utils/hash.js';
import { encodeProjectPath, isMarkdownPath, normalizePosixPath, slugHost } from '../utils/path.js';
import { runGit } from './git.js';
import { LockManager } from './lock-manager.js';

type SyncOptions = {
  scope: SyncScope;
  project?: string;
  force?: boolean;
};

export class RepoSyncManager {
  private readonly gitlab: GitLabClient;
  private readonly locks = new LockManager();

  constructor(
    private readonly config: CompanyKbConfig,
    private readonly db: KnowledgeDatabase,
    private readonly logger: Logger
  ) {
    this.gitlab = new GitLabClient(config);
  }

  async sync(options: SyncOptions): Promise<SyncSummary> {
    const startedAt = new Date().toISOString();
    const summary: SyncSummary = {
      status: 'ok',
      startedAt,
      finishedAt: startedAt,
      repositoriesChecked: 0,
      repositoriesUpdated: 0,
      filesIndexed: 0,
      filesDeleted: 0,
      errors: []
    };

    try {
      const projects = await this.discoverProjects(options);
      for (const project of projects) {
        summary.repositoriesChecked += 1;
        try {
          const result = await this.syncProject(project, options.force ?? false);
          if (result.updated) summary.repositoriesUpdated += 1;
          summary.filesIndexed += result.filesIndexed;
          summary.filesDeleted += result.filesDeleted;
        } catch (error) {
          const safe = toSafeError(error);
          summary.errors.push({ project: project.pathWithNamespace, ...safe });
          this.logger.error('Repository sync failed', { project: project.pathWithNamespace, error: safe });
        }
      }
    } catch (error) {
      summary.errors.push(toSafeError(error));
    }

    summary.status = summary.errors.length === 0 ? 'ok' : summary.repositoriesChecked > summary.errors.length ? 'partial' : 'error';
    summary.finishedAt = new Date().toISOString();
    this.logger.info('Sync finished', summary);
    return summary;
  }

  private async discoverProjects(options: SyncOptions): Promise<GitLabProject[]> {
    const allowlist = this.config.repositories.allowlist;
    if (options.scope === 'project' && options.project) {
      return [await this.gitlab.getProject(options.project)];
    }

    if (this.config.repositories.discovery.mode === 'explicit') {
      const paths = allowlist.filter(path => !options.project || path === options.project);
      return Promise.all(paths.map(project => this.gitlab.getProject(project)));
    }

    const discovered: GitLabProject[] = [];
    for (const group of this.config.repositories.discovery.groups) {
      discovered.push(...(await this.gitlab.listGroupProjects(group, this.config.repositories.discovery.includeSubgroups)));
    }

    return discovered.filter(project => this.projectAllowed(project));
  }

  private projectAllowed(project: GitLabProject): boolean {
    if (!this.config.repositories.discovery.includeArchived && project.archived) return false;
    if (this.config.repositories.allowlist.length > 0 && !this.config.repositories.allowlist.includes(project.pathWithNamespace)) {
      return false;
    }
    for (const pattern of this.config.repositories.exclude) {
      if (minimatch(project.pathWithNamespace, pattern, { dot: true })) return false;
    }
    return true;
  }

  private async syncProject(project: GitLabProject, force: boolean): Promise<{ updated: boolean; filesIndexed: number; filesDeleted: number }> {
    if (!this.projectAllowed(project)) {
      return { updated: false, filesIndexed: 0, filesDeleted: 0 };
    }

    const repo = this.toRepositoryRecord(project);
    const lockName = shortHash(repo.projectPath);
    return this.locks.withLock(path.join(this.config.index.dataDir, 'locks'), lockName, async () => {
      const auth = resolveGitLabAuth(this.config, { requireToken: this.config.gitlab.auth.mode === 'env' });
      const env = gitHttpEnv(this.config, auth);
      fs.mkdirSync(path.dirname(repo.localPath), { recursive: true, mode: 0o700 });

      let oldSha = repo.headSha;
      let cloned = false;
      if (!fs.existsSync(path.join(repo.localPath, '.git'))) {
        await this.cloneRepository(repo, env);
        cloned = true;
      } else {
        oldSha = await this.safeRevParse(repo.localPath);
        await runGit(['fetch', '--depth', String(this.config.sync.depth), 'origin', repo.defaultBranch], { cwd: repo.localPath, env });
        await runGit(['checkout', '-B', repo.defaultBranch, 'FETCH_HEAD'], { cwd: repo.localPath, env });
      }

      const newSha = await this.safeRevParse(repo.localPath);
      if (!newSha) {
        throw new CompanyKbError('GIT_HEAD_MISSING', 'Unable to determine repository HEAD after sync.', {
          safeDetails: repo.localPath
        });
      }
      const updatedRepo = { ...repo, headSha: newSha, lastSyncAt: new Date().toISOString(), accessible: true };
      this.db.upsertRepository(updatedRepo);

      if (!force && !cloned && oldSha === newSha) {
        return { updated: false, filesIndexed: 0, filesDeleted: 0 };
      }

      const changed = force || cloned || !oldSha ? await this.listMarkdownFiles(repo.localPath) : await this.changedMarkdownFiles(repo.localPath, oldSha, newSha);
      const indexResult = await this.indexFiles(updatedRepo, changed, newSha);
      return { updated: true, ...indexResult };
    });
  }

  private async cloneRepository(repo: RepositoryRecord, env: NodeJS.ProcessEnv): Promise<void> {
    if (fs.existsSync(repo.localPath)) {
      fs.rmSync(repo.localPath, { recursive: true, force: true });
    }

    const args = ['clone'];
    if (this.config.sync.shallow) {
      args.push('--depth', String(this.config.sync.depth), '--filter=blob:none');
    }
    args.push('--branch', repo.defaultBranch, repo.cloneUrl, repo.localPath);

    await runGit(args, { env });
    if (this.config.sync.sparseCheckout.enabled) {
      try {
        await runGit(['sparse-checkout', 'set', ...this.config.sync.sparseCheckout.patterns], { cwd: repo.localPath, env });
      } catch (error) {
        this.logger.warn('Sparse checkout failed; repository remains shallow clone', {
          project: repo.projectPath,
          error: toSafeError(error)
        });
      }
    }
  }

  private async indexFiles(
    repo: RepositoryRecord,
    changedFiles: Array<{ status: string; path: string }>,
    commitSha: string
  ): Promise<{ filesIndexed: number; filesDeleted: number }> {
    let filesIndexed = 0;
    let filesDeleted = 0;
    for (const changed of changedFiles) {
      const filePath = normalizePosixPath(changed.path);
      if (!isMarkdownPath(filePath) || this.excludedPath(filePath)) continue;

      if (changed.status.startsWith('D')) {
        this.db.deleteDocumentByPath(repo.id, filePath);
        filesDeleted += 1;
        continue;
      }

      const abs = path.join(repo.localPath, filePath);
      if (!fs.existsSync(abs)) continue;
      const stat = fs.statSync(abs);
      if (!stat.isFile() || stat.size > 2 * 1024 * 1024) continue;
      const raw = fs.readFileSync(abs, 'utf8');
      const parsed = parseMarkdown(raw, {
        chunkMaxTokens: this.config.index.chunkMaxTokens,
        chunkOverlapTokens: this.config.index.chunkOverlapTokens,
        minChunkTokens: this.config.index.minChunkTokens
      });
      const lastCommit = await this.lastCommitForFile(repo.localPath, filePath);
      const document = makeDocumentRecord({
        repo,
        filePath,
        commitSha,
        blobSha: sha256(raw),
        title: parsed.title,
        frontmatter: parsed.frontmatter,
        lineCount: parsed.lineCount,
        sizeBytes: stat.size,
        lastCommitAt: lastCommit.date
      });
      const chunks = materializeChunkRecords({ repo, filePath, commitSha, parsed });
      this.db.replaceDocument(document, chunks);
      filesIndexed += 1;
    }
    return { filesIndexed, filesDeleted };
  }

  private async changedMarkdownFiles(repoPath: string, oldSha: string, newSha: string): Promise<Array<{ status: string; path: string }>> {
    try {
      const output = await runGit(['diff', '--name-status', oldSha, newSha, '--', '*.md', '*.mdx', 'README*'], { cwd: repoPath });
      return parseNameStatus(output);
    } catch {
      return this.listMarkdownFiles(repoPath);
    }
  }

  private async listMarkdownFiles(repoPath: string): Promise<Array<{ status: string; path: string }>> {
    const output = await runGit(['ls-files'], { cwd: repoPath });
    return output
      .split('\n')
      .map(line => line.trim())
      .filter(Boolean)
      .filter(isMarkdownPath)
      .map(filePath => ({ status: 'A', path: filePath }));
  }

  private async lastCommitForFile(repoPath: string, filePath: string): Promise<{ sha: string | null; date: string | null }> {
    try {
      const output = await runGit(['log', '-1', '--format=%H%x09%cI', '--', filePath], { cwd: repoPath, timeoutMs: 30000 });
      const [sha, date] = output.split('\t');
      return { sha: sha || null, date: date || null };
    } catch {
      return { sha: null, date: null };
    }
  }

  private async safeRevParse(repoPath: string): Promise<string | null> {
    try {
      return await runGit(['rev-parse', 'HEAD'], { cwd: repoPath, timeoutMs: 30000 });
    } catch {
      return null;
    }
  }

  private toRepositoryRecord(project: GitLabProject): RepositoryRecord {
    const base = new URL(this.config.gitlab.baseUrl);
    const host = base.host;
    const localPath = path.join(this.config.sync.cacheDir, slugHost(host), encodeProjectPath(project.pathWithNamespace), 'worktree');
    return {
      id: `gitlab_${sha256(`${host}:${project.pathWithNamespace}`).slice(0, 32)}`,
      host,
      projectId: project.id,
      projectPath: project.pathWithNamespace,
      defaultBranch: project.defaultBranch,
      cloneUrl: this.config.gitlab.auth.mode === 'ssh-agent' && project.sshUrlToRepo ? project.sshUrlToRepo : project.httpUrlToRepo,
      webUrl: project.webUrl,
      localPath,
      headSha: null,
      lastSyncAt: null,
      accessible: true
    };
  }

  private excludedPath(filePath: string): boolean {
    return this.config.repositories.exclude.some(pattern => minimatch(filePath, pattern, { dot: true }));
  }
}

function parseNameStatus(output: string): Array<{ status: string; path: string }> {
  return output
    .split('\n')
    .map(line => line.trim())
    .filter(Boolean)
    .map(line => {
      const parts = line.split(/\t+/);
      if (parts[0]?.startsWith('R') && parts.length >= 3) {
        return { status: parts[0], path: parts[2] };
      }
      if (parts.length >= 2) {
        return { status: parts[0], path: parts[1] };
      }
      return { status: 'M', path: line };
    });
}
