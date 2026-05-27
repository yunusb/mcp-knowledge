from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

AuthMode = Literal["anonymous", "env", "token-from-keychain", "oauth", "ssh-agent"]
DiscoveryMode = Literal["explicit", "groups"]
EmbeddingProvider = Literal["fastembed", "hashing", "local", "openai", "azure-openai", "disabled"]
LogLevel = Literal["debug", "info", "warn", "error"]
LogStream = Literal["stdout", "stderr"]
SearchMode = Literal["hybrid", "keyword", "semantic"]
SyncScope = Literal["all", "changed", "project"]
VectorStoreProvider = Literal["sqlite-vec", "turbovec", "disabled"]


@dataclass(frozen=True)
class AuthConfig:
    mode: AuthMode = "anonymous"
    token_env: str = "GITLAB_TOKEN"


@dataclass(frozen=True)
class GitLabConfig:
    base_url: str
    auth: AuthConfig = field(default_factory=AuthConfig)


@dataclass(frozen=True)
class DiscoveryConfig:
    mode: DiscoveryMode = "explicit"
    groups: list[str] = field(default_factory=list)
    include_subgroups: bool = True
    include_archived: bool = False


@dataclass(frozen=True)
class RepositoriesConfig:
    discovery: DiscoveryConfig = field(default_factory=DiscoveryConfig)
    exclude: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SparseCheckoutConfig:
    enabled: bool = True
    patterns: list[str] = field(
        default_factory=lambda: ["README*", "**/*.md", "**/*.mdx", "docs/**", "adr/**", "runbooks/**", "playbooks/**"]
    )


@dataclass(frozen=True)
class SyncConfig:
    cache_dir: str
    default_branch_only: bool = True
    shallow: bool = True
    depth: int = 1
    interval_minutes: int = 60
    auto_sync_on_startup: bool = False
    sparse_checkout: SparseCheckoutConfig = field(default_factory=SparseCheckoutConfig)


@dataclass(frozen=True)
class EmbeddingConfig:
    provider: EmbeddingProvider = "fastembed"
    model: str = "BAAI/bge-small-en-v1.5"
    dimension: int = 384


@dataclass(frozen=True)
class VectorStoreConfig:
    provider: VectorStoreProvider = "sqlite-vec"


@dataclass(frozen=True)
class RerankConfig:
    enabled: bool = False


@dataclass(frozen=True)
class IndexConfig:
    data_dir: str
    chunk_max_tokens: int = 700
    chunk_overlap_tokens: int = 100
    min_chunk_tokens: int = 80
    keyword_search: bool = True
    semantic_search: bool = False
    embedding: EmbeddingConfig = field(default_factory=EmbeddingConfig)
    vector_store: VectorStoreConfig = field(default_factory=VectorStoreConfig)
    rerank: RerankConfig = field(default_factory=RerankConfig)


@dataclass(frozen=True)
class SecurityConfig:
    read_only: bool = True
    redact_secrets: bool = True
    max_returned_chars: int = 12000
    allowed_url_hosts: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class LoggingConfig:
    level: LogLevel = "info"
    log_file: str | None = None
    stream: LogStream = "stdout"


@dataclass(frozen=True)
class CompanyKbConfig:
    gitlab: GitLabConfig
    repositories: RepositoriesConfig
    sync: SyncConfig
    index: IndexConfig
    security: SecurityConfig = field(default_factory=SecurityConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    config_path: str | None = None


@dataclass(frozen=True)
class GitLabProject:
    id: int
    path_with_namespace: str
    default_branch: str
    http_url_to_repo: str
    web_url: str
    ssh_url_to_repo: str | None = None
    archived: bool = False


@dataclass(frozen=True)
class RepositoryRecord:
    id: str
    host: str
    project_id: int | None
    project_path: str
    default_branch: str
    clone_url: str
    web_url: str
    local_path: str
    head_sha: str | None = None
    last_sync_at: str | None = None
    accessible: bool = True


@dataclass(frozen=True)
class DocumentRecord:
    id: str
    repository_id: str
    path: str
    commit_sha: str
    blob_sha: str | None
    title: str | None
    frontmatter_json: str
    line_count: int
    size_bytes: int
    last_commit_at: str | None
    canonical_url: str
    indexed_at: str


@dataclass(frozen=True)
class ChunkRecord:
    id: str
    document_id: str
    repository_id: str
    path: str
    commit_sha: str
    heading_path: str | None
    line_start: int
    line_end: int
    content: str
    content_hash: str
    token_count: int
    metadata_json: str | None = None
    embedding_id: str | None = None


@dataclass(frozen=True)
class SearchFilters:
    project: str | None = None
    group: str | None = None
    path_prefix: str | None = None
    tags: list[str] = field(default_factory=list)
    updated_after: str | None = None


@dataclass(frozen=True)
class SearchSource:
    host: str
    project: str
    path: str
    branch: str
    commit: str
    heading: str | None
    line_start: int
    line_end: int
    url: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "host": self.host,
            "project": self.project,
            "path": self.path,
            "branch": self.branch,
            "commit": self.commit,
            "heading": self.heading,
            "lineStart": self.line_start,
            "lineEnd": self.line_end,
            "url": self.url,
        }


@dataclass(frozen=True)
class SearchResult:
    id: str
    title: str
    summary: str
    snippet: str
    score: float
    source: SearchSource
    redactions_applied: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "summary": self.summary,
            "snippet": self.snippet,
            "score": self.score,
            "redactionsApplied": self.redactions_applied,
            "source": self.source.to_dict(),
        }


@dataclass(frozen=True)
class VectorHit:
    chunk_id: str
    score: float


@dataclass(frozen=True)
class SyncSummary:
    status: Literal["ok", "partial", "error"]
    started_at: str
    finished_at: str
    repositories_checked: int
    repositories_updated: int
    files_indexed: int
    files_deleted: int
    errors: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "startedAt": self.started_at,
            "finishedAt": self.finished_at,
            "repositoriesChecked": self.repositories_checked,
            "repositoriesUpdated": self.repositories_updated,
            "filesIndexed": self.files_indexed,
            "filesDeleted": self.files_deleted,
            "errors": self.errors,
        }
