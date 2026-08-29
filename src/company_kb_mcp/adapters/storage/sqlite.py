from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from company_kb_mcp.adapters.indexing.markdown import document_id
from company_kb_mcp.adapters.telemetry.logger import Logger
from company_kb_mcp.domain.citations import canonical_gitlab_blob_url
from company_kb_mcp.domain.models import ChunkRecord, CompanyKbConfig, DocumentRecord, RepositoryRecord, SearchFilters
from company_kb_mcp.domain.utils import normalize_posix_path, sha256
from company_kb_mcp.ports.document_store import DocumentStorePort


@dataclass(frozen=True)
class ChunkSearchRow(ChunkRecord):
    title: str | None = None
    project_path: str = ""
    host: str = ""
    default_branch: str = ""
    web_url: str = ""
    rank: float = 0.0


class SQLiteDocumentStore(DocumentStorePort):
    def __init__(self, config: CompanyKbConfig, logger: Logger) -> None:
        Path(config.index.data_dir).mkdir(parents=True, exist_ok=True)
        self.db_path = str(Path(config.index.data_dir) / "company-kb.sqlite")
        self._logger = logger
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def close(self) -> None:
        self._conn.close()

    def upsert_repository(self, repo: RepositoryRecord) -> None:
        self._conn.execute(
            """
            INSERT INTO repositories (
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
              accessible=excluded.accessible
            """,
            (
                repo.id,
                repo.host,
                repo.project_id,
                repo.project_path,
                repo.default_branch,
                repo.clone_url,
                repo.web_url,
                repo.local_path,
                repo.head_sha,
                repo.last_sync_at,
                1 if repo.accessible else 0,
            ),
        )
        self._conn.commit()

    def mark_repository_inaccessible(self, repository_id: str) -> None:
        with self._conn:
            self._conn.execute("UPDATE repositories SET accessible = 0 WHERE id = ?", (repository_id,))
            self._delete_repository_content(repository_id)

    def delete_repository(self, repository_id: str) -> None:
        with self._conn:
            self._delete_repository_content(repository_id)
            self._conn.execute("DELETE FROM repositories WHERE id = ?", (repository_id,))

    def list_repositories(self) -> list[RepositoryRecord]:
        rows = self._conn.execute("SELECT * FROM repositories ORDER BY project_path").fetchall()
        return [_row_to_repository(row) for row in rows]

    def list_repository_summaries(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT
              r.id, r.host, r.project_path, r.default_branch, r.web_url, r.local_path, r.head_sha,
              r.last_sync_at, r.accessible,
              COALESCE(d.documents, 0) AS documents,
              COALESCE(c.chunks, 0) AS chunks
            FROM repositories r
            LEFT JOIN (
              SELECT repository_id, COUNT(*) AS documents
              FROM documents
              GROUP BY repository_id
            ) d ON d.repository_id = r.id
            LEFT JOIN (
              SELECT repository_id, COUNT(*) AS chunks
              FROM chunks
              GROUP BY repository_id
            ) c ON c.repository_id = r.id
            ORDER BY r.project_path
            """
        ).fetchall()
        return [
            {
                "id": row["id"],
                "host": row["host"],
                "project": row["project_path"],
                "defaultBranch": row["default_branch"],
                "webUrl": row["web_url"],
                "localPath": row["local_path"],
                "headSha": row["head_sha"],
                "lastSyncAt": row["last_sync_at"],
                "accessible": bool(row["accessible"]),
                "documents": int(row["documents"]),
                "chunks": int(row["chunks"]),
            }
            for row in rows
        ]

    def get_repository_by_project(self, project_path: str) -> RepositoryRecord | None:
        row = self._conn.execute("SELECT * FROM repositories WHERE project_path = ?", (project_path,)).fetchone()
        return _row_to_repository(row) if row else None

    def get_repository(self, repository_id: str) -> RepositoryRecord | None:
        row = self._conn.execute("SELECT * FROM repositories WHERE id = ?", (repository_id,)).fetchone()
        return _row_to_repository(row) if row else None

    def replace_document(self, document: DocumentRecord, chunks: list[ChunkRecord]) -> None:
        repository = self.get_repository(document.repository_id)
        with self._conn:
            self.delete_document_by_path(document.repository_id, document.path, commit=False)
            self._conn.execute(
                """
                INSERT INTO documents (
                  id, repository_id, path, commit_sha, blob_sha, title, frontmatter_json,
                  line_count, size_bytes, last_commit_at, canonical_url, indexed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document.id,
                    document.repository_id,
                    document.path,
                    document.commit_sha,
                    document.blob_sha,
                    document.title,
                    document.frontmatter_json,
                    document.line_count,
                    document.size_bytes,
                    document.last_commit_at,
                    document.canonical_url,
                    document.indexed_at,
                ),
            )
            for chunk in chunks:
                self._conn.execute(
                    """
                    INSERT INTO chunks (
                      id, document_id, repository_id, path, commit_sha, heading_path, line_start, line_end,
                      content, content_hash, token_count, metadata_json, embedding_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chunk.id,
                        chunk.document_id,
                        chunk.repository_id,
                        chunk.path,
                        chunk.commit_sha,
                        chunk.heading_path,
                        chunk.line_start,
                        chunk.line_end,
                        chunk.content,
                        chunk.content_hash,
                        chunk.token_count,
                        chunk.metadata_json,
                        chunk.embedding_id,
                    ),
                )
                self._conn.execute(
                    """
                    INSERT INTO chunks_fts (chunk_id, title, heading_path, content, project_path, path)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chunk.id,
                        document.title,
                        chunk.heading_path,
                        chunk.content,
                        repository.project_path if repository else "",
                        chunk.path,
                    ),
                )

    def delete_document_by_path(self, repository_id: str, file_path: str, *, commit: bool = True) -> None:
        normalized = normalize_posix_path(file_path)
        rows = self._conn.execute(
            "SELECT id FROM chunks WHERE repository_id = ? AND path = ?",
            (repository_id, normalized),
        ).fetchall()
        for row in rows:
            self._conn.execute("DELETE FROM chunks_fts WHERE chunk_id = ?", (row["id"],))
        self._conn.execute("DELETE FROM chunks WHERE repository_id = ? AND path = ?", (repository_id, normalized))
        self._conn.execute("DELETE FROM documents WHERE repository_id = ? AND path = ?", (repository_id, normalized))
        if commit:
            self._conn.commit()

    def keyword_search(self, query: str, filters: SearchFilters, limit: int) -> list[ChunkSearchRow]:
        fts_query = _to_fts_query(query)
        if not fts_query:
            return []
        conditions = ["chunks_fts MATCH ?"]
        params: list[Any] = [fts_query]
        if filters.project:
            conditions.append("r.project_path = ?")
            params.append(filters.project)
        if filters.group:
            conditions.append("r.project_path LIKE ? ESCAPE '\\'")
            params.append(f"{_escape_like(filters.group)}/%")
        if filters.path_prefix:
            conditions.append("c.path LIKE ? ESCAPE '\\'")
            params.append(f"{_escape_like(normalize_posix_path(filters.path_prefix))}%")
        if filters.updated_after:
            conditions.append("d.last_commit_at IS NOT NULL AND d.last_commit_at >= ?")
            params.append(filters.updated_after)
        for tag in filters.tags:
            conditions.append("c.metadata_json LIKE ? ESCAPE '\\'")
            params.append(f'%"{_escape_like(tag)}"%')
        sql_limit = limit * 5 if filters.tags else limit
        params.append(sql_limit)

        rows = self._conn.execute(
            f"""
            SELECT
              c.id, c.document_id, c.repository_id, c.path, c.commit_sha, c.heading_path,
              c.line_start, c.line_end, c.content, c.content_hash, c.token_count, c.metadata_json, c.embedding_id,
              d.title,
              r.project_path AS project_path, r.host, r.default_branch, r.web_url,
              bm25(chunks_fts) AS rank
            FROM chunks_fts
            JOIN chunks c ON c.id = chunks_fts.chunk_id
            JOIN documents d ON d.id = c.document_id
            JOIN repositories r ON r.id = c.repository_id
            WHERE {" AND ".join(conditions)}
            ORDER BY rank ASC
            LIMIT ?
            """,
            params,
        ).fetchall()
        results = [_row_to_search_row(row) for row in rows]
        if filters.tags:
            results = [row for row in results if _matches_tags(row.metadata_json, filters.tags)]
        return results[:limit]

    def get_chunk(self, chunk_id: str) -> ChunkSearchRow | None:
        row = self._conn.execute(
            """
            SELECT
              c.id, c.document_id, c.repository_id, c.path, c.commit_sha, c.heading_path,
              c.line_start, c.line_end, c.content, c.content_hash, c.token_count, c.metadata_json, c.embedding_id,
              d.title,
              r.project_path AS project_path, r.host, r.default_branch, r.web_url,
              0.0 AS rank
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            JOIN repositories r ON r.id = c.repository_id
            WHERE c.id = ?
            """,
            (chunk_id,),
        ).fetchone()
        return _row_to_search_row(row) if row else None

    def get_chunks(self, chunk_ids: list[str]) -> list[ChunkSearchRow]:
        if not chunk_ids:
            return []
        placeholders = ", ".join("?" for _ in chunk_ids)
        rows = self._conn.execute(
            f"""
            SELECT
              c.id, c.document_id, c.repository_id, c.path, c.commit_sha, c.heading_path,
              c.line_start, c.line_end, c.content, c.content_hash, c.token_count, c.metadata_json, c.embedding_id,
              d.title,
              r.project_path AS project_path, r.host, r.default_branch, r.web_url,
              0.0 AS rank
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            JOIN repositories r ON r.id = c.repository_id
            WHERE c.id IN ({placeholders})
            """,
            chunk_ids,
        ).fetchall()
        by_id = {row["id"]: _row_to_search_row(row) for row in rows}
        return [by_id[chunk_id] for chunk_id in chunk_ids if chunk_id in by_id]

    def list_chunk_ids_for_document_path(self, repository_id: str, file_path: str) -> list[str]:
        normalized = normalize_posix_path(file_path)
        rows = self._conn.execute(
            "SELECT id FROM chunks WHERE repository_id = ? AND path = ?",
            (repository_id, normalized),
        ).fetchall()
        return [row["id"] for row in rows]

    def list_chunk_ids_for_repository(self, repository_id: str) -> list[str]:
        rows = self._conn.execute("SELECT id FROM chunks WHERE repository_id = ?", (repository_id,)).fetchall()
        return [row["id"] for row in rows]

    def list_document_paths_for_repository(self, repository_id: str) -> list[str]:
        rows = self._conn.execute(
            "SELECT path FROM documents WHERE repository_id = ? ORDER BY path",
            (repository_id,),
        ).fetchall()
        return [row["path"] for row in rows]

    def list_recent_changes(self, days: int, project: str | None, limit: int) -> list[dict[str, Any]]:
        cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        conditions = ["(d.last_commit_at IS NULL OR d.last_commit_at >= ?)"]
        params: list[Any] = [cutoff]
        if project:
            conditions.append("r.project_path = ?")
            params.append(project)
        params.append(limit)
        rows = self._conn.execute(
            f"""
            SELECT r.project_path AS project, d.path, d.title, d.commit_sha AS commit_sha,
                   d.last_commit_at AS last_commit_at,
                   d.canonical_url AS url
            FROM documents d
            JOIN repositories r ON r.id = d.repository_id
            WHERE {" AND ".join(conditions)}
            ORDER BY COALESCE(d.last_commit_at, d.indexed_at) DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
        return [
            {
                "project": row["project"],
                "path": row["path"],
                "title": row["title"],
                "commit": row["commit_sha"],
                "lastCommitAt": row["last_commit_at"],
                "url": row["url"],
            }
            for row in rows
        ]

    def status_counts(self) -> dict[str, Any]:
        repositories = self._scalar_count("SELECT COUNT(*) FROM repositories")
        cloned = self._scalar_count("SELECT COUNT(*) FROM repositories WHERE head_sha IS NOT NULL")
        documents = self._scalar_count("SELECT COUNT(*) FROM documents")
        chunks = self._scalar_count("SELECT COUNT(*) FROM chunks")
        last = self._conn.execute("SELECT MAX(last_sync_at) AS last_sync_at FROM repositories").fetchone()
        return {
            "repositories": repositories,
            "cloned": cloned,
            "documents": documents,
            "chunks": chunks,
            "lastSyncAt": last["last_sync_at"] if last else None,
        }

    def _scalar_count(self, sql: str) -> int:
        row = self._conn.execute(sql).fetchone()
        return int(row[0]) if row else 0

    def _delete_repository_content(self, repository_id: str) -> None:
        chunks = self._conn.execute("SELECT id FROM chunks WHERE repository_id = ?", (repository_id,)).fetchall()
        for chunk in chunks:
            self._conn.execute("DELETE FROM chunks_fts WHERE chunk_id = ?", (chunk["id"],))
        self._conn.execute("DELETE FROM chunks WHERE repository_id = ?", (repository_id,))
        self._conn.execute("DELETE FROM documents WHERE repository_id = ?", (repository_id,))

    def _migrate(self) -> None:
        self._conn.executescript(
            """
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
            """
        )
        self._logger.debug("SQLite schema ready", {"dbPath": self.db_path})


def make_document_record(
    *,
    repo: RepositoryRecord,
    file_path: str,
    commit_sha: str,
    blob_sha: str | None,
    title: str | None,
    frontmatter: dict[str, object],
    line_count: int,
    size_bytes: int,
    last_commit_at: str | None,
) -> DocumentRecord:
    normalized = normalize_posix_path(file_path)
    return DocumentRecord(
        id=document_id(repo.id, normalized, commit_sha),
        repository_id=repo.id,
        path=normalized,
        commit_sha=commit_sha,
        blob_sha=blob_sha,
        title=title,
        frontmatter_json=json.dumps(frontmatter),
        line_count=line_count,
        size_bytes=size_bytes,
        last_commit_at=last_commit_at,
        canonical_url=canonical_gitlab_blob_url(repo, normalized, commit_sha),
        indexed_at=datetime.now(UTC).isoformat(),
    )


def blob_sha(raw: str) -> str:
    return sha256(raw)


def _row_to_repository(row: sqlite3.Row) -> RepositoryRecord:
    return RepositoryRecord(
        id=row["id"],
        host=row["host"],
        project_id=row["project_id"],
        project_path=row["project_path"],
        default_branch=row["default_branch"],
        clone_url=row["clone_url"],
        web_url=row["web_url"],
        local_path=row["local_path"],
        head_sha=row["head_sha"],
        last_sync_at=row["last_sync_at"],
        accessible=bool(row["accessible"]),
    )


def _row_to_search_row(row: sqlite3.Row) -> ChunkSearchRow:
    return ChunkSearchRow(
        id=row["id"],
        document_id=row["document_id"],
        repository_id=row["repository_id"],
        path=row["path"],
        commit_sha=row["commit_sha"],
        heading_path=row["heading_path"],
        line_start=row["line_start"],
        line_end=row["line_end"],
        content=row["content"],
        content_hash=row["content_hash"],
        token_count=row["token_count"],
        metadata_json=row["metadata_json"],
        embedding_id=row["embedding_id"],
        title=row["title"],
        project_path=row["project_path"],
        host=row["host"],
        default_branch=row["default_branch"],
        web_url=row["web_url"],
        rank=float(row["rank"]),
    )


def _to_fts_query(query: str) -> str:
    import re

    terms = re.findall(r"[a-z0-9][a-z0-9_.-]{1,}", query.lower())[:12]
    return " OR ".join(f'"{term.replace(chr(34), chr(34) * 2)}"*' for term in terms)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _matches_tags(metadata_json: str | None, required_tags: list[str]) -> bool:
    if not required_tags:
        return True
    try:
        metadata = json.loads(metadata_json or "{}")
    except json.JSONDecodeError:
        return False
    tags = metadata.get("tags") or metadata.get("frontmatter", {}).get("tags")
    if isinstance(tags, str):
        actual = {tags}
    elif isinstance(tags, list):
        actual = {str(tag) for tag in tags}
    else:
        actual = set()
    required = {str(tag) for tag in required_tags}
    return required.issubset(actual)
