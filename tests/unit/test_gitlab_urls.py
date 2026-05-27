from __future__ import annotations

import pytest

from company_kb_mcp.domain.errors import CompanyKbError
from company_kb_mcp.domain.gitlab_urls import normalize_project_reference, parse_gitlab_repository_url


def test_parse_gitlab_https_repository_url() -> None:
    parsed = parse_gitlab_repository_url(
        "https://gitlab.com:8443/engineering/platform/runbooks/-/blob/main/docs/rollback.md"
    )

    assert parsed.base_url == "https://gitlab.com:8443"
    assert parsed.host == "gitlab.com"
    assert parsed.project_path == "engineering/platform/runbooks"


def test_parse_gitlab_ssh_repository_url() -> None:
    parsed = parse_gitlab_repository_url("git@gitlab.example.com:engineering/platform/runbooks.git")

    assert parsed.base_url == "https://gitlab.example.com"
    assert parsed.host == "gitlab.example.com"
    assert parsed.project_path == "engineering/platform/runbooks"


def test_parse_gitlab_ssh_scheme_repository_url() -> None:
    parsed = parse_gitlab_repository_url("ssh://git@gitlab.example.com:2222/engineering/platform/runbooks.git")

    assert parsed.base_url == "https://gitlab.example.com:2222"
    assert parsed.host == "gitlab.example.com"
    assert parsed.project_path == "engineering/platform/runbooks"


def test_parse_rejects_invalid_repository_url() -> None:
    with pytest.raises(CompanyKbError) as exc:
        parse_gitlab_repository_url("https://gitlab.com/no-project")

    assert exc.value.safe_error.code == "GITLAB_URL_INVALID"


def test_normalize_project_reference_rejects_mismatched_hosts() -> None:
    with pytest.raises(CompanyKbError) as exc:
        normalize_project_reference("https://gitlab.other.example.com/group/project.git", "https://gitlab.example.com")

    assert exc.value.safe_error.code == "GITLAB_HOST_MISMATCH"
