from __future__ import annotations

from pathlib import Path

import pytest

from company_kb_mcp.adapters.gitlab.auth import git_http_env, resolve_gitlab_auth
from company_kb_mcp.domain.errors import CompanyKbError
from scripts.check_conventional_commit import main as commitlint_main
from tests.helpers.factories import make_config


def test_env_auth_requires_token_when_needed(monkeypatch, tmp_path) -> None:
    config = make_config(tmp_path, auth_mode="env")
    monkeypatch.delenv("GITLAB_TOKEN", raising=False)

    with pytest.raises(CompanyKbError) as exc:
        resolve_gitlab_auth(config, require_token=True)

    assert exc.value.safe_error.code == "GITLAB_TOKEN_MISSING"


def test_anonymous_auth_does_not_require_token(monkeypatch, tmp_path) -> None:
    config = make_config(tmp_path, auth_mode="anonymous")
    monkeypatch.delenv("GITLAB_TOKEN", raising=False)

    auth = resolve_gitlab_auth(config, require_token=True)

    assert auth.mode == "anonymous"
    assert auth.token is None


def test_git_http_env_uses_askpass_without_writing_token(monkeypatch, tmp_path) -> None:
    config = make_config(tmp_path, auth_mode="env")
    monkeypatch.setenv("GITLAB_TOKEN", "secret-token-value")
    auth = resolve_gitlab_auth(config, require_token=True)

    env = git_http_env(config, auth)
    askpass = Path(env["GIT_ASKPASS"])

    assert askpass.exists()
    assert "secret-token-value" not in askpass.read_text(encoding="utf-8")
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["COMPANY_KB_GIT_PASSWORD"] == "secret-token-value"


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
