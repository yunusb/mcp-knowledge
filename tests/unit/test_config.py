from __future__ import annotations

from pathlib import Path

import pytest

from company_kb_mcp.adapters.config.loader import load_config
from company_kb_mcp.domain.errors import CompanyKbError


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
    assert config.gitlab.auth.token_env == "GITLAB_TOKEN"
    assert config.repositories.allowlist == ["engineering/platform/runbooks"]
    assert config.sync.cache_dir.startswith(str(Path.home()))
    assert config.index.keyword_search is True
    assert config.index.semantic_search is False
    assert config.index.embedding.provider == "fastembed"
    assert config.index.embedding.model == "BAAI/bge-small-en-v1.5"


def test_missing_config_reports_safe_error(tmp_path: Path) -> None:
    with pytest.raises(CompanyKbError) as exc:
        load_config(str(tmp_path / "missing.yaml"))

    assert exc.value.safe_error.code == "CONFIG_NOT_FOUND"
    assert "missing.yaml" in (exc.value.safe_error.safe_details or "")
