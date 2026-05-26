import fs from 'node:fs';
import path from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import type {
  ChunkRecord,
  CompanyKbConfig,
  DocumentRecord,
  RepositoryRecord,
  SearchFilters
} from '../types.js';
import { canonicalGitLabBlobUrl } from '../gitlab/url-builder.js';
import { sha256 } from '../utils/hash.js';
import { normalizePosixPath } from '../utils/path.js';
import type { Logger } from '../telemetry/logger.js';

type CountRow = { count: number };
type StatusRow = { last_sync_at: string | null };

export type ChunkSearchRow = ChunkRecord & {
  title: string | null;
  projectPath: string;
  host: string;
  defaultBranch: string;
  webUrl: string;
  rank: number;
};

export type OpenChunkRow = ChunkRecord & {
  title: string | null;
  projectPath: string;
  host: string;
  defaultBranch: string;
  webUrl: string;
};

export class KnowledgeDatabase {
  readonly dbPath: string;
  private readonly db: DatabaseSync;

  constructor(private readonly config: CompanyKbConfig, private readonly logger: Logger) {
    fs.mkdirSync(config.index.dataDir, { recursive: true, mode: 0o700 });
    this.dbPath = path.join(config.index.dataDir, 'company-kb.sqlite');
    this.db = new DatabaseSync(this.dbPath);
    this.db.exec('PRAGMA journal_mode = WAL');
    this.db.exec('PRAGMA foreign_keys = ON');
    this.migrate();
  }

  close(): void {
    this.db.close();
  }

  upsertRepository(repo: RepositoryRecord): void {
    this.db
      .prepare(
        `INSERT INTO repositories (
          id, host, project_id, project_path, default_branch, clone_url, web_url, local_path,
          head_sha, last_sync_at, accessible
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
          host=excluded.host,
          project_id=excluded.project_id,
          project_path=excluded.project_path,
          default_branch=excluded.default_branch,
          clone_url=excluded.clone_url,
          web_url=excluded.web_url,
          local_path=excluded.local_path,
          head_sha=excluded.head_sha,
          last_sync_at=excluded.last_sync_at,
          accessible=excluded.accessible`
      )
      .run(
        repo.id,
        repo.host,
        repo.projectId,
        repo.projectPath,
        repo.defaultBranch,
        repo.cloneUrl,
        repo.webUrl,
        repo.localPath,
        repo.headSha,
        repo.lastSyncAt,
        repo.accessible ? 1 : 0
      );
  }

  markRepositoryInaccessible(repositoryId: string): void {
    this.db.prepare('UPDATE repositories SET accessible = 0 WHERE id = ?').run(repositoryId);
    this.deleteRepositoryContent(repositoryId);
  }

  listRepositories(): RepositoryRecord[] {
    const rows = this.db.prepare('SELECT * FROM repositories ORDER BY project_path').all() as DbRepositoryRow[];
    return rows.map(rowToRepository);
  }

  getRepositoryByProject(projectPath: string): RepositoryRecord | null {
    const row = this.db.prepare('SELECT * FROM repositories WHERE project_path = ?').get(projectPath) as DbRepositoryRow | undefined;
    return row ? rowToRepository(row) : null;
  }

  getRepository(repositoryId: string): RepositoryRecord | null {
    const row = this.db.prepare('SELECT * FROM repositories WHERE id = ?').get(repositoryId) as DbRepositoryRow | undefined;
    return row ? rowToRepository(row) : null;
  }

  replaceDocument(document: DocumentRecord, chunks: ChunkRecord[]): void {
    this.transaction(() => {
      this.deleteDocumentByPath(document.repositoryId, document.path);
      this.db
        .prepare(
          `INSERT INTO documents (
            id, repository_id, path, commit_sha, blob_sha, title, frontmatter_json,
            line_count, size_bytes, last_commit_at, canonical_url, indexed_at
          ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
        )
        .run(
          document.id,
          document.repositoryId,
          document.path,
          document.commitSha,
          document.blobSha,
          document.title,
          document.frontmatterJson,
          document.lineCount,
          document.sizeBytes,
          document.lastCommitAt,
          document.canonicalUrl,
          document.indexedAt
        );

      const chunkInsert = this.db.prepare(
        `INSERT INTO chunks (
          id, document_id, repository_id, path, commit_sha, heading_path, line_start, line_end,
          content, content_hash, token_count, metadata_json, embedding_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
      );
      const ftsInsert = this.db.prepare(
        `INSERT INTO chunks_fts (chunk_id, title, heading_path, content, project_path, path)
         VALUES (?, ?, ?, ?, ?, ?)`
      );
      const repository = this.getRepository(document.repositoryId);
      for (const chunk of chunks) {
        chunkInsert.run(
          chunk.id,
          chunk.documentId,
          chunk.repositoryId,
          chunk.path,
          chunk.commitSha,
          chunk.headingPath,
          chunk.lineStart,
          chunk.lineEnd,
          chunk.content,
          chunk.contentHash,
          chunk.tokenCount,
          chunk.metadataJson,
          chunk.embeddingId
        );
        ftsInsert.run(chunk.id, document.title, chunk.headingPath, chunk.content, repository?.projectPath ?? '', chunk.path);
      }
    });
  }

  deleteDocumentByPath(repositoryId: string, filePath: string): void {
    const rows = this.db
      .prepare('SELECT id FROM chunks WHERE repository_id = ? AND path = ?')
      .all(repositoryId, normalizePosixPath(filePath)) as Array<{ id: string }>;
    const ftsDelete = this.db.prepare('DELETE FROM chunks_fts WHERE chunk_id = ?');
    for (const row of rows) ftsDelete.run(row.id);
    this.db.prepare('DELETE FROM chunks WHERE repository_id = ? AND path = ?').run(repositoryId, normalizePosixPath(filePath));
    this.db.prepare('DELETE FROM documents WHERE repository_id = ? AND path = ?').run(repositoryId, normalizePosixPath(filePath));
  }

  keywordSearch(query: string, filters: SearchFilters, limit: number): ChunkSearchRow[] {
    const ftsQuery = toFtsQuery(query);
    if (!ftsQuery) return [];

    const conditions = ['chunks_fts MATCH ?'];
    const params: Array<string | number> = [ftsQuery];
    if (filters.project) {
      conditions.push('r.project_path = ?');
      params.push(filters.project);
    }
    if (filters.group) {
      conditions.push('r.project_path LIKE ?');
      params.push(`${escapeLike(filters.group)}/%`);
    }
    if (filters.pathPrefix) {
      conditions.push('c.path LIKE ?');
      params.push(`${escapeLike(normalizePosixPath(filters.pathPrefix))}%`);
    }
    if (filters.updatedAfter) {
      conditions.push('(d.last_commit_at IS NULL OR d.last_commit_at >= ?)');
      params.push(filters.updatedAfter);
    }
    params.push(limit);

    const sql = `
      SELECT
        c.id, c.document_id, c.repository_id, c.path, c.commit_sha, c.heading_path,
        c.line_start, c.line_end, c.content, c.content_hash, c.token_count, c.metadata_json, c.embedding_id,
        d.title,
        r.project_path AS projectPath, r.host, r.default_branch AS defaultBranch, r.web_url AS webUrl,
        bm25(chunks_fts) AS rank
      FROM chunks_fts
      JOIN chunks c ON c.id = chunks_fts.chunk_id
      JOIN documents d ON d.id = c.document_id
      JOIN repositories r ON r.id = c.repository_id
      WHERE ${conditions.join(' AND ')}
      ORDER BY rank ASC
      LIMIT ?`;

    return (this.db.prepare(sql).all(...params) as DbChunkSearchRow[]).map(rowToSearchRow);
  }

  getChunk(chunkId: string): OpenChunkRow | null {
    const row = this.db
      .prepare(
        `SELECT
          c.id, c.document_id, c.repository_id, c.path, c.commit_sha, c.heading_path,
          c.line_start, c.line_end, c.content, c.content_hash, c.token_count, c.metadata_json, c.embedding_id,
          d.title,
          r.project_path AS projectPath, r.host, r.default_branch AS defaultBranch, r.web_url AS webUrl
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        JOIN repositories r ON r.id = c.repository_id
        WHERE c.id = ?`
      )
      .get(chunkId) as DbChunkSearchRow | undefined;
    return row ? rowToSearchRow(row) : null;
  }

  listRecentChanges(days: number, project: string | undefined, limit: number): Array<{
    project: string;
    path: string;
    title: string | null;
    commit: string;
    lastCommitAt: string | null;
    url: string;
  }> {
    const cutoff = new Date(Date.now() - days * 24 * 60 * 60 * 1000).toISOString();
    const conditions = ['(d.last_commit_at IS NULL OR d.last_commit_at >= ?)'];
    const params: Array<string | number> = [cutoff];
    if (project) {
      conditions.push('r.project_path = ?');
      params.push(project);
    }
    params.push(limit);

    const rows = this.db
      .prepare(
        `SELECT r.project_path AS project, d.path, d.title, d.commit_sha AS "commit", d.last_commit_at AS lastCommitAt, d.canonical_url AS url
         FROM documents d
         JOIN repositories r ON r.id = d.repository_id
         WHERE ${conditions.join(' AND ')}
         ORDER BY COALESCE(d.last_commit_at, d.indexed_at) DESC
         LIMIT ?`
      )
      .all(...params) as Array<{
      project: string;
      path: string;
      title: string | null;
      commit: string;
      lastCommitAt: string | null;
      url: string;
    }>;
    return rows;
  }

  statusCounts(): { repositories: number; cloned: number; documents: number; chunks: number; lastSyncAt: string | null } {
    const repositories = (this.db.prepare('SELECT COUNT(*) AS count FROM repositories').get() as CountRow).count;
    const cloned = (this.db.prepare('SELECT COUNT(*) AS count FROM repositories WHERE head_sha IS NOT NULL').get() as CountRow).count;
    const documents = (this.db.prepare('SELECT COUNT(*) AS count FROM documents').get() as CountRow).count;
    const chunks = (this.db.prepare('SELECT COUNT(*) AS count FROM chunks').get() as CountRow).count;
    const last = this.db.prepare('SELECT MAX(last_sync_at) AS last_sync_at FROM repositories').get() as StatusRow;
    return { repositories, cloned, documents, chunks, lastSyncAt: last.last_sync_at };
  }

  private deleteRepositoryContent(repositoryId: string): void {
    this.transaction(() => {
      const chunks = this.db.prepare('SELECT id FROM chunks WHERE repository_id = ?').all(repositoryId) as Array<{ id: string }>;
      const ftsDelete = this.db.prepare('DELETE FROM chunks_fts WHERE chunk_id = ?');
      for (const chunk of chunks) ftsDelete.run(chunk.id);
      this.db.prepare('DELETE FROM chunks WHERE repository_id = ?').run(repositoryId);
      this.db.prepare('DELETE FROM documents WHERE repository_id = ?').run(repositoryId);
    });
  }

  private migrate(): void {
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS repositories (
        id TEXT PRIMARY KEY,
        host TEXT NOT NULL,
        project_id INTEGER,
        project_path TEXT NOT NULL UNIQUE,
        default_branch TEXT NOT NULL,
        clone_url TEXT NOT NULL,
        web_url TEXT NOT NULL,
        local_path TEXT NOT NULL,
        head_sha TEXT,
        last_sync_at TEXT,
        accessible INTEGER NOT NULL DEFAULT 1
      );

      CREATE TABLE IF NOT EXISTS documents (
        id TEXT PRIMARY KEY,
        repository_id TEXT NOT NULL,
        path TEXT NOT NULL,
        commit_sha TEXT NOT NULL,
        blob_sha TEXT,
        title TEXT,
        frontmatter_json TEXT,
        line_count INTEGER,
        size_bytes INTEGER,
        last_commit_at TEXT,
        canonical_url TEXT,
        indexed_at TEXT NOT NULL,
        UNIQUE(repository_id, path, commit_sha),
        FOREIGN KEY(repository_id) REFERENCES repositories(id) ON DELETE CASCADE
      );

      CREATE TABLE IF NOT EXISTS chunks (
        id TEXT PRIMARY KEY,
        document_id TEXT NOT NULL,
        repository_id TEXT NOT NULL,
        path TEXT NOT NULL,
        commit_sha TEXT NOT NULL,
        heading_path TEXT,
        line_start INTEGER,
        line_end INTEGER,
        content TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        token_count INTEGER,
        metadata_json TEXT,
        embedding_id TEXT,
        FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE,
        FOREIGN KEY(repository_id) REFERENCES repositories(id) ON DELETE CASCADE
      );

      CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
        chunk_id UNINDEXED,
        title,
        heading_path,
        content,
        project_path,
        path
      );

      CREATE INDEX IF NOT EXISTS idx_documents_repository_path ON documents(repository_id, path);
      CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id);
      CREATE INDEX IF NOT EXISTS idx_chunks_repository_path ON chunks(repository_id, path);
    `);
    this.logger.debug('SQLite schema ready', { dbPath: this.dbPath });
  }

  private transaction(fn: () => void): void {
    this.db.exec('BEGIN IMMEDIATE');
    try {
      fn();
      this.db.exec('COMMIT');
    } catch (error) {
      this.db.exec('ROLLBACK');
      throw error;
    }
  }
}

type DbRepositoryRow = {
  id: string;
  host: string;
  project_id: number | null;
  project_path: string;
  default_branch: string;
  clone_url: string;
  web_url: string;
  local_path: string;
  head_sha: string | null;
  last_sync_at: string | null;
  accessible: number;
};

type DbChunkSearchRow = {
  id: string;
  document_id: string;
  repository_id: string;
  path: string;
  commit_sha: string;
  heading_path: string | null;
  line_start: number;
  line_end: number;
  content: string;
  content_hash: string;
  token_count: number;
  metadata_json: string | null;
  embedding_id: string | null;
  title: string | null;
  projectPath: string;
  host: string;
  defaultBranch: string;
  webUrl: string;
  rank: number;
};

function rowToRepository(row: DbRepositoryRow): RepositoryRecord {
  return {
    id: row.id,
    host: row.host,
    projectId: row.project_id,
    projectPath: row.project_path,
    defaultBranch: row.default_branch,
    cloneUrl: row.clone_url,
    webUrl: row.web_url,
    localPath: row.local_path,
    headSha: row.head_sha,
    lastSyncAt: row.last_sync_at,
    accessible: row.accessible === 1
  };
}

function rowToSearchRow(row: DbChunkSearchRow): ChunkSearchRow {
  return {
    id: row.id,
    documentId: row.document_id,
    repositoryId: row.repository_id,
    path: row.path,
    commitSha: row.commit_sha,
    headingPath: row.heading_path,
    lineStart: row.line_start,
    lineEnd: row.line_end,
    content: row.content,
    contentHash: row.content_hash,
    tokenCount: row.token_count,
    metadataJson: row.metadata_json,
    embeddingId: row.embedding_id,
    title: row.title,
    projectPath: row.projectPath,
    host: row.host,
    defaultBranch: row.defaultBranch,
    webUrl: row.webUrl,
    rank: row.rank
  };
}

function toFtsQuery(query: string): string {
  const terms = query
    .toLowerCase()
    .match(/[a-z0-9][a-z0-9_.-]{1,}/g)
    ?.slice(0, 12);
  if (!terms?.length) return '';
  return terms.map(term => `"${term.replaceAll('"', '""')}"*`).join(' OR ');
}

function escapeLike(value: string): string {
  return value.replaceAll('%', '\\%').replaceAll('_', '\\_');
}

export function documentId(repositoryId: string, filePath: string, commitSha: string): string {
  return `doc_${sha256(`${repositoryId}:${normalizePosixPath(filePath)}:${commitSha}`).slice(0, 32)}`;
}

export function chunkId(repositoryId: string, filePath: string, commitSha: string, lineStart: number, lineEnd: number, content: string): string {
  return `chunk_${sha256(`${repositoryId}:${normalizePosixPath(filePath)}:${commitSha}:${lineStart}:${lineEnd}:${content}`).slice(0, 32)}`;
}

export function makeDocumentRecord(params: {
  repo: RepositoryRecord;
  filePath: string;
  commitSha: string;
  blobSha: string | null;
  title: string | null;
  frontmatter: Record<string, unknown>;
  lineCount: number;
  sizeBytes: number;
  lastCommitAt: string | null;
}): DocumentRecord {
  const id = documentId(params.repo.id, params.filePath, params.commitSha);
  return {
    id,
    repositoryId: params.repo.id,
    path: normalizePosixPath(params.filePath),
    commitSha: params.commitSha,
    blobSha: params.blobSha,
    title: params.title,
    frontmatterJson: JSON.stringify(params.frontmatter),
    lineCount: params.lineCount,
    sizeBytes: params.sizeBytes,
    lastCommitAt: params.lastCommitAt,
    canonicalUrl: canonicalGitLabBlobUrl(params.repo, params.filePath, params.commitSha),
    indexedAt: new Date().toISOString()
  };
}
