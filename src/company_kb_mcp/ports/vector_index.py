from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from company_kb_mcp.domain.models import SearchFilters, VectorHit


@dataclass(frozen=True)
class EmbeddedChunk:
    chunk_id: str
    content_hash: str
    model: str
    embedding: list[float]


class VectorIndexPort(Protocol):
    def is_enabled(self) -> bool: ...

    def upsert(self, chunks: list[EmbeddedChunk]) -> None: ...

    def delete(self, chunk_ids: list[str]) -> None: ...

    def search(self, query_embedding: list[float], filters: SearchFilters, limit: int) -> list[VectorHit]: ...

    def flush(self) -> None: ...

    def load(self) -> None: ...

    def close(self) -> None: ...
