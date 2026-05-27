from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from company_kb_mcp.adapters.config.default_paths import (
    expand_path,
    platform_cache_dir,
    platform_config_path,
    platform_data_dir,
    platform_log_file,
)
from company_kb_mcp.domain.errors import CompanyKbError
from company_kb_mcp.domain.models import (
    AuthConfig,
    CompanyKbConfig,
    DiscoveryConfig,
    EmbeddingConfig,
    GitLabConfig,
    IndexConfig,
    LoggingConfig,
    RepositoriesConfig,
    RerankConfig,
    SecurityConfig,
    SparseCheckoutConfig,
    SyncConfig,
    VectorStoreConfig,
)


class AuthConfigModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    mode: str = "anonymous"
    token_env: str = Field("GITLAB_TOKEN", alias="tokenEnv")


class GitLabConfigModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    base_url: HttpUrl = Field("https://gitlab.com", alias="baseUrl")
    auth: AuthConfigModel = Field(default_factory=AuthConfigModel)


class DiscoveryConfigModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    mode: str = "explicit"
    groups: list[str] = Field(default_factory=list)
    include_subgroups: bool = Field(True, alias="includeSubgroups")
    include_archived: bool = Field(False, alias="includeArchived")


class RepositoriesConfigModel(BaseModel):
    discovery: DiscoveryConfigModel = Field(default_factory=DiscoveryConfigModel)
    exclude: list[str] = Field(default_factory=list)


class SparseCheckoutConfigModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    enabled: bool = True
    patterns: list[str] = Field(
        default_factory=lambda: ["README*", "**/*.md", "**/*.mdx", "docs/**", "adr/**", "runbooks/**", "playbooks/**"]
    )


class SyncConfigModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    cache_dir: str | None = Field(None, alias="cacheDir")
    default_branch_only: bool = Field(True, alias="defaultBranchOnly")
    shallow: bool = True
    depth: int = 1
    interval_minutes: int = Field(60, alias="intervalMinutes")
    auto_sync_on_startup: bool = Field(False, alias="autoSyncOnStartup")
    sparse_checkout: SparseCheckoutConfigModel = Field(
        default_factory=SparseCheckoutConfigModel,
        alias="sparseCheckout",
    )


class EmbeddingConfigModel(BaseModel):
    provider: str = "fastembed"
    model: str = "BAAI/bge-small-en-v1.5"
    dimension: int = 384


class VectorStoreConfigModel(BaseModel):
    provider: str = "sqlite-vec"


class RerankConfigModel(BaseModel):
    enabled: bool = False


class IndexConfigModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    data_dir: str | None = Field(None, alias="dataDir")
    chunk_max_tokens: int = Field(700, alias="chunkMaxTokens")
    chunk_overlap_tokens: int = Field(100, alias="chunkOverlapTokens")
    min_chunk_tokens: int = Field(80, alias="minChunkTokens")
    keyword_search: bool = Field(True, alias="keywordSearch")
    semantic_search: bool = Field(False, alias="semanticSearch")
    embedding: EmbeddingConfigModel = Field(default_factory=EmbeddingConfigModel)
    vector_store: VectorStoreConfigModel = Field(default_factory=VectorStoreConfigModel, alias="vectorStore")
    rerank: RerankConfigModel = Field(default_factory=RerankConfigModel)


class SecurityConfigModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    read_only: bool = Field(True, alias="readOnly")
    redact_secrets: bool = Field(True, alias="redactSecrets")
    max_returned_chars: int = Field(12000, alias="maxReturnedChars")
    allowed_url_hosts: list[str] = Field(default_factory=list, alias="allowedUrlHosts")


class LoggingConfigModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    level: str = "info"
    log_file: str | None = Field(None, alias="logFile")
    stream: str = "stdout"


class CompanyKbConfigModel(BaseModel):
    gitlab: GitLabConfigModel = Field(default_factory=GitLabConfigModel)
    repositories: RepositoriesConfigModel = Field(default_factory=RepositoriesConfigModel)
    sync: SyncConfigModel = Field(default_factory=SyncConfigModel)
    index: IndexConfigModel = Field(default_factory=IndexConfigModel)
    security: SecurityConfigModel = Field(default_factory=SecurityConfigModel)
    logging: LoggingConfigModel = Field(default_factory=LoggingConfigModel)


def config_path_from_env_or_default(explicit_path: str | None = None) -> Path:
    value = explicit_path or os.environ.get("COMPANY_KB_CONFIG")
    return Path(value).expanduser() if value else platform_config_path()


def load_config(explicit_path: str | None = None) -> CompanyKbConfig:
    path = config_path_from_env_or_default(explicit_path)
    if not path.exists():
        return _to_domain(CompanyKbConfigModel.model_validate({}), path)

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise ValueError("top-level YAML value must be an object")
        return _to_domain(CompanyKbConfigModel.model_validate(raw), path)
    except CompanyKbError:
        raise
    except Exception as exc:
        raise CompanyKbError(
            "CONFIG_INVALID",
            "Company KB config file is invalid.",
            safe_details=str(exc),
            suggested_action="Check config.yaml syntax and required gitlab.baseUrl.",
        ) from exc


def load_config_or_default_for_status(explicit_path: str | None = None) -> CompanyKbConfig:
    path = config_path_from_env_or_default(explicit_path)
    if path.exists():
        return load_config(str(path))
    return _to_domain(CompanyKbConfigModel.model_validate({}), path)


def _to_domain(model: CompanyKbConfigModel, path: Path) -> CompanyKbConfig:
    return CompanyKbConfig(
        gitlab=GitLabConfig(
            base_url=str(model.gitlab.base_url).rstrip("/"),
            auth=AuthConfig(mode=model.gitlab.auth.mode, token_env=model.gitlab.auth.token_env),  # type: ignore[arg-type]
        ),
        repositories=RepositoriesConfig(
            discovery=DiscoveryConfig(
                mode=model.repositories.discovery.mode,  # type: ignore[arg-type]
                groups=model.repositories.discovery.groups,
                include_subgroups=model.repositories.discovery.include_subgroups,
                include_archived=model.repositories.discovery.include_archived,
            ),
            exclude=model.repositories.exclude,
        ),
        sync=SyncConfig(
            cache_dir=expand_path(model.sync.cache_dir, platform_cache_dir()),
            default_branch_only=model.sync.default_branch_only,
            shallow=model.sync.shallow,
            depth=model.sync.depth,
            interval_minutes=model.sync.interval_minutes,
            auto_sync_on_startup=model.sync.auto_sync_on_startup,
            sparse_checkout=SparseCheckoutConfig(
                enabled=model.sync.sparse_checkout.enabled,
                patterns=model.sync.sparse_checkout.patterns,
            ),
        ),
        index=IndexConfig(
            data_dir=expand_path(model.index.data_dir, platform_data_dir()),
            chunk_max_tokens=model.index.chunk_max_tokens,
            chunk_overlap_tokens=model.index.chunk_overlap_tokens,
            min_chunk_tokens=model.index.min_chunk_tokens,
            keyword_search=model.index.keyword_search,
            semantic_search=model.index.semantic_search,
            embedding=EmbeddingConfig(
                provider=model.index.embedding.provider,  # type: ignore[arg-type]
                model=model.index.embedding.model,
                dimension=model.index.embedding.dimension,
            ),
            vector_store=VectorStoreConfig(
                provider=model.index.vector_store.provider,  # type: ignore[arg-type]
            ),
            rerank=RerankConfig(enabled=model.index.rerank.enabled),
        ),
        security=SecurityConfig(
            read_only=model.security.read_only,
            redact_secrets=model.security.redact_secrets,
            max_returned_chars=model.security.max_returned_chars,
            allowed_url_hosts=model.security.allowed_url_hosts,
        ),
        logging=LoggingConfig(
            level=model.logging.level,  # type: ignore[arg-type]
            log_file=_log_file(model.logging.log_file),
            stream=model.logging.stream,  # type: ignore[arg-type]
        ),
        config_path=str(path),
    )


def _log_file(value: str | None) -> str | None:
    if value:
        return str(Path(value).expanduser())
    if os.environ.get("COMPANY_KB_LOG_FILE"):
        return str(platform_log_file())
    return None
