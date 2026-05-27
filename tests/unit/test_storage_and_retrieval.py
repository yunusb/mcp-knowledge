from __future__ import annotations

from company_kb_mcp.adapters.embedding.disabled import DisabledEmbeddingProvider
from company_kb_mcp.adapters.vector.disabled import DisabledVectorIndex
from company_kb_mcp.application.retrieval_service import RetrievalService
from company_kb_mcp.domain.models import SearchFilters
from tests.helpers.factories import make_config, seed_document


def test_sqlite_keyword_search_returns_cited_rows(tmp_path) -> None:
    config = make_config(tmp_path)
    store, chunk_id = seed_document(config, "# Production rollback\n\nRun helm rollback service-x.", tmp_path=tmp_path)

    rows = store.keyword_search("helm rollback", SearchFilters(), 10)

    assert rows
    assert rows[0].id == chunk_id
    assert rows[0].project_path == "engineering/platform/runbooks"
    assert rows[0].line_start == 1
    store.close()


def test_sqlite_lists_and_deletes_repository_content(tmp_path) -> None:
    config = make_config(tmp_path)
    store, chunk_id = seed_document(config, "# Production rollback\n\nRun helm rollback service-x.", tmp_path=tmp_path)

    summaries = store.list_repository_summaries()
    chunk_ids = store.list_chunk_ids_for_repository(summaries[0]["id"])
    store.delete_repository(summaries[0]["id"])

    assert summaries[0]["project"] == "engineering/platform/runbooks"
    assert summaries[0]["documents"] == 1
    assert summaries[0]["chunks"] == 1
    assert chunk_ids == [chunk_id]
    assert store.list_repositories() == []
    assert store.get_chunk(chunk_id) is None
    store.close()


def test_sqlite_lists_recent_changes_with_commit_field(tmp_path) -> None:
    config = make_config(tmp_path)
    store, _chunk_id = seed_document(config, "# Production rollback\n\nRun helm rollback service-x.", tmp_path=tmp_path)

    changes = store.list_recent_changes(days=3650, project="engineering/platform/runbooks", limit=20)

    assert changes == [
        {
            "project": "engineering/platform/runbooks",
            "path": "docs/rollback.md",
            "title": "Production rollback",
            "commit": "abc123",
            "lastCommitAt": "2026-05-20T10:00:00Z",
            "url": "https://gitlab.example.com/engineering/platform/runbooks/-/blob/abc123/docs/rollback.md",
        }
    ]
    store.close()


def test_retrieval_redacts_and_returns_source_citations(tmp_path) -> None:
    config = make_config(tmp_path)
    store, _chunk_id = seed_document(
        config,
        "# Production rollback\n\npassword: should-not-leak\nRun helm rollback service-x.",
        tmp_path=tmp_path,
    )
    retrieval = RetrievalService(config, store, DisabledVectorIndex(), DisabledEmbeddingProvider())

    response = retrieval.search(query="helm rollback", limit=5)

    assert response.results
    result = response.results[0]
    assert "should-not-leak" not in result.snippet
    assert result.redactions_applied is True
    assert result.source.url.endswith("#L1-4")
    store.close()
