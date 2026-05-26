from __future__ import annotations

from dataclasses import dataclass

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
from company_kb_mcp.domain.models import CompanyKbConfig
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
