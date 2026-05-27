from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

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
        if self.logger:
            self.logger.debug("Closing application container")
        self.vector_index.close()
        self.store.close()

    def sync_repository_url(
        self,
        *,
        url: str,
        auth_mode: str | None = None,
        token_env: str | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        parsed = parse_gitlab_repository_url(url)
        effective_token_env = token_env or self.config.gitlab.auth.token_env
        effective_auth_mode = auth_mode or ("env" if os.environ.get(effective_token_env) else "anonymous")
        if self.logger:
            self.logger.info(
                "Synchronizing repository URL",
                {
                    "host": parsed.host,
                    "project": parsed.project_path,
                    "authMode": effective_auth_mode,
                    "force": force,
                },
            )
        if self.config.security.allowed_url_hosts and parsed.host not in self.config.security.allowed_url_hosts:
            if self.logger:
                self.logger.warn(
                    "Rejected repository URL because host is not allowed",
                    {"host": parsed.host, "project": parsed.project_path},
                )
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
        if self.logger:
            self.logger.info(
                "Repository URL sync completed",
                {"host": parsed.host, "project": parsed.project_path, "status": summary["status"]},
            )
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

    def list_synced_repositories(self) -> dict[str, Any]:
        repositories = self.store.list_repository_summaries()
        if self.logger:
            self.logger.debug("Listed synchronized repositories", {"count": len(repositories)})
        return {"repositories": repositories, "count": len(repositories)}

    def remove_repository(
        self,
        *,
        project: str | None = None,
        url: str | None = None,
        delete_cache: bool = True,
    ) -> dict[str, Any]:
        project_path = parse_gitlab_repository_url(url).project_path if url else project
        if not project_path:
            if self.logger:
                self.logger.warn("Remove repository request did not include a repository reference")
            raise CompanyKbError(
                "REPOSITORY_REFERENCE_REQUIRED",
                "Provide either project or url to remove a synchronized repository.",
            )
        repo = self.store.get_repository_by_project(project_path)
        if not repo:
            if self.logger:
                self.logger.info(
                    "Repository removal skipped because repository is not synchronized",
                    {"project": project_path},
                )
            return {"removed": False, "project": project_path, "message": "Repository is not synchronized."}

        chunk_ids = self.store.list_chunk_ids_for_repository(repo.id)
        if self.logger:
            self.logger.info(
                "Removing synchronized repository",
                {"project": repo.project_path, "chunks": len(chunk_ids), "deleteCache": delete_cache},
            )
        self.vector_index.delete(chunk_ids)
        self.store.delete_repository(repo.id)
        cache_deleted = False
        if delete_cache:
            cache_deleted = _delete_cached_repository(repo.local_path, self.config.sync.cache_dir)
        return {
            "removed": True,
            "project": repo.project_path,
            "chunksRemoved": len(chunk_ids),
            "cacheDeleted": cache_deleted,
        }


def build_container(
    config_path: str | None = None,
    *,
    allow_missing_config: bool = False,
    log_stream: Literal["stdout", "stderr"] | None = None,
) -> AppContainer:
    config = load_config_or_default_for_status(config_path) if allow_missing_config else load_config(config_path)
    logger = Logger(config.logging, stream=log_stream)
    logger.info(
        "Starting application container",
        {
            "configPath": config.config_path,
            "gitlabBaseUrl": config.gitlab.base_url,
            "authMode": config.gitlab.auth.mode,
            "semanticSearch": config.index.semantic_search,
            "vectorStore": config.index.vector_store.provider,
            "logTarget": "file" if config.logging.log_file else log_stream or config.logging.stream,
        },
    )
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
    retrieval = RetrievalService(config, store, vector_index, embedding_provider, logger)
    sync = SyncService(config, gitlab, store, git, indexer, embedding_provider, vector_index, logger)
    if config.sync.auto_sync_on_startup or os.environ.get("COMPANY_KB_AUTO_SYNC_ON_STARTUP") == "1":
        logger.info("Auto sync on startup enabled", {"force": False})
        sync.sync_cached_repositories(force=False)
    logger.debug("Application container ready")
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


def _delete_cached_repository(local_path: str, cache_dir: str) -> bool:
    path = Path(local_path).resolve()
    cache_root = Path(cache_dir).resolve()
    if not path.exists():
        return False
    if not (path == cache_root or str(path).startswith(str(cache_root) + os.sep)):
        raise CompanyKbError(
            "CACHE_PATH_OUTSIDE_ROOT",
            "Refusing to delete a repository cache outside the configured cache directory.",
            safe_details=str(path),
        )
    shutil.rmtree(path)
    return True
