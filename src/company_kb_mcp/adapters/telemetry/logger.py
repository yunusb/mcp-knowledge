from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from company_kb_mcp.domain.models import LoggingConfig
from company_kb_mcp.domain.security import redact_secrets

SENSITIVE_KEYS = {
    "accesstoken",
    "apikey",
    "api_key",
    "authorization",
    "password",
    "passwd",
    "private_token",
    "refreshtoken",
    "secret",
    "token",
}


class Logger:
    def __init__(self, config: LoggingConfig, *, stream: str | None = None) -> None:
        self._logger = logging.getLogger("company-kb")
        self._logger.handlers.clear()
        self._logger.setLevel(getattr(logging, config.level.upper(), logging.INFO))
        self._logger.propagate = False

        formatter = logging.Formatter("%(message)s")
        handler: logging.Handler
        if config.log_file:
            path = Path(config.log_file).expanduser()
            path.parent.mkdir(parents=True, exist_ok=True)
            handler = logging.FileHandler(path, encoding="utf-8")
        else:
            output = stream or config.stream
            handler = logging.StreamHandler(sys.stderr if output == "stderr" else sys.stdout)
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
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": logging.getLevelName(level).lower(),
            "message": message,
        }
        if data:
            payload["data"] = _sanitize(data)
        text = json.dumps(payload, sort_keys=True, default=str)
        self._logger.log(level, "%s", redact_secrets(text).text)


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        sanitized = {}
        for key, item in value.items():
            normalized_key = str(key).lower().replace("-", "_")
            sanitized[key] = "[redacted]" if normalized_key in SENSITIVE_KEYS else _sanitize(item)
        return sanitized
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_sanitize(item) for item in value)
    if isinstance(value, str):
        return redact_secrets(value).text
    return value
