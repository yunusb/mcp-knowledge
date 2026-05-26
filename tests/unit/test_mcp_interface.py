from __future__ import annotations

from pathlib import Path

from company_kb_mcp.adapters.embedding.disabled import DisabledEmbeddingProvider
from company_kb_mcp.adapters.vector.disabled import DisabledVectorIndex
from company_kb_mcp.application.container import AppContainer
from company_kb_mcp.application.retrieval_service import RetrievalService
from company_kb_mcp.interface.mcp.server import _filters, _open_document, _safe, _status, create_mcp_server
from tests.helpers.factories import make_config, seed_document


class FakeGitLab:
    def validate_auth(self):
        return {"authenticated": False, "message": "missing token"}


class FakeSync:
    pass


def test_mcp_helpers_status_filters_and_open_document(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    store, chunk_id = seed_document(config, "# Rollback\n\nRun helm rollback.", tmp_path=tmp_path)
    container = AppContainer(
        config=config,
        logger=None,  # type: ignore[arg-type]
        gitlab=FakeGitLab(),  # type: ignore[arg-type]
        store=store,
        retrieval=RetrievalService(config, store, DisabledVectorIndex(), DisabledEmbeddingProvider()),
        sync=FakeSync(),  # type: ignore[arg-type]
        embedding_provider=DisabledEmbeddingProvider(),
        vector_index=DisabledVectorIndex(),
    )

    status = _status(container)
    filters = _filters({"pathPrefix": "docs", "updatedAfter": "2026-01-01T00:00:00Z"})
    opened_chunk = _open_document(
        container,
        project=None,
        path=None,
        commit=None,
        chunk_id=chunk_id,
        line_start=None,
        line_end=None,
        max_chars=1000,
    )
    opened_path = _open_document(
        container,
        project="engineering/platform/runbooks",
        path="docs/rollback.md",
        commit=None,
        chunk_id=None,
        line_start=1,
        line_end=1,
        max_chars=1000,
    )

    assert status["status"] == "degraded"
    assert filters.path_prefix == "docs"
    assert opened_chunk["document"]["content"].startswith("The following is company documentation content")
    assert opened_path["document"]["lineEnd"] == 1
    store.close()


def test_container_selects_fastembed_provider_without_downloading(monkeypatch, tmp_path: Path) -> None:
    from company_kb_mcp.application.container import _embedding_provider
    from company_kb_mcp.domain.models import EmbeddingConfig, IndexConfig

    class FakeFastEmbedProvider:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs

    monkeypatch.setattr("company_kb_mcp.application.container.FastEmbedProvider", FakeFastEmbedProvider)
    config = make_config(tmp_path)
    config = config.__class__(
        **{
            **config.__dict__,
            "index": IndexConfig(
                data_dir=config.index.data_dir,
                semantic_search=True,
                embedding=EmbeddingConfig(provider="fastembed", model="fake/model", dimension=3),
                vector_store=config.index.vector_store,
            ),
        }
    )

    provider = _embedding_provider(config)

    assert provider.kwargs["model"] == "fake/model"
    assert provider.kwargs["dimension"] == 3


def test_mcp_safe_wraps_errors_and_server_registers(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        f"""
gitlab:
  baseUrl: https://gitlab.example.com
repositories:
  allowlist: []
index:
  dataDir: {tmp_path / "index"}
sync:
  cacheDir: {tmp_path / "repos"}
logging:
  level: error
  logFile: {tmp_path / "server.log"}
""",
        encoding="utf-8",
    )

    result = _safe(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    server = create_mcp_server(str(config_path))

    assert result["error"]["code"] == "UNEXPECTED_ERROR"
    assert server.name == "company-kb"
    server._company_kb_container.close()
