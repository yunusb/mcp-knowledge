from __future__ import annotations

import re
import sys
from pathlib import Path

ALLOWED_TYPES = {
    "build",
    "chore",
    "ci",
    "docs",
    "feat",
    "fix",
    "perf",
    "refactor",
    "revert",
    "style",
    "test",
}

PATTERN = re.compile(rf"^({'|'.join(sorted(ALLOWED_TYPES))})(\([a-z0-9_.-]+\))?!?: .+")


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: check_conventional_commit.py <commit-msg-file>", file=sys.stderr)
        return 2

    message = Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
    subject = next((line.strip() for line in message if line.strip() and not line.startswith("#")), "")
    if PATTERN.match(subject):
        return 0

    allowed = ", ".join(sorted(ALLOWED_TYPES))
    print(
        "Commit message must follow Conventional Commits, for example: feat: add search adapter\n"
        f"Allowed types: {allowed}\n"
        f"Received: {subject!r}",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
