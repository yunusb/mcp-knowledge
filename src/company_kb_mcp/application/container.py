from __future__ import annotations

import os
from dataclasses import dataclass, replace
from typing import Any

from company_kb_mcp.adapters.config.loader import load_config, load_config_or_default_for_status
from company_kb_mcp.adapters.embedding.disabled import DisabledEmbeddingProvider
from company_kb_mcp.adapters.embedding.fastembed import FastEmbedProvider
from company_kb_mcp.adapters.embedding.hashing import HashingEmbeddingProvider
from company_kb_mcp.adapters.git.runner import SubprocessGitRunner
from company_kb_mcp.adapters.gitlab.client import GitLabClient
from company_kb_mcp.adapters.indexing.markdown import MarkdownIndexer
from company_kb_mcp.adapters.storage.sqlite import SQLiteDocumentStore
from company_kb_mcp.adapters.telemetry.logger import Logger
from company_kb_mcp.adapters.vector.disabled import DisabledVectorIndex
from company_kb_mcp.adapters.vector.sqlite_vec import SQLiteVecIndex
from company_kb_mcp.application.retrieval_service import RetrievalService
from company_kb_mcp.application.sync_service import SyncService
from company_kb_mcp.domain.errors import CompanyKbError
from company_kb_mcp.domain.gitlab_urls import parse_gitlab_repository_url
from company_kb_mcp.domain.models import AuthConfig, CompanyKbConfig, DiscoveryConfig, GitLabConfig, RepositoriesConfig
from company_kb_mcp.ports.embedding import EmbeddingProviderPort
from company_kb_mcp.ports.vector_index import VectorIndexPort


@dataclass
class AppContainer:
    config: CompanyKbConfig
    logger: Logger
    gitlab: GitLabClient
    store: SQLiteDocumentStore
    retrieval: RetrievalService
    sync: SyncService
    embedding_provider: EmbeddingProviderPort
    vector_index: VectorIndexPort

    def close(self) -> None:
        self.vector_index.close()
        self.store.close()

    def sync_repository_url(
        self,
        *,
        url: str,
        auth_mode: str | None = None,
        token_env: str | None = None,
        force: bool = True,
    ) -> dict[str, Any]:
        parsed = parse_gitlab_repository_url(url)
        effective_token_env = token_env or self.config.gitlab.auth.token_env
        effective_auth_mode = auth_mode or ("env" if os.environ.get(effective_token_env) else "anonymous")
        if self.config.security.allowed_url_hosts and parsed.host not in self.config.security.allowed_url_hosts:
            raise CompanyKbError(
                "GITLAB_HOST_NOT_ALLOWED",
                "GitLab repository host is not allowed by configuration.",
                safe_details=f"{parsed.host} is not in security.allowedUrlHosts.",
                suggested_action="Add the host to security.allowedUrlHosts or use an allowed GitLab host.",
            )

        request_config = replace(
            self.config,
            gitlab=GitLabConfig(
                base_url=parsed.base_url,
                auth=AuthConfig(
                    mode=effective_auth_mode,  # type: ignore[arg-type]
                    token_env=effective_token_env,
                ),
            ),
            repositories=RepositoriesConfig(
                discovery=DiscoveryConfig(mode="explicit"),
                allowlist=[parsed.project_path],
                exclude=self.config.repositories.exclude,
            ),
        )
        indexer = MarkdownIndexer(
            chunk_max_tokens=request_config.index.chunk_max_tokens,
            chunk_overlap_tokens=request_config.index.chunk_overlap_tokens,
            min_chunk_tokens=request_config.index.min_chunk_tokens,
        )
        sync = SyncService(
            request_config,
            GitLabClient(request_config),
            self.store,
            SubprocessGitRunner(),
            indexer,
            self.embedding_provider,
            self.vector_index,
            self.logger,
        )
        summary = sync.sync(scope="project", project=parsed.project_path, force=force).to_dict()
        return {
            "repository": {
                "url": url,
                "baseUrl": parsed.base_url,
                "host": parsed.host,
                "project": parsed.project_path,
                "authMode": request_config.gitlab.auth.mode,
                "tokenEnv": request_config.gitlab.auth.token_env if request_config.gitlab.auth.mode == "env" else None,
            },
            "sync": summary,
        }


def build_container(config_path: str | None = None, *, allow_missing_config: bool = False) -> AppContainer:
    config = load_config_or_default_for_status(config_path) if allow_missing_config else load_config(config_path)
    logger = Logger(config.logging)
    store = SQLiteDocumentStore(config, logger)
    gitlab = GitLabClient(config)
    embedding_provider = _embedding_provider(config)
    vector_index = _vector_index(config, store.db_path)
    indexer = MarkdownIndexer(
        chunk_max_tokens=config.index.chunk_max_tokens,
        chunk_overlap_tokens=config.index.chunk_overlap_tokens,
        min_chunk_tokens=config.index.min_chunk_tokens,
    )
    git = SubprocessGitRunner()
    retrieval = RetrievalService(config, store, vector_index, embedding_provider)
    sync = SyncService(config, gitlab, store, git, indexer, embedding_provider, vector_index, logger)
    return AppContainer(
        config=config,
        logger=logger,
        gitlab=gitlab,
        store=store,
        retrieval=retrieval,
        sync=sync,
        embedding_provider=embedding_provider,
        vector_index=vector_index,
    )


def _embedding_provider(config: CompanyKbConfig) -> EmbeddingProviderPort:
    if not config.index.semantic_search or config.index.embedding.provider == "disabled":
        return DisabledEmbeddingProvider()
    if config.index.embedding.provider == "hashing":
        return HashingEmbeddingProvider(
            dimension=config.index.embedding.dimension,
            model=config.index.embedding.model,
        )
    if config.index.embedding.provider == "fastembed":
        return FastEmbedProvider(
            dimension=config.index.embedding.dimension,
            model=config.index.embedding.model,
            cache_dir=config.index.data_dir,
        )
    return DisabledEmbeddingProvider()


def _vector_index(config: CompanyKbConfig, db_path: str) -> VectorIndexPort:
    if not config.index.semantic_search or config.index.vector_store.provider == "disabled":
        return DisabledVectorIndex()
    if config.index.vector_store.provider == "sqlite-vec":
        return SQLiteVecIndex(db_path=db_path, dimension=config.index.embedding.dimension)
    return DisabledVectorIndex()
