from __future__ import annotations

from dataclasses import dataclass

from company_kb_mcp.adapters.config.loader import load_config, load_config_or_default_for_status
from company_kb_mcp.adapters.git.runner import SubprocessGitRunner
from company_kb_mcp.adapters.gitlab.client import GitLabClient
from company_kb_mcp.adapters.indexing.markdown import MarkdownIndexer
from company_kb_mcp.adapters.storage.sqlite import SQLiteDocumentStore
from company_kb_mcp.adapters.telemetry.logger import Logger
from company_kb_mcp.adapters.vector.disabled import DisabledVectorIndex
from company_kb_mcp.application.retrieval_service import RetrievalService
from company_kb_mcp.application.sync_service import SyncService
from company_kb_mcp.domain.models import CompanyKbConfig


@dataclass
class AppContainer:
    config: CompanyKbConfig
    logger: Logger
    gitlab: GitLabClient
    store: SQLiteDocumentStore
    retrieval: RetrievalService
    sync: SyncService

    def close(self) -> None:
        self.store.close()


def build_container(config_path: str | None = None, *, allow_missing_config: bool = False) -> AppContainer:
    config = load_config_or_default_for_status(config_path) if allow_missing_config else load_config(config_path)
    logger = Logger(config.logging)
    store = SQLiteDocumentStore(config, logger)
    gitlab = GitLabClient(config)
    vector_index = DisabledVectorIndex()
    indexer = MarkdownIndexer(
        chunk_max_tokens=config.index.chunk_max_tokens,
        chunk_overlap_tokens=config.index.chunk_overlap_tokens,
        min_chunk_tokens=config.index.min_chunk_tokens,
    )
    git = SubprocessGitRunner()
    retrieval = RetrievalService(config, store, vector_index)
    sync = SyncService(config, gitlab, store, git, indexer, logger)
    return AppContainer(config=config, logger=logger, gitlab=gitlab, store=store, retrieval=retrieval, sync=sync)
