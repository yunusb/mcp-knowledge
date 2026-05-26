from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from company_kb_mcp.domain.models import LoggingConfig


class Logger:
    def __init__(self, config: LoggingConfig) -> None:
        self._logger = logging.getLogger("company-kb")
        self._logger.handlers.clear()
        self._logger.setLevel(getattr(logging, config.level.upper(), logging.INFO))
        self._logger.propagate = False

        formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        handler: logging.Handler
        if config.log_file:
            path = Path(config.log_file).expanduser()
            path.parent.mkdir(parents=True, exist_ok=True)
            handler = logging.FileHandler(path, encoding="utf-8")
        else:
            handler = logging.NullHandler()
        handler.setFormatter(formatter)
        self._logger.addHandler(handler)

    def debug(self, message: str, data: dict[str, Any] | None = None) -> None:
        self._log(logging.DEBUG, message, data)

    def info(self, message: str, data: dict[str, Any] | None = None) -> None:
        self._log(logging.INFO, message, data)

    def warn(self, message: str, data: dict[str, Any] | None = None) -> None:
        self._log(logging.WARNING, message, data)

    def error(self, message: str, data: dict[str, Any] | None = None) -> None:
        self._log(logging.ERROR, message, data)

    def _log(self, level: int, message: str, data: dict[str, Any] | None) -> None:
        suffix = f" {json.dumps(data, sort_keys=True, default=str)}" if data else ""
        self._logger.log(level, "%s%s", message, suffix)
