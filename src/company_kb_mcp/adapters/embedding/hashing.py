from __future__ import annotations

import math
import re

from company_kb_mcp.domain.utils import sha256
from company_kb_mcp.ports.embedding import EmbeddingProviderPort

TOKEN_PATTERN = re.compile(r"[a-z0-9][a-z0-9_.-]{1,}", re.IGNORECASE)


class HashingEmbeddingProvider(EmbeddingProviderPort):
    """Small deterministic local embedding baseline.

    This is intentionally not a neural semantic model. It gives the vector pipeline
    a dependency-light default and is easy to replace behind the same port.
    """

    def __init__(self, *, dimension: int = 384, model: str = "hashing-384") -> None:
        if dimension <= 0:
            raise ValueError("Embedding dimension must be positive.")
        self._dimension = dimension
        self._model = model

    @property
    def model(self) -> str:
        return self._model

    @property
    def dimension(self) -> int:
        return self._dimension

    def is_enabled(self) -> bool:
        return True

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        vector = [0.0] * self._dimension
        for token in TOKEN_PATTERN.findall(text.lower()):
            digest = sha256(token)
            index = int(digest[:8], 16) % self._dimension
            sign = 1.0 if int(digest[8:10], 16) % 2 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            return vector
        return [value / norm for value in vector]
