from __future__ import annotations

from company_kb_mcp.domain.citations import canonical_gitlab_blob_url
from company_kb_mcp.domain.security import redact_secrets
from company_kb_mcp.domain.utils import encode_project_path, is_markdown_path, normalize_posix_path
from tests.helpers.factories import make_repo


def test_path_helpers_and_citation(tmp_path) -> None:
    repo = make_repo(tmp_path)

    assert normalize_posix_path("\\docs\\rollback.md") == "docs/rollback.md"
    assert encode_project_path("engineering/platform/runbooks") == "engineering%2Fplatform%2Frunbooks"
    assert is_markdown_path("README")
    assert canonical_gitlab_blob_url(repo, "docs/rollback.md", "abc123", 4, 7).endswith(
        "/-/blob/abc123/docs/rollback.md#L4-7"
    )


def test_redacts_common_secret_shapes() -> None:
    result = redact_secrets("password: supersecret\nAuthorization: Bearer abcdefghijklmnopqrstuvwxyz")

    assert result.redactions_applied is True
    assert "supersecret" not in result.text
    assert "abcdefghijklmnopqrstuvwxyz" not in result.text
