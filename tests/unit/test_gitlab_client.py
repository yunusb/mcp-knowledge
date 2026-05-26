from __future__ import annotations

import io
import json
import urllib.error
from pathlib import Path

import pytest

from company_kb_mcp.adapters.gitlab.client import GitLabClient
from company_kb_mcp.domain.errors import CompanyKbError
from tests.helpers.factories import make_config


class FakeResponse:
    def __init__(self, payload) -> None:
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


def test_gitlab_client_maps_project_and_group(monkeypatch, tmp_path: Path) -> None:
    config = make_config(tmp_path, auth_mode="env")
    monkeypatch.setenv("GITLAB_TOKEN", "glpat-test-token-with-enough-length")

    def fake_urlopen(request, timeout):
        url = request.full_url
        if url.endswith("/api/v4/user"):
            return FakeResponse({"username": "dev"})
        if "/api/v4/projects/" in url:
            return FakeResponse(_project_json())
        if "/api/v4/groups/" in url:
            return FakeResponse([_project_json()])
        raise AssertionError(url)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    client = GitLabClient(config)

    assert client.validate_auth()["authenticated"] is True
    assert client.get_project("engineering/platform/runbooks").path_with_namespace == "engineering/platform/runbooks"
    assert len(client.list_group_projects("engineering/platform", include_subgroups=True)) == 1


def test_gitlab_client_returns_degraded_auth_for_401(monkeypatch, tmp_path: Path) -> None:
    config = make_config(tmp_path, auth_mode="env")
    monkeypatch.setenv("GITLAB_TOKEN", "glpat-test-token-with-enough-length")

    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "nope", hdrs=None, fp=io.BytesIO())

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    assert GitLabClient(config).validate_auth()["authenticated"] is False


def test_gitlab_client_raises_not_found(monkeypatch, tmp_path: Path) -> None:
    config = make_config(tmp_path, auth_mode="env")
    monkeypatch.setenv("GITLAB_TOKEN", "glpat-test-token-with-enough-length")

    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 404, "missing", hdrs=None, fp=io.BytesIO())

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    with pytest.raises(CompanyKbError) as exc:
        GitLabClient(config).get_project("missing/project")

    assert exc.value.safe_error.code == "GITLAB_NOT_FOUND"


def _project_json() -> dict[str, object]:
    return {
        "id": 1,
        "path_with_namespace": "engineering/platform/runbooks",
        "default_branch": "main",
        "http_url_to_repo": "https://gitlab.example.com/engineering/platform/runbooks.git",
        "ssh_url_to_repo": "git@gitlab.example.com:engineering/platform/runbooks.git",
        "web_url": "https://gitlab.example.com/engineering/platform/runbooks",
        "archived": False,
    }
