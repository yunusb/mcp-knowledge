from __future__ import annotations

from pathlib import Path

from company_kb_mcp.adapters.config.default_paths import platform_cache_dir, platform_data_dir, platform_log_file
from company_kb_mcp.adapters.config.loader import load_config


def test_load_config_applies_defaults_and_expands_paths(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        """
gitlab:
  baseUrl: https://gitlab.example.com
repositories:
  allowlist:
    - engineering/platform/runbooks
sync:
  cacheDir: ~/company-kb-test/repos
index:
  dataDir: ~/company-kb-test/index
""",
        encoding="utf-8",
    )

    config = load_config(str(config_path))

    assert config.gitlab.base_url == "https://gitlab.example.com"
    assert config.gitlab.auth.mode == "anonymous"
    assert config.gitlab.auth.token_env == "GITLAB_TOKEN"
    assert config.repositories.allowlist == ["engineering/platform/runbooks"]
    assert config.sync.cache_dir.startswith(str(Path.home()))
    assert config.index.keyword_search is True
    assert config.index.semantic_search is False
    assert config.index.embedding.provider == "fastembed"
    assert config.index.embedding.model == "BAAI/bge-small-en-v1.5"


def test_missing_config_reports_safe_error(tmp_path: Path) -> None:
    config = load_config(str(tmp_path / "missing.yaml"))

    assert config.gitlab.base_url == "https://gitlab.com"
    assert config.gitlab.auth.mode == "anonymous"
    assert config.gitlab.auth.token_env == "GITLAB_TOKEN"
    assert config.repositories.allowlist == []
    assert config.config_path.endswith("missing.yaml")


def test_load_config_without_gitlab_section_uses_gitlab_dot_com(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        """
index:
  semanticSearch: true
""",
        encoding="utf-8",
    )

    config = load_config(str(config_path))

    assert config.gitlab.base_url == "https://gitlab.com"
    assert config.index.semantic_search is True


def test_platform_paths_support_company_kb_env_overrides(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("COMPANY_KB_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("COMPANY_KB_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("COMPANY_KB_LOG_FILE", str(tmp_path / "logs" / "server.log"))

    assert platform_cache_dir() == tmp_path / "cache"
    assert platform_data_dir() == tmp_path / "data"
    assert platform_log_file() == tmp_path / "logs" / "server.log"
