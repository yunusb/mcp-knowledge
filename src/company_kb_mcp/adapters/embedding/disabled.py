from __future__ import annotations

from company_kb_mcp.ports.embedding import EmbeddingProviderPort


class DisabledEmbeddingProvider(EmbeddingProviderPort):
    @property
    def model(self) -> str:
        return "disabled"

    @property
    def dimension(self) -> int:
        return 0

    def is_enabled(self) -> bool:
        return False

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return []

    def embed_query(self, text: str) -> list[float]:
        return []
