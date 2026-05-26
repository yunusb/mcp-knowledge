from __future__ import annotations

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from company_kb_mcp.domain.errors import CompanyKbError


class LockManager:
    @contextmanager
    def lock(self, directory: str, name: str, timeout_seconds: int = 30) -> Iterator[None]:
        lock_dir = Path(directory)
        lock_dir.mkdir(parents=True, exist_ok=True)
        lock_path = lock_dir / f"{name}.lock"
        start = time.monotonic()
        fd: int | None = None
        while fd is None:
            try:
                fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.write(fd, str(os.getpid()).encode("utf-8"))
            except FileExistsError:
                if time.monotonic() - start > timeout_seconds:
                    raise CompanyKbError(
                        "LOCK_TIMEOUT",
                        "Timed out waiting for repository sync lock.",
                        safe_details=str(lock_path),
                    ) from None
                time.sleep(0.05)

        try:
            yield
        finally:
            if fd is not None:
                os.close(fd)
            with suppress(FileNotFoundError):
                lock_path.unlink()
