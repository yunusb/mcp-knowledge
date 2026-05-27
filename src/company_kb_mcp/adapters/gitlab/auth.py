from __future__ import annotations

import os
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

from company_kb_mcp.domain.errors import CompanyKbError
from company_kb_mcp.domain.models import CompanyKbConfig


@dataclass(frozen=True)
class GitLabAuth:
    mode: str
    token: str | None = None


def resolve_gitlab_auth(config: CompanyKbConfig, *, require_token: bool = False) -> GitLabAuth:
    mode = config.gitlab.auth.mode
    if mode == "anonymous":
        return GitLabAuth(mode=mode)

    if mode == "env":
        token = os.environ.get(config.gitlab.auth.token_env)
        if require_token and not token:
            raise CompanyKbError(
                "GITLAB_TOKEN_MISSING",
                "GitLab token is not configured.",
                safe_details=f"Expected environment variable {config.gitlab.auth.token_env}.",
                suggested_action=f"Set {config.gitlab.auth.token_env} or change gitlab.auth.mode.",
            )
        return GitLabAuth(mode=mode, token=token)

    if mode == "ssh-agent":
        return GitLabAuth(mode=mode)

    raise CompanyKbError(
        "AUTH_MODE_UNSUPPORTED",
        f"GitLab auth mode is not implemented in the Python MVP: {mode}.",
        suggested_action="Use gitlab.auth.mode: env with GITLAB_TOKEN, or ssh-agent for clone-only workflows.",
    )


def git_http_env(config: CompanyKbConfig, auth: GitLabAuth) -> dict[str, str]:
    env = os.environ.copy()
    if auth.token:
        askpass = _ensure_git_askpass(config)
        env["GIT_ASKPASS"] = askpass
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["COMPANY_KB_GIT_USERNAME"] = "company-kb"
        env["COMPANY_KB_GIT_PASSWORD"] = auth.token
    return env


def _ensure_git_askpass(config: CompanyKbConfig) -> str:
    directory = Path(config.index.data_dir) / "bin"
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / "git-askpass.py"
    script.write_text(
        "\n".join(
            [
                "#!/usr/bin/env python3",
                "import os",
                "import sys",
                "prompt = sys.argv[1].lower() if len(sys.argv) > 1 else ''",
                "key = 'COMPANY_KB_GIT_USERNAME' if 'username' in prompt else 'COMPANY_KB_GIT_PASSWORD'",
                "print(os.environ.get(key, ''))",
                "",
            ]
        ),
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    if os.name != "nt":
        return str(script)

    wrapper = directory / "git-askpass.bat"
    wrapper.write_text(f'@echo off\n"{sys.executable}" "{script}" %*\n', encoding="utf-8")
    return str(wrapper)
