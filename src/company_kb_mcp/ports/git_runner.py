from __future__ import annotations

from typing import Protocol


class GitRunnerPort(Protocol):
    def run(
        self,
        args: list[str],
        *,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_seconds: int = 60,
    ) -> str: ...

    def available(self) -> bool: ...
