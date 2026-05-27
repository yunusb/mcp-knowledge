from __future__ import annotations

from pathlib import Path

from company_kb_mcp.adapters.embedding.disabled import DisabledEmbeddingProvider
from company_kb_mcp.adapters.vector.disabled import DisabledVectorIndex
from company_kb_mcp.application.container import AppContainer, build_container
from company_kb_mcp.application.retrieval_service import RetrievalService
from company_kb_mcp.domain.models import SecurityConfig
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


def test_mcp_status_is_ok_for_anonymous_mode(tmp_path: Path) -> None:
    config = make_config(tmp_path, auth_mode="anonymous")
    store, _chunk_id = seed_document(config, "# Rollback\n\nRun helm rollback.", tmp_path=tmp_path)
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

    assert _status(container)["status"] == "ok"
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


def test_container_sync_repository_url_builds_transient_gitlab_config(monkeypatch, tmp_path: Path) -> None:
    config = make_config(tmp_path)
    captured = {}

    class FakeGitLabClient:
        def __init__(self, gitlab_config) -> None:
            captured["gitlab_config"] = gitlab_config

    class FakeSummary:
        def to_dict(self):
            return {"status": "ok", "repositoriesChecked": 1}

    class FakeSyncService:
        def __init__(self, sync_config, *args) -> None:
            captured["sync_config"] = sync_config

        def sync(self, *, scope, project, force):
            captured["sync_args"] = {"scope": scope, "project": project, "force": force}
            return FakeSummary()

    monkeypatch.setattr("company_kb_mcp.application.container.GitLabClient", FakeGitLabClient)
    monkeypatch.setattr("company_kb_mcp.application.container.SyncService", FakeSyncService)
    container = AppContainer(
        config=config,
        logger=None,  # type: ignore[arg-type]
        gitlab=FakeGitLab(),  # type: ignore[arg-type]
        store=None,  # type: ignore[arg-type]
        retrieval=None,  # type: ignore[arg-type]
        sync=FakeSync(),  # type: ignore[arg-type]
        embedding_provider=DisabledEmbeddingProvider(),
        vector_index=DisabledVectorIndex(),
    )

    result = container.sync_repository_url(
        url="https://gitlab.example.com/engineering/platform/runbooks.git",
        auth_mode="anonymous",
        force=True,
    )

    assert result["repository"]["project"] == "engineering/platform/runbooks"
    assert result["repository"]["authMode"] == "anonymous"
    assert captured["gitlab_config"].gitlab.base_url == "https://gitlab.example.com"
    assert captured["sync_config"].repositories.exclude == []
    assert captured["sync_args"] == {
        "scope": "project",
        "project": "engineering/platform/runbooks",
        "force": True,
    }


def test_container_sync_repository_url_defaults_to_env_when_token_exists(monkeypatch, tmp_path: Path) -> None:
    config = make_config(tmp_path)
    captured = {}

    class FakeGitLabClient:
        def __init__(self, gitlab_config) -> None:
            captured["gitlab_config"] = gitlab_config

    class FakeSummary:
        def to_dict(self):
            return {"status": "ok", "repositoriesChecked": 1}

    class FakeSyncService:
        def __init__(self, *args) -> None:
            pass

        def sync(self, **kwargs):
            return FakeSummary()

    monkeypatch.setattr("company_kb_mcp.application.container.GitLabClient", FakeGitLabClient)
    monkeypatch.setattr("company_kb_mcp.application.container.SyncService", FakeSyncService)
    monkeypatch.setenv("GITLAB_TOKEN", "token")
    container = AppContainer(
        config=config,
        logger=None,  # type: ignore[arg-type]
        gitlab=FakeGitLab(),  # type: ignore[arg-type]
        store=None,  # type: ignore[arg-type]
        retrieval=None,  # type: ignore[arg-type]
        sync=FakeSync(),  # type: ignore[arg-type]
        embedding_provider=DisabledEmbeddingProvider(),
        vector_index=DisabledVectorIndex(),
    )

    result = container.sync_repository_url(url="https://gitlab.example.com/engineering/platform/runbooks")

    assert result["repository"]["authMode"] == "env"
    assert result["repository"]["tokenEnv"] == "GITLAB_TOKEN"
    assert captured["gitlab_config"].gitlab.auth.mode == "env"


def test_container_sync_repository_url_defaults_to_anonymous_without_token(monkeypatch, tmp_path: Path) -> None:
    config = make_config(tmp_path)
    captured = {}

    class FakeGitLabClient:
        def __init__(self, gitlab_config) -> None:
            captured["gitlab_config"] = gitlab_config

    class FakeSummary:
        def to_dict(self):
            return {"status": "ok", "repositoriesChecked": 1}

    class FakeSyncService:
        def __init__(self, *args) -> None:
            pass

        def sync(self, **kwargs):
            return FakeSummary()

    monkeypatch.setattr("company_kb_mcp.application.container.GitLabClient", FakeGitLabClient)
    monkeypatch.setattr("company_kb_mcp.application.container.SyncService", FakeSyncService)
    monkeypatch.delenv("GITLAB_TOKEN", raising=False)
    container = AppContainer(
        config=config,
        logger=None,  # type: ignore[arg-type]
        gitlab=FakeGitLab(),  # type: ignore[arg-type]
        store=None,  # type: ignore[arg-type]
        retrieval=None,  # type: ignore[arg-type]
        sync=FakeSync(),  # type: ignore[arg-type]
        embedding_provider=DisabledEmbeddingProvider(),
        vector_index=DisabledVectorIndex(),
    )

    result = container.sync_repository_url(url="https://gitlab.example.com/engineering/platform/runbooks")

    assert result["repository"]["authMode"] == "anonymous"
    assert result["repository"]["tokenEnv"] is None
    assert captured["gitlab_config"].gitlab.auth.mode == "anonymous"


def test_container_sync_repository_url_enforces_allowed_hosts(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    config = config.__class__(
        **{
            **config.__dict__,
            "security": SecurityConfig(allowed_url_hosts=["gitlab.example.com"]),
        }
    )
    container = AppContainer(
        config=config,
        logger=None,  # type: ignore[arg-type]
        gitlab=FakeGitLab(),  # type: ignore[arg-type]
        store=None,  # type: ignore[arg-type]
        retrieval=None,  # type: ignore[arg-type]
        sync=FakeSync(),  # type: ignore[arg-type]
        embedding_provider=DisabledEmbeddingProvider(),
        vector_index=DisabledVectorIndex(),
    )

    result = _safe(lambda: container.sync_repository_url(url="https://gitlab.other.example.com/group/project"))

    assert result["error"]["code"] == "GITLAB_HOST_NOT_ALLOWED"


def test_container_lists_and_removes_synced_repository(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    store, chunk_id = seed_document(config, "# Rollback\n\nRun helm rollback.", tmp_path=tmp_path)

    class FakeVectorIndex(DisabledVectorIndex):
        def __init__(self) -> None:
            self.deleted = []

        def delete(self, chunk_ids):
            self.deleted.extend(chunk_ids)

    vector_index = FakeVectorIndex()
    container = AppContainer(
        config=config,
        logger=None,  # type: ignore[arg-type]
        gitlab=FakeGitLab(),  # type: ignore[arg-type]
        store=store,
        retrieval=RetrievalService(config, store, vector_index, DisabledEmbeddingProvider()),
        sync=FakeSync(),  # type: ignore[arg-type]
        embedding_provider=DisabledEmbeddingProvider(),
        vector_index=vector_index,
    )

    listed = container.list_synced_repositories()
    removed = container.remove_repository(project="engineering/platform/runbooks", delete_cache=False)

    assert listed["count"] == 1
    assert listed["repositories"][0]["project"] == "engineering/platform/runbooks"
    assert removed["removed"] is True
    assert removed["chunksRemoved"] == 1
    assert vector_index.deleted == [chunk_id]
    assert store.list_repositories() == []
    store.close()


def test_build_container_runs_auto_sync_when_enabled(monkeypatch, tmp_path: Path) -> None:
    calls = []

    class FakeSyncService:
        def __init__(self, *args) -> None:
            pass

        def sync_cached_repositories(self, *, force: bool):
            calls.append({"force": force})

    monkeypatch.setattr("company_kb_mcp.application.container.SyncService", FakeSyncService)
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        f"""
sync:
  cacheDir: {tmp_path / "repos"}
  autoSyncOnStartup: true
index:
  dataDir: {tmp_path / "index"}
logging:
  level: error
  logFile: {tmp_path / "server.log"}
""",
        encoding="utf-8",
    )

    container = build_container(str(config_path))

    assert calls == [{"force": False}]
    container.close()


def test_mcp_safe_wraps_errors_and_server_registers(tmp_path: Path) -> None:
    class CapturingLogger:
        def __init__(self) -> None:
            self.errors = []

        def error(self, message, data=None) -> None:
            self.errors.append((message, data))

    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        f"""
gitlab:
  baseUrl: https://gitlab.example.com
repositories:
  exclude: []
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

    logger = CapturingLogger()
    result = _safe(lambda: (_ for _ in ()).throw(RuntimeError("boom")), logger=logger, context={"tool": "test"})
    server = create_mcp_server(str(config_path))

    assert result["error"]["code"] == "UNEXPECTED_ERROR"
    assert logger.errors[0][0] == "MCP operation failed"
    assert logger.errors[0][1]["context"] == {"tool": "test"}
    assert server.name == "company-kb"
    server._company_kb_container.close()
