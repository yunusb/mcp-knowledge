from __future__ import annotations

from pathlib import Path

import pytest

from company_kb_mcp.adapters.gitlab.auth import resolve_gitlab_auth
from company_kb_mcp.domain.errors import CompanyKbError
from scripts.check_conventional_commit import main as commitlint_main
from tests.helpers.factories import make_config


def test_env_auth_requires_token_when_needed(monkeypatch, tmp_path) -> None:
    config = make_config(tmp_path, auth_mode="env")
    monkeypatch.delenv("GITLAB_TOKEN", raising=False)

    with pytest.raises(CompanyKbError) as exc:
        resolve_gitlab_auth(config, require_token=True)

    assert exc.value.safe_error.code == "GITLAB_TOKEN_MISSING"


def test_commitlint_accepts_conventional_subject(tmp_path: Path, monkeypatch) -> None:
    message = tmp_path / "COMMIT_EDITMSG"
    message.write_text("feat: migrate server to python\n", encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["check", str(message)])

    assert commitlint_main() == 0


def test_commitlint_rejects_plain_subject(tmp_path: Path, monkeypatch) -> None:
    message = tmp_path / "COMMIT_EDITMSG"
    message.write_text("bad commit\n", encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["check", str(message)])

    assert commitlint_main() == 1
