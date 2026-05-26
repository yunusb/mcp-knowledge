from __future__ import annotations

from urllib.parse import quote

from company_kb_mcp.domain.models import RepositoryRecord
from company_kb_mcp.domain.utils import normalize_posix_path


def canonical_gitlab_blob_url(
    repo: RepositoryRecord,
    file_path: str,
    commit_sha: str,
    line_start: int | None = None,
    line_end: int | None = None,
) -> str:
    base = repo.web_url.rstrip("/")
    encoded_path = "/".join(quote(part) for part in normalize_posix_path(file_path).split("/"))
    url = f"{base}/-/blob/{commit_sha}/{encoded_path}"
    if line_start and line_end:
        url = f"{url}#L{line_start}-{line_end}"
    elif line_start:
        url = f"{url}#L{line_start}"
    return url
