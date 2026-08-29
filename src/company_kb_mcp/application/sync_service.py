from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from pathspec import PathSpec
from pathspec.patterns import GitWildMatchPattern

from company_kb_mcp.adapters.git.lock_manager import LockManager
from company_kb_mcp.adapters.gitlab.auth import git_http_env, resolve_gitlab_auth
from company_kb_mcp.adapters.storage.sqlite import blob_sha, make_document_record
from company_kb_mcp.adapters.telemetry.logger import Logger
from company_kb_mcp.domain.errors import CompanyKbError, to_safe_error
from company_kb_mcp.domain.gitlab_urls import normalize_project_reference
from company_kb_mcp.domain.models import (
    AuthConfig,
    CompanyKbConfig,
    GitLabProject,
    RepositoryRecord,
    SyncScope,
    SyncSummary,
)
from company_kb_mcp.domain.utils import (
    encode_project_path,
    is_markdown_path,
    normalize_posix_path,
    sha256,
    short_hash,
    slug_host,
)
from company_kb_mcp.ports.document_store import DocumentStorePort
from company_kb_mcp.ports.embedding import EmbeddingProviderPort
from company_kb_mcp.ports.git_runner import GitRunnerPort
from company_kb_mcp.ports.gitlab_catalog import GitLabCatalogPort
from company_kb_mcp.ports.markdown_indexer import MarkdownIndexerPort
from company_kb_mcp.ports.vector_index import EmbeddedChunk, VectorIndexPort


class SyncService:
    def __init__(
        self,
        config: CompanyKbConfig,
        gitlab: GitLabCatalogPort,
        store: DocumentStorePort,
        git: GitRunnerPort,
        indexer: MarkdownIndexerPort,
        embedding_provider: EmbeddingProviderPort,
        vector_index: VectorIndexPort,
        logger: Logger,
    ) -> None:
        self._config = config
        self._gitlab = gitlab
        self._store = store
        self._git = git
        self._indexer = indexer
        self._embedding_provider = embedding_provider
        self._vector_index = vector_index
        self._logger = logger
        self._locks = LockManager()

    def sync(self, *, scope: SyncScope = "changed", project: str | None = None, force: bool = False) -> SyncSummary:
        if not project and scope in {"all", "changed"} and self._config.repositories.discovery.mode == "explicit":
            self._logger.info("Sync requested for cached repositories", {"scope": scope, "force": force})
            return self.sync_cached_repositories(force=force)

        started = datetime.now(UTC).isoformat()
        self._logger.info("Sync started", {"scope": scope, "project": project, "force": force})
        repositories_checked = 0
        repositories_updated = 0
        files_indexed = 0
        files_deleted = 0
        errors: list[dict[str, object]] = []

        try:
            projects = self._discover_projects(scope=scope, project=project)
            self._logger.info("GitLab project discovery completed", {"scope": scope, "projects": len(projects)})
            for gitlab_project in projects:
                repositories_checked += 1
                try:
                    result = self._sync_project(gitlab_project, force=force)
                    if result["updated"]:
                        repositories_updated += 1
                    files_indexed += int(result["filesIndexed"])
                    files_deleted += int(result["filesDeleted"])
                except Exception as exc:
                    safe = to_safe_error(exc).to_dict()
                    errors.append({"project": gitlab_project.path_with_namespace, **safe})
                    self._logger.error(
                        "Repository sync failed",
                        {"project": gitlab_project.path_with_namespace, "error": safe},
                    )
        except Exception as exc:
            safe = to_safe_error(exc).to_dict()
            errors.append(safe)
            self._logger.error("Sync project discovery failed", {"scope": scope, "project": project, "error": safe})

        status = "ok" if not errors else "partial" if repositories_checked > len(errors) else "error"
        summary = SyncSummary(
            status=status,  # type: ignore[arg-type]
            started_at=started,
            finished_at=datetime.now(UTC).isoformat(),
            repositories_checked=repositories_checked,
            repositories_updated=repositories_updated,
            files_indexed=files_indexed,
            files_deleted=files_deleted,
            errors=errors,
        )
        self._logger.info("Sync finished", summary.to_dict())
        return summary

    def sync_cached_repositories(self, *, force: bool = False) -> SyncSummary:
        started = datetime.now(UTC).isoformat()
        self._logger.info("Cached repository sync started", {"force": force})
        repositories_checked = 0
        repositories_updated = 0
        files_indexed = 0
        files_deleted = 0
        errors: list[dict[str, object]] = []

        for repo in self._store.list_repositories():
            repositories_checked += 1
            try:
                result = self._sync_repository_record(repo, force=force)
                if result["updated"]:
                    repositories_updated += 1
                files_indexed += int(result["filesIndexed"])
                files_deleted += int(result["filesDeleted"])
            except Exception as exc:
                safe = to_safe_error(exc).to_dict()
                errors.append({"project": repo.project_path, **safe})
                self._logger.error("Repository sync failed", {"project": repo.project_path, "error": safe})

        status = "ok" if not errors else "partial" if repositories_checked > len(errors) else "error"
        summary = SyncSummary(
            status=status,  # type: ignore[arg-type]
            started_at=started,
            finished_at=datetime.now(UTC).isoformat(),
            repositories_checked=repositories_checked,
            repositories_updated=repositories_updated,
            files_indexed=files_indexed,
            files_deleted=files_deleted,
            errors=errors,
        )
        self._logger.info("Cached repository sync finished", summary.to_dict())
        return summary

    def _discover_projects(self, *, scope: SyncScope, project: str | None) -> list[GitLabProject]:
        if scope == "project" and project:
            self._logger.debug("Resolving GitLab project", {"project": project})
            return [self._gitlab.get_project(normalize_project_reference(project, self._config.gitlab.base_url))]
        if self._config.repositories.discovery.mode == "explicit":
            self._logger.debug("No GitLab discovery configured for explicit mode")
            return []

        discovered: list[GitLabProject] = []
        for group in self._config.repositories.discovery.groups:
            self._logger.info(
                "Listing GitLab group projects",
                {"group": group, "includeSubgroups": self._config.repositories.discovery.include_subgroups},
            )
            discovered.extend(
                self._gitlab.list_group_projects(
                    group,
                    self._config.repositories.discovery.include_subgroups,
                )
            )
        return [item for item in discovered if self._project_allowed(item)]

    def _project_allowed(self, project: GitLabProject) -> bool:
        if not self._config.repositories.discovery.include_archived and project.archived:
            return False
        spec = PathSpec.from_lines(GitWildMatchPattern, self._config.repositories.exclude)
        return not spec.match_file(project.path_with_namespace)

    def _sync_project(self, project: GitLabProject, *, force: bool) -> dict[str, int | bool]:
        if not self._project_allowed(project):
            self._logger.info("Skipping excluded GitLab project", {"project": project.path_with_namespace})
            return {"updated": False, "filesIndexed": 0, "filesDeleted": 0}

        repo = self._to_repository_record(project)
        return self._sync_repository_record(repo, force=force)

    def _sync_repository_record(self, repo: RepositoryRecord, *, force: bool) -> dict[str, int | bool]:
        lock_dir = str(Path(self._config.index.data_dir) / "locks")
        self._logger.info("Repository sync started", {"project": repo.project_path, "force": force})
        with self._locks.lock(lock_dir, short_hash(repo.project_path)):
            auth_config = self._config
            if self._config.gitlab.auth.mode == "anonymous" and os.environ.get(self._config.gitlab.auth.token_env):
                auth_config = self._config.__class__(
                    **{
                        **self._config.__dict__,
                        "gitlab": self._config.gitlab.__class__(
                            base_url=self._config.gitlab.base_url,
                            auth=AuthConfig(mode="env", token_env=self._config.gitlab.auth.token_env),
                        ),
                    }
                )
            auth = resolve_gitlab_auth(auth_config, require_token=auth_config.gitlab.auth.mode == "env")
            env = git_http_env(auth_config, auth)
            Path(repo.local_path).parent.mkdir(parents=True, exist_ok=True)
            self._logger.debug(
                "Repository sync lock acquired",
                {"project": repo.project_path, "authMode": auth_config.gitlab.auth.mode, "localPath": repo.local_path},
            )

            old_sha = repo.head_sha
            cloned = False
            if not (Path(repo.local_path) / ".git").exists():
                self._clone_repository(repo, env)
                cloned = True
            else:
                old_sha = self._safe_rev_parse(repo.local_path)
                self._logger.info("Fetching repository", {"project": repo.project_path, "branch": repo.default_branch})
                self._git.run(
                    ["fetch", "--depth", str(self._config.sync.depth), "origin", repo.default_branch],
                    cwd=repo.local_path,
                    env=env,
                )
                self._git.run(["checkout", "-B", repo.default_branch, "FETCH_HEAD"], cwd=repo.local_path, env=env)

            new_sha = self._safe_rev_parse(repo.local_path)
            if not new_sha:
                raise CompanyKbError(
                    "GIT_HEAD_MISSING",
                    "Unable to determine repository HEAD after sync.",
                    safe_details=repo.local_path,
                )

            updated_repo = RepositoryRecord(
                **{
                    **repo.__dict__,
                    "head_sha": new_sha,
                    "last_sync_at": datetime.now(UTC).isoformat(),
                    "accessible": True,
                }
            )
            self._store.upsert_repository(updated_repo)

            if not force and not cloned and old_sha == new_sha:
                self._logger.info(
                    "Repository unchanged; indexing skipped",
                    {"project": repo.project_path, "headSha": new_sha},
                )
                return {"updated": False, "filesIndexed": 0, "filesDeleted": 0}

            full_reindex = force or cloned or not old_sha
            changed = (
                self._list_markdown_files(repo.local_path)
                if full_reindex
                else self._changed_markdown_files(repo.local_path, old_sha, new_sha)
            )
            if changed is None:
                full_reindex = True
                changed = self._list_markdown_files(repo.local_path)
            pruned = self._prune_stale_documents(updated_repo, changed) if full_reindex else 0
            indexed, deleted = self._index_files(updated_repo, changed, new_sha)
            deleted += pruned
            self._logger.info(
                "Repository sync completed",
                {
                    "project": repo.project_path,
                    "oldSha": old_sha,
                    "newSha": new_sha,
                    "cloned": cloned,
                    "changedFiles": len(changed),
                    "filesIndexed": indexed,
                    "filesDeleted": deleted,
                    "fullReindex": full_reindex,
                },
            )
            return {"updated": True, "filesIndexed": indexed, "filesDeleted": deleted}

    def _clone_repository(self, repo: RepositoryRecord, env: dict[str, str]) -> None:
        path = Path(repo.local_path)
        if path.exists():
            import shutil

            self._logger.warn("Removing corrupt or stale repository cache before clone", {"project": repo.project_path})
            shutil.rmtree(path)
        args = ["clone"]
        if self._config.sync.shallow:
            args.extend(["--depth", str(self._config.sync.depth), "--filter=blob:none"])
        args.extend(["--branch", repo.default_branch, repo.clone_url, repo.local_path])
        self._logger.info("Cloning repository", {"project": repo.project_path, "branch": repo.default_branch})
        self._git.run(args, env=env)
        if self._config.sync.sparse_checkout.enabled:
            try:
                self._git.run(
                    ["sparse-checkout", "set", *self._config.sync.sparse_checkout.patterns],
                    cwd=repo.local_path,
                    env=env,
                )
            except Exception as exc:
                self._logger.warn(
                    "Sparse checkout failed; repository remains shallow clone",
                    {"project": repo.project_path, "error": str(exc)},
                )

    def _index_files(
        self,
        repo: RepositoryRecord,
        changed_files: list[dict[str, str]],
        commit_sha: str,
    ) -> tuple[int, int]:
        files_indexed = 0
        files_deleted = 0
        for changed in changed_files:
            file_path = normalize_posix_path(changed["path"])
            if not is_markdown_path(file_path) or self._excluded_path(file_path):
                self._logger.debug(
                    "Skipping non-indexable changed path",
                    {"project": repo.project_path, "path": file_path, "status": changed["status"]},
                )
                continue
            if changed["status"].startswith("D"):
                self._vector_index.delete(self._store.list_chunk_ids_for_document_path(repo.id, file_path))
                self._store.delete_document_by_path(repo.id, file_path)
                files_deleted += 1
                self._logger.info("Deleted indexed document", {"project": repo.project_path, "path": file_path})
                continue
            abs_path = Path(repo.local_path) / file_path
            if not abs_path.exists() or not abs_path.is_file() or abs_path.stat().st_size > 2 * 1024 * 1024:
                self._logger.warn(
                    "Skipping changed Markdown file because it is missing, not a file, or too large",
                    {"project": repo.project_path, "path": file_path},
                )
                continue
            raw = abs_path.read_text(encoding="utf-8")
            parsed = self._indexer.parse(raw)
            last_commit = self._last_commit_for_file(repo.local_path, file_path)
            document = make_document_record(
                repo=repo,
                file_path=file_path,
                commit_sha=commit_sha,
                blob_sha=blob_sha(raw),
                title=parsed.title,
                frontmatter=parsed.frontmatter,
                line_count=parsed.line_count,
                size_bytes=abs_path.stat().st_size,
                last_commit_at=last_commit["date"],
            )
            chunks = self._indexer.materialize_chunks(
                repo=repo,
                file_path=file_path,
                commit_sha=commit_sha,
                parsed=parsed,
            )
            self._vector_index.delete(self._store.list_chunk_ids_for_document_path(repo.id, file_path))
            self._store.replace_document(document, chunks)
            self._upsert_vectors(chunks)
            files_indexed += 1
            self._logger.debug(
                "Indexed Markdown document",
                {"project": repo.project_path, "path": file_path, "chunks": len(chunks)},
            )
        return files_indexed, files_deleted

    def _upsert_vectors(self, chunks) -> None:
        if not self._config.index.semantic_search:
            self._logger.debug("Vector upsert skipped because semantic search is disabled")
            return
        if not self._vector_index.is_enabled() or not self._embedding_provider.is_enabled():
            self._logger.warn("Vector upsert skipped because vector index or embedding provider is disabled")
            return
        embeddings = self._embedding_provider.embed_documents([chunk.content for chunk in chunks])
        embedded = [
            EmbeddedChunk(
                chunk_id=chunk.id,
                content_hash=chunk.content_hash,
                model=self._embedding_provider.model,
                embedding=embedding,
            )
            for chunk, embedding in zip(chunks, embeddings, strict=True)
        ]
        self._vector_index.upsert(embedded)
        self._logger.debug(
            "Vector embeddings upserted", {"chunks": len(embedded), "model": self._embedding_provider.model}
        )

    def _changed_markdown_files(self, repo_path: str, old_sha: str, new_sha: str) -> list[dict[str, str]] | None:
        try:
            output = self._git.run(
                ["diff", "--name-status", old_sha, new_sha, "--", "*.md", "*.mdx", "README*"],
                cwd=repo_path,
            )
            return _parse_name_status(output)
        except Exception as exc:
            self._logger.warn("Git diff failed; falling back to full Markdown file listing", {"error": str(exc)})
            return None

    def _list_markdown_files(self, repo_path: str) -> list[dict[str, str]]:
        output = self._git.run(["ls-files"], cwd=repo_path)
        return [
            {"status": "A", "path": line.strip()}
            for line in output.splitlines()
            if line.strip() and is_markdown_path(line.strip())
        ]

    def _last_commit_for_file(self, repo_path: str, file_path: str) -> dict[str, str | None]:
        try:
            output = self._git.run(
                ["log", "-1", "--format=%H%x09%cI", "--", file_path],
                cwd=repo_path,
                timeout_seconds=30,
            )
            sha, _, date = output.partition("\t")
            return {"sha": sha or None, "date": date or None}
        except Exception:
            return {"sha": None, "date": None}

    def _prune_stale_documents(self, repo: RepositoryRecord, current_files: list[dict[str, str]]) -> int:
        current_paths = {
            normalize_posix_path(item["path"])
            for item in current_files
            if not item["status"].startswith("D")
            and is_markdown_path(item["path"])
            and not self._excluded_path(item["path"])
        }
        deleted = 0
        for indexed_path in self._store.list_document_paths_for_repository(repo.id):
            if indexed_path in current_paths:
                continue
            self._vector_index.delete(self._store.list_chunk_ids_for_document_path(repo.id, indexed_path))
            self._store.delete_document_by_path(repo.id, indexed_path)
            deleted += 1
            self._logger.info("Pruned stale indexed document", {"project": repo.project_path, "path": indexed_path})
        return deleted

    def _safe_rev_parse(self, repo_path: str) -> str | None:
        try:
            return self._git.run(["rev-parse", "HEAD"], cwd=repo_path, timeout_seconds=30)
        except Exception:
            return None

    def _to_repository_record(self, project: GitLabProject) -> RepositoryRecord:
        host = urlparse(self._config.gitlab.base_url).netloc
        local_path = os.path.join(
            self._config.sync.cache_dir,
            slug_host(host),
            encode_project_path(project.path_with_namespace),
            "worktree",
        )
        clone_url = (
            project.ssh_url_to_repo
            if self._config.gitlab.auth.mode == "ssh-agent" and project.ssh_url_to_repo
            else project.http_url_to_repo
        )
        return RepositoryRecord(
            id=f"gitlab_{sha256(f'{host}:{project.path_with_namespace}')[:32]}",
            host=host,
            project_id=project.id,
            project_path=project.path_with_namespace,
            default_branch=project.default_branch,
            clone_url=clone_url,
            web_url=project.web_url,
            local_path=local_path,
        )

    def _excluded_path(self, file_path: str) -> bool:
        spec = PathSpec.from_lines(GitWildMatchPattern, self._config.repositories.exclude)
        return spec.match_file(file_path)


def _parse_name_status(output: str) -> list[dict[str, str]]:
    changes: list[dict[str, str]] = []
    for line in output.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if parts[0].startswith("R") and len(parts) >= 3:
            changes.append({"status": parts[0], "path": parts[2]})
        elif len(parts) >= 2:
            changes.append({"status": parts[0], "path": parts[1]})
        else:
            changes.append({"status": "M", "path": line.strip()})
    return changes
