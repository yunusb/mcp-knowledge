from __future__ import annotations

from pathlib import Path

from company_kb_mcp.adapters.git.runner import SubprocessGitRunner
from company_kb_mcp.adapters.indexing.markdown import MarkdownIndexer
from company_kb_mcp.adapters.storage.sqlite import SQLiteDocumentStore
from company_kb_mcp.adapters.telemetry.logger import Logger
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
        logger,
    )

    first = sync.sync(force=True)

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
