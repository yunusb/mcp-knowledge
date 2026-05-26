from __future__ import annotations

import subprocess
from pathlib import Path

from company_kb_mcp.adapters.indexing.markdown import MarkdownIndexer
from company_kb_mcp.adapters.storage.sqlite import SQLiteDocumentStore, blob_sha, make_document_record
from company_kb_mcp.adapters.telemetry.logger import Logger
from company_kb_mcp.domain.models import (
    AuthConfig,
    CompanyKbConfig,
    DiscoveryConfig,
    GitLabConfig,
    GitLabProject,
    IndexConfig,
    LoggingConfig,
    RepositoriesConfig,
    RepositoryRecord,
    SecurityConfig,
    SparseCheckoutConfig,
    SyncConfig,
    VectorStoreConfig,
)
from company_kb_mcp.domain.utils import sha256


def make_config(tmp_path: Path, *, auth_mode: str = "ssh-agent", semantic_search: bool = False) -> CompanyKbConfig:
    return CompanyKbConfig(
        gitlab=GitLabConfig(base_url="https://gitlab.example.com", auth=AuthConfig(mode=auth_mode)),  # type: ignore[arg-type]
        repositories=RepositoriesConfig(
            discovery=DiscoveryConfig(mode="explicit"),
            allowlist=["engineering/platform/runbooks"],
        ),
        sync=SyncConfig(
            cache_dir=str(tmp_path / "repos"),
            sparse_checkout=SparseCheckoutConfig(enabled=False),
        ),
        index=IndexConfig(
            data_dir=str(tmp_path / "index"),
            semantic_search=semantic_search,
            vector_store=VectorStoreConfig(provider="sqlite-vec"),
        ),
        security=SecurityConfig(redact_secrets=True, max_returned_chars=12000),
        logging=LoggingConfig(level="error", log_file=str(tmp_path / "company-kb.log")),
    )


def make_repo(tmp_path: Path) -> RepositoryRecord:
    return RepositoryRecord(
        id=f"gitlab_{sha256('gitlab.example.com:engineering/platform/runbooks')[:32]}",
        host="gitlab.example.com",
        project_id=1,
        project_path="engineering/platform/runbooks",
        default_branch="main",
        clone_url="https://gitlab.example.com/engineering/platform/runbooks.git",
        web_url="https://gitlab.example.com/engineering/platform/runbooks",
        local_path=str(tmp_path / "repo"),
        head_sha="abc123",
        last_sync_at="2026-05-20T10:00:00Z",
    )


def seed_document(config: CompanyKbConfig, raw: str, *, tmp_path: Path) -> tuple[SQLiteDocumentStore, str]:
    logger = Logger(config.logging)
    store = SQLiteDocumentStore(config, logger)
    repo = make_repo(tmp_path)
    Path(repo.local_path).mkdir(parents=True, exist_ok=True)
    (Path(repo.local_path) / "docs").mkdir(exist_ok=True)
    (Path(repo.local_path) / "docs" / "rollback.md").write_text(raw, encoding="utf-8")
    store.upsert_repository(repo)
    indexer = MarkdownIndexer(chunk_max_tokens=700, chunk_overlap_tokens=100, min_chunk_tokens=80)
    parsed = indexer.parse(raw)
    document = make_document_record(
        repo=repo,
        file_path="docs/rollback.md",
        commit_sha="abc123",
        blob_sha=blob_sha(raw),
        title=parsed.title,
        frontmatter=parsed.frontmatter,
        line_count=parsed.line_count,
        size_bytes=len(raw.encode("utf-8")),
        last_commit_at="2026-05-20T10:00:00Z",
    )
    chunks = indexer.materialize_chunks(repo=repo, file_path="docs/rollback.md", commit_sha="abc123", parsed=parsed)
    store.replace_document(document, chunks)
    return store, chunks[0].id


def create_git_repo(path: Path, content: str) -> None:
    path.mkdir(parents=True)
    run_git(path, ["init", "-b", "main"])
    (path / "docs").mkdir()
    (path / "docs" / "rollback.md").write_text(content, encoding="utf-8")
    run_git(path, ["add", "."])
    run_git(
        path,
        ["-c", "user.email=test@example.com", "-c", "user.name=Test User", "commit", "-m", "docs: add rollback"],
    )


def run_git(path: Path, args: list[str]) -> str:
    return subprocess.run(["git", *args], cwd=path, check=True, text=True, capture_output=True).stdout.strip()


def make_project(origin: Path) -> GitLabProject:
    return GitLabProject(
        id=1,
        path_with_namespace="engineering/platform/runbooks",
        default_branch="main",
        http_url_to_repo=str(origin),
        web_url="https://gitlab.example.com/engineering/platform/runbooks",
    )
