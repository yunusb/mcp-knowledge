from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from company_kb_mcp.interface.cli.main import main


class FakeSummary:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def to_dict(self) -> dict:
        return self.payload


class FakeSync:
    def __init__(self) -> None:
        self.calls = []

    def sync(self, *, scope: str, project: str | None, force: bool) -> FakeSummary:
        self.calls.append({"scope": scope, "project": project, "force": force})
        return FakeSummary({"status": "ok", "repositoriesChecked": 1})


class FakeContainer:
    def __init__(self) -> None:
        self.sync = FakeSync()
        self.closed = False
        self.config = SimpleNamespace(
            gitlab=SimpleNamespace(
                base_url="https://gitlab.com",
                auth=SimpleNamespace(mode="anonymous"),
            ),
            index=SimpleNamespace(semantic_search=False, keyword_search=True),
        )
        self.gitlab = SimpleNamespace(
            validate_auth=lambda: {"authenticated": False, "message": "anonymous"},
        )
        self.store = SimpleNamespace(
            status_counts=lambda: {
                "repositories": 2,
                "cloned": 2,
                "lastSyncAt": "2026-05-20T10:00:00Z",
                "documents": 3,
                "chunks": 4,
            }
        )
        self.sync_url_calls = []
        self.remove_calls = []

    def sync_repository_url(self, **kwargs) -> dict:
        self.sync_url_calls.append(kwargs)
        return {"repository": {"project": "gitlab-org/cli"}, "sync": {"status": "ok"}}

    def list_synced_repositories(self) -> dict:
        return {"repositories": [{"project": "gitlab-org/cli"}], "count": 1}

    def remove_repository(self, **kwargs) -> dict:
        self.remove_calls.append(kwargs)
        return {"removed": True, "project": kwargs.get("project") or "gitlab-org/cli"}

    def close(self) -> None:
        self.closed = True


def test_cli_status_uses_default_container(monkeypatch, capsys) -> None:
    container = FakeContainer()
    monkeypatch.setattr("company_kb_mcp.interface.cli.main.build_container", lambda *args, **kwargs: container)

    assert main(["status", "--config", "missing.yaml"]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "ok"
    assert payload["repositories"]["synchronized"] == 2
    assert container.closed is True


def test_cli_sync_url_passes_auth_options(monkeypatch, capsys) -> None:
    container = FakeContainer()
    monkeypatch.setattr("company_kb_mcp.interface.cli.main.build_container", lambda *args, **kwargs: container)

    assert (
        main(
            [
                "sync-url",
                "--url",
                "https://gitlab.com/gitlab-org/cli",
                "--auth-mode",
                "anonymous",
                "--force",
            ]
        )
        == 0
    )

    payload = json.loads(capsys.readouterr().out)
    assert payload["sync"]["status"] == "ok"
    assert container.sync_url_calls == [
        {
            "url": "https://gitlab.com/gitlab-org/cli",
            "auth_mode": "anonymous",
            "token_env": None,
            "force": True,
        }
    ]


def test_cli_list_and_remove(monkeypatch, capsys) -> None:
    container = FakeContainer()
    monkeypatch.setattr("company_kb_mcp.interface.cli.main.build_container", lambda *args, **kwargs: container)

    assert main(["list"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed["count"] == 1

    assert main(["remove", "--project", "gitlab-org/cli", "--keep-cache"]) == 0
    removed = json.loads(capsys.readouterr().out)
    assert removed["removed"] is True
    assert container.remove_calls[-1] == {
        "project": "gitlab-org/cli",
        "url": None,
        "delete_cache": False,
    }


def test_cli_sync_url_requires_url(monkeypatch) -> None:
    monkeypatch.setattr("company_kb_mcp.interface.cli.main.build_container", lambda *args, **kwargs: FakeContainer())

    with pytest.raises(SystemExit) as exc:
        main(["sync-url"])

    assert exc.value.code == 2
