import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { materializeChunkRecords, parseMarkdown } from '../../src/indexer/markdown-parser.js';
import { KnowledgeDatabase, makeDocumentRecord } from '../../src/storage/sqlite.js';
import { Logger } from '../../src/telemetry/logger.js';
import type { CompanyKbConfig, RepositoryRecord } from '../../src/types.js';

export function createTempDir(prefix = 'company-kb-test-'): string {
  return fs.mkdtempSync(path.join(os.tmpdir(), prefix));
}

export function testConfig(tmp: string, overrides: Partial<CompanyKbConfig> = {}): CompanyKbConfig {
  const base: CompanyKbConfig = {
    configPath: path.join(tmp, 'config.yaml'),
    gitlab: { baseUrl: 'https://gitlab.example.com', auth: { mode: 'env', tokenEnv: 'GITLAB_TOKEN' } },
    repositories: {
      discovery: { mode: 'explicit', groups: [], includeSubgroups: true, includeArchived: false },
      allowlist: ['engineering/platform/runbooks'],
      exclude: []
    },
    sync: {
      cacheDir: path.join(tmp, 'repos'),
      defaultBranchOnly: true,
      shallow: true,
      depth: 1,
      intervalMinutes: 60,
      sparseCheckout: { enabled: true, patterns: ['README*', '**/*.md', '**/*.mdx'] }
    },
    index: {
      dataDir: path.join(tmp, 'index'),
      chunkMaxTokens: 700,
      chunkOverlapTokens: 100,
      minChunkTokens: 80,
      keywordSearch: true,
      semanticSearch: false,
      embedding: { provider: 'disabled', model: 'all-MiniLM-L6-v2' },
      rerank: { enabled: false }
    },
    security: {
      readOnly: true,
      redactSecrets: true,
      maxReturnedChars: 12000,
      allowedUrlHosts: ['gitlab.example.com']
    },
    logging: { level: 'error', logFile: path.join(tmp, 'company-kb.log') }
  };

  return {
    ...base,
    ...overrides,
    gitlab: { ...base.gitlab, ...overrides.gitlab },
    repositories: { ...base.repositories, ...overrides.repositories },
    sync: { ...base.sync, ...overrides.sync },
    index: { ...base.index, ...overrides.index },
    security: { ...base.security, ...overrides.security },
    logging: { ...base.logging, ...overrides.logging }
  };
}

export function testRepo(tmp: string, overrides: Partial<RepositoryRecord> = {}): RepositoryRecord {
  return {
    id: 'repo1',
    host: 'gitlab.example.com',
    projectId: 1,
    projectPath: 'engineering/platform/runbooks',
    defaultBranch: 'main',
    cloneUrl: 'https://gitlab.example.com/engineering/platform/runbooks.git',
    webUrl: 'https://gitlab.example.com/engineering/platform/runbooks',
    localPath: path.join(tmp, 'repo'),
    headSha: '9f31a2c',
    lastSyncAt: '2026-05-20T10:00:00.000Z',
    accessible: true,
    ...overrides
  };
}

export function createDb(config: CompanyKbConfig): KnowledgeDatabase {
  return new KnowledgeDatabase(config, new Logger(config));
}

export function seedMarkdown(params: {
  db: KnowledgeDatabase;
  repo: RepositoryRecord;
  raw: string;
  filePath?: string;
  commitSha?: string;
  lastCommitAt?: string;
}): string[] {
  params.db.upsertRepository(params.repo);
  const filePath = params.filePath ?? 'docs/service-x/rollback.md';
  const commitSha = params.commitSha ?? params.repo.headSha ?? '9f31a2c';
  const parsed = parseMarkdown(params.raw, {
    chunkMaxTokens: 700,
    chunkOverlapTokens: 100,
    minChunkTokens: 80
  });
  const document = makeDocumentRecord({
    repo: params.repo,
    filePath,
    commitSha,
    blobSha: 'blob',
    title: parsed.title,
    frontmatter: parsed.frontmatter,
    lineCount: parsed.lineCount,
    sizeBytes: Buffer.byteLength(params.raw),
    lastCommitAt: params.lastCommitAt ?? '2026-05-20T10:00:00.000Z'
  });
  const chunks = materializeChunkRecords({ repo: params.repo, filePath: document.path, commitSha: document.commitSha, parsed });
  params.db.replaceDocument(document, chunks);
  return chunks.map(chunk => chunk.id);
}

export function writeYamlConfig(config: CompanyKbConfig): void {
  fs.mkdirSync(path.dirname(config.configPath), { recursive: true });
  fs.writeFileSync(
    config.configPath,
    [
      'gitlab:',
      `  baseUrl: "${config.gitlab.baseUrl}"`,
      '  auth:',
      `    mode: "${config.gitlab.auth.mode}"`,
      `    tokenEnv: "${config.gitlab.auth.tokenEnv}"`,
      'repositories:',
      '  discovery:',
      `    mode: "${config.repositories.discovery.mode}"`,
      '  allowlist:',
      ...config.repositories.allowlist.map(project => `    - "${project}"`),
      'sync:',
      `  cacheDir: "${escapeYamlPath(config.sync.cacheDir)}"`,
      'index:',
      `  dataDir: "${escapeYamlPath(config.index.dataDir)}"`,
      'security:',
      '  readOnly: true',
      '  redactSecrets: true',
      'logging:',
      '  level: "error"',
      `  logFile: "${escapeYamlPath(config.logging.logFile)}"`
    ].join('\n')
  );
}

function escapeYamlPath(value: string): string {
  return value.replaceAll('\\', '\\\\').replaceAll('"', '\\"');
}
