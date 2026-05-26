from __future__ import annotations

import sys
import types

from company_kb_mcp.adapters.embedding.fastembed import FastEmbedProvider
from company_kb_mcp.adapters.embedding.hashing import HashingEmbeddingProvider
from company_kb_mcp.adapters.vector.sqlite_vec import SQLiteVecIndex
from company_kb_mcp.application.retrieval_service import RetrievalService
from company_kb_mcp.domain.models import SearchFilters
from company_kb_mcp.ports.vector_index import EmbeddedChunk
from tests.helpers.factories import make_config, seed_document


def test_hashing_embedding_is_deterministic_and_normalized() -> None:
    provider = HashingEmbeddingProvider(dimension=16, model="hashing-16")

    first = provider.embed_query("helm rollback rollback")
    second = provider.embed_query("helm rollback rollback")

    assert first == second
    assert len(first) == 16
    assert abs(sum(value * value for value in first) - 1.0) < 0.00001


def test_fastembed_provider_wraps_text_embedding_without_downloading(monkeypatch) -> None:
    class FakeTextEmbedding:
        def __init__(self, model_name: str, cache_dir: str | None = None) -> None:
            self.model_name = model_name
            self.cache_dir = cache_dir

        def embed(self, documents, batch_size: int = 256):
            for _document in documents:
                yield [0.1, 0.2, 0.3]

    monkeypatch.setitem(
        sys.modules,
        "fastembed",
        types.SimpleNamespace(TextEmbedding=FakeTextEmbedding),
    )

    provider = FastEmbedProvider(model="fake/model", dimension=3, cache_dir="/tmp/models", batch_size=2)

    assert provider.is_enabled() is True
    assert provider.model == "fake/model"
    assert provider.dimension == 3
    assert provider.embed_query("hello") == [0.1, 0.2, 0.3]
    assert provider.embed_documents(["a", "b"]) == [[0.1, 0.2, 0.3], [0.1, 0.2, 0.3]]


def test_sqlite_vec_persists_and_searches_vectors(tmp_path) -> None:
    config = make_config(tmp_path, semantic_search=True)
    store, chunk_id = seed_document(config, "# Rollback\n\nRun helm rollback service-x.", tmp_path=tmp_path)
    row = store.get_chunk(chunk_id)
    assert row is not None
    embedder = HashingEmbeddingProvider(dimension=32, model="hashing-32")
    vector_index = SQLiteVecIndex(db_path=store.db_path, dimension=32)

    vector_index.upsert(
        [
            EmbeddedChunk(
                chunk_id=chunk_id,
                content_hash=row.content_hash,
                model=embedder.model,
                embedding=embedder.embed_query(row.content),
            )
        ]
    )
    hits = vector_index.search(embedder.embed_query("helm rollback"), SearchFilters(), 5)

    assert hits[0].chunk_id == chunk_id
    assert hits[0].score > 0
    vector_index.close()
    store.close()


def test_retrieval_can_use_semantic_only_search(tmp_path) -> None:
    config = make_config(tmp_path, semantic_search=True)
    store, chunk_id = seed_document(config, "# Rollback\n\nRun helm rollback service-x.", tmp_path=tmp_path)
    row = store.get_chunk(chunk_id)
    assert row is not None
    embedder = HashingEmbeddingProvider(dimension=32, model="hashing-32")
    vector_index = SQLiteVecIndex(db_path=store.db_path, dimension=32)
    vector_index.upsert(
        [
            EmbeddedChunk(
                chunk_id=chunk_id,
                content_hash=row.content_hash,
                model=embedder.model,
                embedding=embedder.embed_query(row.content),
            )
        ]
    )

    response = RetrievalService(config, store, vector_index, embedder).search(
        query="helm rollback",
        limit=5,
        search_mode="semantic",
    )

    assert response.semantic_search_used is True
    assert response.results[0].id == chunk_id
    vector_index.close()
    store.close()
