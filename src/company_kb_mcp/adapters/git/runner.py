from __future__ import annotations

import shutil
import subprocess

from company_kb_mcp.domain.errors import CompanyKbError
from company_kb_mcp.ports.git_runner import GitRunnerPort


class SubprocessGitRunner(GitRunnerPort):
    def run(
        self,
        args: list[str],
        *,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_seconds: int = 60,
    ) -> str:
        command = ["git", *args]
        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                env=env,
                timeout=timeout_seconds,
                check=False,
                text=True,
                capture_output=True,
            )
        except FileNotFoundError as exc:
            raise CompanyKbError(
                "GIT_NOT_FOUND",
                "git command is not available.",
                suggested_action="Install Git and make sure it is on PATH.",
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise CompanyKbError(
                "GIT_TIMEOUT",
                "git command timed out.",
                safe_details=f"git {' '.join(args[:3])}",
            ) from exc

        if completed.returncode != 0:
            stderr = _redact(completed.stderr.strip())
            raise CompanyKbError(
                "GIT_COMMAND_FAILED",
                "git command failed.",
                safe_details=stderr or f"exit code {completed.returncode}",
            )
        return completed.stdout.strip()

    def available(self) -> bool:
        return shutil.which("git") is not None


def _redact(value: str) -> str:
    return value.replace("PRIVATE-TOKEN", "[redacted]")
