from __future__ import annotations

import hashlib
import posixpath
import re
import urllib.parse


def sha256(value: str | bytes) -> str:
    data = value.encode("utf-8") if isinstance(value, str) else value
    return hashlib.sha256(data).hexdigest()


def short_hash(value: str) -> str:
    return sha256(value)[:12]


def normalize_posix_path(value: str) -> str:
    normalized = value.replace("\\", "/")
    normalized = posixpath.normpath(normalized)
    return "" if normalized == "." else normalized.lstrip("/")


def encode_project_path(value: str) -> str:
    return urllib.parse.quote(value, safe="")


def api_project_path(value: str) -> str:
    return urllib.parse.quote(value, safe="")


def slug_host(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9.-]+", "-", value).strip("-").lower()


def is_markdown_path(value: str) -> bool:
    path = normalize_posix_path(value)
    name = path.rsplit("/", 1)[-1].lower()
    return name == "readme" or name.startswith("readme.") or path.lower().endswith((".md", ".mdx"))


def approximate_token_count(text: str) -> int:
    return len(re.findall(r"\S+", text))


def truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return f"{text[: max(0, max_chars - 3)].rstrip()}..."
