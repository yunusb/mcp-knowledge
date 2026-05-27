from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass

from company_kb_mcp.domain.errors import CompanyKbError


@dataclass(frozen=True)
class GitLabRepositoryUrl:
    base_url: str
    host: str
    project_path: str


def parse_gitlab_repository_url(value: str) -> GitLabRepositoryUrl:
    raw = value.strip()
    if not raw:
        raise CompanyKbError(
            "GITLAB_URL_INVALID",
            "GitLab repository URL is empty.",
            suggested_action="Provide a GitLab HTTPS or SSH repository URL.",
        )

    if _looks_like_scp_url(raw):
        return _parse_scp_url(raw)

    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme in {"http", "https"}:
        host = parsed.hostname or ""
        return GitLabRepositoryUrl(
            base_url=f"{parsed.scheme}://{_netloc_without_userinfo(parsed)}",
            host=host,
            project_path=_project_path_from_url_path(parsed.path),
        )
    if parsed.scheme == "ssh":
        host = parsed.hostname or ""
        return GitLabRepositoryUrl(
            base_url=f"https://{_netloc_without_userinfo(parsed)}",
            host=host,
            project_path=_project_path_from_url_path(parsed.path),
        )

    raise CompanyKbError(
        "GITLAB_URL_INVALID",
        "Unsupported GitLab repository URL.",
        safe_details="Expected an HTTPS URL, ssh:// URL, or git@gitlab.example.com:group/project.git form.",
    )


def normalize_project_reference(value: str, default_base_url: str) -> str:
    if _is_url_like(value):
        parsed = parse_gitlab_repository_url(value)
        default_host = urllib.parse.urlparse(default_base_url).hostname
        if default_host and parsed.host and parsed.host != default_host:
            raise CompanyKbError(
                "GITLAB_HOST_MISMATCH",
                "Repository URL host does not match configured GitLab host.",
                safe_details=f"Configured host is {default_host}; repository URL host is {parsed.host}.",
                suggested_action="Use company_kb_sync_repository for ad hoc URLs from other GitLab hosts.",
            )
        return parsed.project_path
    return _strip_git_suffix(value.strip().strip("/"))


def _is_url_like(value: str) -> bool:
    return "://" in value or _looks_like_scp_url(value)


def _looks_like_scp_url(value: str) -> bool:
    return "://" not in value and bool(re.match(r"^[^@\s]+@[^:\s]+:.+", value))


def _parse_scp_url(value: str) -> GitLabRepositoryUrl:
    _, _, rest = value.partition("@")
    host, _, path = rest.partition(":")
    if not host or not path:
        raise CompanyKbError("GITLAB_URL_INVALID", "Invalid GitLab SSH repository URL.")
    return GitLabRepositoryUrl(
        base_url=f"https://{host}",
        host=host,
        project_path=_project_path_from_url_path(path),
    )


def _netloc_without_userinfo(parsed: urllib.parse.ParseResult) -> str:
    netloc = parsed.netloc.rsplit("@", 1)[-1]
    return netloc


def _project_path_from_url_path(value: str) -> str:
    path = urllib.parse.unquote(value).strip("/")
    if "/-/" in path:
        path = path.split("/-/", 1)[0]
    path = _strip_git_suffix(path)
    if path.count("/") < 1:
        raise CompanyKbError(
            "GITLAB_URL_INVALID",
            "GitLab repository URL does not include a namespace and project.",
            safe_details=value,
        )
    return path


def _strip_git_suffix(value: str) -> str:
    return value[:-4] if value.endswith(".git") else value
