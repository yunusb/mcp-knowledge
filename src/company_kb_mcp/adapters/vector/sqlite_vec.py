from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import sqlite_vec

from company_kb_mcp.domain.models import SearchFilters, VectorHit
from company_kb_mcp.domain.utils import normalize_posix_path, sha256
from company_kb_mcp.ports.vector_index import EmbeddedChunk, VectorIndexPort


class SQLiteVecIndex(VectorIndexPort):
    def __init__(self, *, db_path: str, dimension: int) -> None:
        self._db_path = db_path
        self._dimension = dimension
        self._enabled = dimension > 0
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._load_extension()
        self._migrate()

    def is_enabled(self) -> bool:
        return self._enabled

    def upsert(self, chunks: list[EmbeddedChunk]) -> None:
        if not self._enabled or not chunks:
            return
        now = datetime.now(UTC).isoformat()
        with self._conn:
            for chunk in chunks:
                vector_id = _vector_id(chunk.chunk_id)
                self._conn.execute("DELETE FROM chunk_vectors WHERE rowid = ?", (vector_id,))
                self._conn.execute(
                    "INSERT INTO chunk_vectors(rowid, embedding) VALUES (?, ?)",
                    (vector_id, _vector_json(chunk.embedding)),
                )
                self._conn.execute(
                    """
                    INSERT INTO vector_embeddings (
                      chunk_id, vector_id, content_hash, model, dimension, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(chunk_id) DO UPDATE SET
                      vector_id=excluded.vector_id,
                      content_hash=excluded.content_hash,
                      model=excluded.model,
                      dimension=excluded.dimension,
                      updated_at=excluded.updated_at
                    """,
                    (
                        chunk.chunk_id,
                        vector_id,
                        chunk.content_hash,
                        chunk.model,
                        self._dimension,
                        now,
                        now,
                    ),
                )

    def delete(self, chunk_ids: list[str]) -> None:
        if not self._enabled or not chunk_ids:
            return
        placeholders = ", ".join("?" for _ in chunk_ids)
        rows = self._conn.execute(
            f"SELECT vector_id FROM vector_embeddings WHERE chunk_id IN ({placeholders})",
            chunk_ids,
        ).fetchall()
        with self._conn:
            for row in rows:
                self._conn.execute("DELETE FROM chunk_vectors WHERE rowid = ?", (row["vector_id"],))
            self._conn.execute(f"DELETE FROM vector_embeddings WHERE chunk_id IN ({placeholders})", chunk_ids)

    def search(self, query_embedding: list[float], filters: SearchFilters, limit: int) -> list[VectorHit]:
        if not self._enabled or not query_embedding:
            return []
        conditions, params = _filter_conditions(filters)
        filter_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        sql = f"""
            SELECT ve.chunk_id, cv.distance
            FROM chunk_vectors cv
            JOIN vector_embeddings ve ON ve.vector_id = cv.rowid
            WHERE cv.embedding MATCH ?
              AND k = ?
              AND cv.rowid IN (
                SELECT ve2.vector_id
                FROM vector_embeddings ve2
                JOIN chunks c ON c.id = ve2.chunk_id
                JOIN documents d ON d.id = c.document_id
                JOIN repositories r ON r.id = c.repository_id
                {filter_sql}
              )
            ORDER BY cv.distance
            LIMIT ?
        """
        rows = self._conn.execute(sql, [_vector_json(query_embedding), limit, *params, limit]).fetchall()
        return [VectorHit(chunk_id=row["chunk_id"], score=1 / (1 + float(row["distance"]))) for row in rows]

    def flush(self) -> None:
        self._conn.commit()

    def load(self) -> None:
        return None

    def close(self) -> None:
        self._conn.close()

    def _load_extension(self) -> None:
        self._conn.enable_load_extension(True)
        try:
            sqlite_vec.load(self._conn)
        finally:
            self._conn.enable_load_extension(False)

    def _migrate(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS vector_embeddings (
              chunk_id TEXT PRIMARY KEY,
              vector_id INTEGER UNIQUE NOT NULL,
              content_hash TEXT NOT NULL,
              model TEXT NOT NULL,
              dimension INTEGER NOT NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        current_dimension = self._metadata("dimension")
        if current_dimension and int(current_dimension) != self._dimension:
            self._conn.execute("DROP TABLE IF EXISTS chunk_vectors")
            self._conn.execute("DELETE FROM vector_embeddings")
        self._conn.execute(
            f"CREATE VIRTUAL TABLE IF NOT EXISTS chunk_vectors USING vec0(embedding float[{self._dimension}])"
        )
        self._set_metadata("dimension", str(self._dimension))
        self._conn.commit()

    def _metadata(self, key: str) -> str | None:
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS vector_index_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        row = self._conn.execute("SELECT value FROM vector_index_metadata WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def _set_metadata(self, key: str, value: str) -> None:
        self._conn.execute(
            """
            INSERT INTO vector_index_metadata(key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
            """,
            (key, value),
        )


def _filter_conditions(filters: SearchFilters) -> tuple[list[str], list[Any]]:
    conditions: list[str] = []
    params: list[Any] = []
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
    return conditions, params


def _vector_id(chunk_id: str) -> int:
    return int(sha256(chunk_id)[:15], 16)


def _vector_json(vector: list[float]) -> str:
    return json.dumps(vector, separators=(",", ":"))


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
