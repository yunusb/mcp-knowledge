from __future__ import annotations

import os
import platform
from pathlib import Path

APP_NAME = "company-kb"


def platform_config_path() -> Path:
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME / "config.yaml"
    if system == "Windows":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / APP_NAME / "config.yaml"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP_NAME / "config.yaml"


def platform_cache_dir() -> Path:
    if value := os.environ.get("COMPANY_KB_CACHE_DIR"):
        return Path(value).expanduser()
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library" / "Caches" / APP_NAME / "repos"
    if system == "Windows":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / APP_NAME / "repos"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / APP_NAME / "repos"


def platform_data_dir() -> Path:
    if value := os.environ.get("COMPANY_KB_DATA_DIR"):
        return Path(value).expanduser()
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME / "index"
    if system == "Windows":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / APP_NAME / "index"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_NAME / "index"


def platform_log_file() -> Path:
    if value := os.environ.get("COMPANY_KB_LOG_FILE"):
        return Path(value).expanduser()
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library" / "Logs" / APP_NAME / "company-kb-mcp.log"
    if system == "Windows":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / APP_NAME / "logs" / "company-kb-mcp.log"
    state_home = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return state_home / APP_NAME / "logs" / "company-kb-mcp.log"


def expand_path(value: str | None, default: Path) -> str:
    if not value:
        return str(default)
    return str(Path(value).expanduser())
