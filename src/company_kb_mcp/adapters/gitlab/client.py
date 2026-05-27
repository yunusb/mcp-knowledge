from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from company_kb_mcp.adapters.gitlab.auth import resolve_gitlab_auth
from company_kb_mcp.domain.errors import CompanyKbError
from company_kb_mcp.domain.models import CompanyKbConfig, GitLabProject
from company_kb_mcp.domain.utils import api_project_path
from company_kb_mcp.ports.gitlab_catalog import GitLabCatalogPort


class GitLabClient(GitLabCatalogPort):
    def __init__(self, config: CompanyKbConfig) -> None:
        self._config = config
        self._base = config.gitlab.base_url.rstrip("/")

    def validate_auth(self) -> dict[str, str | bool | None]:
        if self._config.gitlab.auth.mode == "anonymous":
            return {"authenticated": False, "message": "Using anonymous GitLab access for public repositories."}
        try:
            data = self._request_json("/api/v4/user")
            return {
                "authenticated": True,
                "message": f"Authenticated as {data.get('username') or data.get('name') or 'GitLab user'}.",
            }
        except CompanyKbError as exc:
            return {"authenticated": False, "message": exc.safe_error.message}

    def get_project(self, project_path: str) -> GitLabProject:
        data = self._request_json(f"/api/v4/projects/{api_project_path(project_path)}")
        return _project_from_json(data)

    def list_group_projects(self, group_path: str, include_subgroups: bool) -> list[GitLabProject]:
        query = urllib.parse.urlencode(
            {
                "include_subgroups": str(include_subgroups).lower(),
                "per_page": "100",
                "simple": "true",
            }
        )
        page = 1
        projects: list[GitLabProject] = []
        while True:
            data = self._request_json(f"/api/v4/groups/{api_project_path(group_path)}/projects?{query}&page={page}")
            if not isinstance(data, list):
                raise CompanyKbError("GITLAB_RESPONSE_INVALID", "GitLab returned an invalid project list response.")
            projects.extend(_project_from_json(project) for project in data)
            if len(data) < 100:
                break
            page += 1
        return projects

    def _request_json(self, path: str) -> Any:
        auth = resolve_gitlab_auth(self._config, require_token=self._config.gitlab.auth.mode == "env")
        url = f"{self._base}{path}"
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        if auth.token:
            request.add_header("PRIVATE-TOKEN", auth.token)

        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in {401, 403}:
                raise CompanyKbError(
                    "GITLAB_AUTH_FAILED",
                    "GitLab authentication failed.",
                    safe_details=f"GET {path} returned {exc.code}",
                    suggested_action="Configure a valid token or sign in again.",
                ) from exc
            if exc.code == 404:
                raise CompanyKbError(
                    "GITLAB_NOT_FOUND",
                    "GitLab project or group was not found or is not accessible.",
                    safe_details=f"GET {path} returned 404",
                ) from exc
            raise CompanyKbError(
                "GITLAB_REQUEST_FAILED",
                "GitLab request failed.",
                safe_details=f"GET {path} returned {exc.code}",
            ) from exc
        except urllib.error.URLError as exc:
            raise CompanyKbError(
                "GITLAB_NETWORK_FAILED",
                "GitLab request failed because the network was unavailable.",
                safe_details=str(exc.reason),
            ) from exc


def _project_from_json(data: dict[str, Any]) -> GitLabProject:
    return GitLabProject(
        id=int(data["id"]),
        path_with_namespace=str(data["path_with_namespace"]),
        default_branch=str(data.get("default_branch") or "main"),
        http_url_to_repo=str(data["http_url_to_repo"]),
        ssh_url_to_repo=data.get("ssh_url_to_repo"),
        web_url=str(data["web_url"]),
        archived=bool(data.get("archived", False)),
    )
