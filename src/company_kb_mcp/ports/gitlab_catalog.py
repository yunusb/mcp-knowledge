from __future__ import annotations

from typing import Protocol

from company_kb_mcp.domain.models import GitLabProject


class GitLabCatalogPort(Protocol):
    def validate_auth(self) -> dict[str, str | bool | None]: ...

    def get_project(self, project_path: str) -> GitLabProject: ...

    def list_group_projects(self, group_path: str, include_subgroups: bool) -> list[GitLabProject]: ...
