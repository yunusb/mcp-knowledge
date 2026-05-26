from __future__ import annotations

from company_kb_mcp.domain.models import SearchFilters, VectorHit
from company_kb_mcp.ports.vector_index import EmbeddedChunk, VectorIndexPort


class DisabledVectorIndex(VectorIndexPort):
    def is_enabled(self) -> bool:
        return False

    def upsert(self, chunks: list[EmbeddedChunk]) -> None:
        return None

    def delete(self, chunk_ids: list[str]) -> None:
        return None

    def search(self, query_embedding: list[float], filters: SearchFilters, limit: int) -> list[VectorHit]:
        return []

    def flush(self) -> None:
        return None

    def load(self) -> None:
        return None

    def close(self) -> None:
        return None
