from __future__ import annotations

from pathlib import Path

from company_kb_mcp.adapters.embedding.disabled import DisabledEmbeddingProvider
from company_kb_mcp.adapters.embedding.hashing import HashingEmbeddingProvider
from company_kb_mcp.adapters.git.runner import SubprocessGitRunner
from company_kb_mcp.adapters.indexing.markdown import MarkdownIndexer
from company_kb_mcp.adapters.storage.sqlite import SQLiteDocumentStore
from company_kb_mcp.adapters.telemetry.logger import Logger
from company_kb_mcp.adapters.vector.disabled import DisabledVectorIndex
from company_kb_mcp.adapters.vector.sqlite_vec import SQLiteVecIndex
from company_kb_mcp.application.retrieval_service import RetrievalService
from company_kb_mcp.application.sync_service import SyncService
from company_kb_mcp.domain.models import GitLabProject, SearchFilters
from tests.helpers.factories import create_git_repo, make_config, make_project, run_git


class FakeGitLab:
    def __init__(self, project: GitLabProject) -> None:
        self.project = project

    def validate_auth(self):
        return {"authenticated": True, "message": "ok"}

    def get_project(self, project_path: str) -> GitLabProject:
        assert project_path == self.project.path_with_namespace
        return self.project

    def list_group_projects(self, group_path: str, include_subgroups: bool) -> list[GitLabProject]:
        return [self.project]


def test_sync_clones_indexes_and_incrementally_updates_local_repo(tmp_path: Path) -> None:
    origin = tmp_path / "origin"
    create_git_repo(origin, "# Production rollback\n\nRun helm rollback service-x.")
    config = make_config(tmp_path)
    logger = Logger(config.logging)
    store = SQLiteDocumentStore(config, logger)
    sync = SyncService(
        config,
        FakeGitLab(make_project(origin)),
        store,
        SubprocessGitRunner(),
        MarkdownIndexer(chunk_max_tokens=700, chunk_overlap_tokens=100, min_chunk_tokens=80),
        DisabledEmbeddingProvider(),
        DisabledVectorIndex(),
        logger,
    )

    first = sync.sync(scope="project", project="engineering/platform/runbooks", force=True)

    assert first.files_indexed == 1
    assert store.status_counts()["documents"] == 1

    rollback = origin / "docs" / "rollback.md"
    rollback.write_text("# Production rollback\n\nRun helm rollback service-x to revision 42.", encoding="utf-8")
    run_git(origin, ["add", "."])
    run_git(
        origin,
        ["-c", "user.email=test@example.com", "-c", "user.name=Test User", "commit", "-m", "docs: update rollback"],
    )

    second = sync.sync(force=False)

    assert second.files_indexed == 1
    rows = store.keyword_search("revision 42", filters=SearchFilters(), limit=5)
    assert rows
    store.close()


def test_sync_upserts_sqlite_vec_vectors_when_semantic_search_is_enabled(tmp_path: Path) -> None:
    origin = tmp_path / "origin"
    create_git_repo(origin, "# Production rollback\n\nRun helm rollback service-x.")
    config = make_config(tmp_path, semantic_search=True)
    logger = Logger(config.logging)
    store = SQLiteDocumentStore(config, logger)
    embedder = HashingEmbeddingProvider(dimension=config.index.embedding.dimension, model=config.index.embedding.model)
    vector_index = SQLiteVecIndex(db_path=store.db_path, dimension=embedder.dimension)
    sync = SyncService(
        config,
        FakeGitLab(make_project(origin)),
        store,
        SubprocessGitRunner(),
        MarkdownIndexer(chunk_max_tokens=700, chunk_overlap_tokens=100, min_chunk_tokens=80),
        embedder,
        vector_index,
        logger,
    )

    summary = sync.sync(scope="project", project="engineering/platform/runbooks", force=True)
    response = RetrievalService(config, store, vector_index, embedder).search(
        query="helm rollback",
        limit=5,
        search_mode="semantic",
    )

    assert summary.files_indexed == 1
    assert response.semantic_search_used is True
    assert response.results
    vector_index.close()
    store.close()
