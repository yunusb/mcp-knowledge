from __future__ import annotations

import os
from dataclasses import dataclass

from company_kb_mcp.domain.errors import CompanyKbError
from company_kb_mcp.domain.models import CompanyKbConfig


@dataclass(frozen=True)
class GitLabAuth:
    mode: str
    token: str | None = None


def resolve_gitlab_auth(config: CompanyKbConfig, *, require_token: bool = False) -> GitLabAuth:
    mode = config.gitlab.auth.mode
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
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = "http.extraHeader"
        env["GIT_CONFIG_VALUE_0"] = f"PRIVATE-TOKEN: {auth.token}"
    return env
