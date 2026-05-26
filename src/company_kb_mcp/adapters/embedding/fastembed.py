from __future__ import annotations

from collections.abc import Iterable

from company_kb_mcp.ports.embedding import EmbeddingProviderPort


class FastEmbedProvider(EmbeddingProviderPort):
    def __init__(
        self,
        *,
        model: str = "BAAI/bge-small-en-v1.5",
        dimension: int = 384,
        cache_dir: str | None = None,
        batch_size: int = 256,
    ) -> None:
        from fastembed import TextEmbedding

        self._model_name = model
        self._dimension = dimension
        self._batch_size = batch_size
        self._model = TextEmbedding(model_name=model, cache_dir=cache_dir)

    @property
    def model(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    def is_enabled(self) -> bool:
        return True

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [_to_float_list(vector) for vector in self._model.embed(texts, batch_size=self._batch_size)]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


def _to_float_list(vector: Iterable[float]) -> list[float]:
    return [float(value) for value in vector]
