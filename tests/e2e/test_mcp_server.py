from __future__ import annotations

import json
import os
import sqlite3
import threading
import urllib.parse
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import AnyUrl

from tests.helpers.factories import create_git_repo, make_config, seed_document

PROJECT_PATH = "engineering/platform/runbooks"


def test_mcp_stdio_lists_tools_searches_and_reads_resource(tmp_path: Path) -> None:
    anyio.run(_run_mcp_e2e, tmp_path)


def test_mcp_sync_repository_accepts_url_and_auth_mode(tmp_path: Path) -> None:
    anyio.run(_run_sync_repository_url_e2e, tmp_path)


def test_mcp_sync_repository_works_without_config_file(tmp_path: Path) -> None:
    anyio.run(_run_sync_repository_url_without_config_e2e, tmp_path)


async def _run_mcp_e2e(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    seed_document(config, "# Production rollback\n\nRun helm rollback service-x.", tmp_path=tmp_path)[0].close()
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        f"""
gitlab:
  baseUrl: https://gitlab.example.com
  auth:
    mode: ssh-agent
repositories:
  exclude: []
sync:
  cacheDir: {tmp_path / "repos"}
  sparseCheckout:
    enabled: false
index:
  dataDir: {tmp_path / "index"}
logging:
  level: error
  logFile: {tmp_path / "server.log"}
""",
        encoding="utf-8",
    )

    params = StdioServerParameters(
        command="uv",
        args=["run", "company-kb-mcp", "serve", "--config", str(config_path)],
        cwd=Path.cwd(),
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        assert "company_kb_search" in {tool.name for tool in tools.tools}

        result = await session.call_tool("company_kb_search", {"query": "helm rollback", "limit": 3})
        payload = json.loads(result.content[0].text)
        assert payload["results"]
        assert payload["results"][0]["source"]["project"] == "engineering/platform/runbooks"

        status = await session.read_resource(AnyUrl("company-kb://index/status"))
        status_payload = json.loads(status.contents[0].text)
        assert status_payload["index"]["documents"] == 1


async def _run_sync_repository_url_e2e(tmp_path: Path) -> None:
    origin = tmp_path / "origin"
    create_git_repo(origin, "# Production rollback\n\nRun helm rollback service-x.")
    with _gitlab_stub(origin) as base_url:
        config_path = _write_url_e2e_config(tmp_path)
        params = StdioServerParameters(
            command="uv",
            args=["run", "company-kb-mcp", "serve", "--config", str(config_path)],
            cwd=Path.cwd(),
        )
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            sync = _tool_payload(
                await session.call_tool(
                    "company_kb_sync_repository",
                    {
                        "url": f"{base_url}/{PROJECT_PATH}",
                        "authMode": "anonymous",
                        "force": True,
                    },
                )
            )
            assert sync["repository"]["project"] == PROJECT_PATH
            assert sync["repository"]["authMode"] == "anonymous"
            assert sync["sync"]["status"] == "ok", sync
            assert sync["sync"]["filesIndexed"] == 1

            search = _tool_payload(await session.call_tool("company_kb_search", {"query": "helm rollback", "limit": 3}))
            assert search["results"]
            assert search["results"][0]["source"]["project"] == PROJECT_PATH

            listed = _tool_payload(await session.call_tool("company_kb_list_repositories", {}))
            assert listed["count"] == 1
            assert listed["repositories"][0]["project"] == PROJECT_PATH

            removed = _tool_payload(
                await session.call_tool("company_kb_remove_repository", {"project": PROJECT_PATH, "deleteCache": True})
            )
            assert removed["removed"] is True

            listed_after_remove = _tool_payload(await session.call_tool("company_kb_list_repositories", {}))
            assert listed_after_remove["count"] == 0


async def _run_sync_repository_url_without_config_e2e(tmp_path: Path) -> None:
    origin = tmp_path / "origin"
    create_git_repo(origin, "# Production rollback\n\nRun helm rollback service-x.")
    with _gitlab_stub(origin) as base_url:
        params = StdioServerParameters(
            command="uv",
            args=["run", "company-kb-mcp", "serve", "--config", str(tmp_path / "missing.yaml")],
            cwd=Path.cwd(),
            env={
                **os.environ,
                "COMPANY_KB_CACHE_DIR": str(tmp_path / "repos"),
                "COMPANY_KB_DATA_DIR": str(tmp_path / "index"),
                "COMPANY_KB_LOG_FILE": str(tmp_path / "server.log"),
            },
        )
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            sync = _tool_payload(
                await session.call_tool(
                    "company_kb_sync_repository",
                    {
                        "url": f"{base_url}/{PROJECT_PATH}",
                        "authMode": "anonymous",
                        "force": True,
                    },
                )
            )

            assert sync["sync"]["status"] == "ok", sync
            assert sync["sync"]["filesIndexed"] == 1


@pytest.mark.real_e2e
@pytest.mark.skipif(
    os.environ.get("COMPANY_KB_RUN_REAL_E2E") != "1",
    reason="set COMPANY_KB_RUN_REAL_E2E=1 to run the real FastEmbed MCP e2e test",
)
def test_mcp_sync_and_semantic_search_with_real_fastembed(tmp_path: Path) -> None:
    anyio.run(_run_real_fastembed_mcp_e2e, tmp_path)


@pytest.mark.real_gitlab
@pytest.mark.skipif(
    os.environ.get("COMPANY_KB_RUN_REAL_GITLAB_E2E") != "1",
    reason="set COMPANY_KB_RUN_REAL_GITLAB_E2E=1 to run against a real GitLab repository",
)
def test_mcp_sync_repository_with_real_gitlab_url(tmp_path: Path) -> None:
    anyio.run(_run_real_gitlab_url_e2e, tmp_path)


async def _run_real_fastembed_mcp_e2e(tmp_path: Path) -> None:
    origin = tmp_path / "origin"
    create_git_repo(
        origin,
        "\n".join(
            [
                "# Production rollback",
                "",
                "Service X recovery after a failed release uses Helm rollback to restore the previous stable revision.",
                "Confirm health checks after the rollback completes.",
            ]
        ),
    )
    index_dir = tmp_path / "index"

    with _gitlab_stub(origin) as base_url:
        config_path = _write_real_e2e_config(tmp_path, base_url)
        params = StdioServerParameters(
            command="uv",
            args=["run", "company-kb-mcp", "serve", "--config", str(config_path)],
            cwd=Path.cwd(),
        )
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            await _assert_real_mcp_flow(session, repo_url=f"{base_url}/{PROJECT_PATH}")

    with sqlite3.connect(index_dir / "company-kb.sqlite") as conn:
        assert conn.execute("SELECT COUNT(*) FROM vector_embeddings").fetchone()[0] > 0


async def _run_real_gitlab_url_e2e(tmp_path: Path) -> None:
    url = os.environ.get("COMPANY_KB_REAL_GITLAB_URL", "https://gitlab.com/gitlab-org/cli")
    query = os.environ.get("COMPANY_KB_REAL_GITLAB_QUERY", "gitlab cli")
    auth_mode = os.environ.get("COMPANY_KB_REAL_GITLAB_AUTH_MODE", "anonymous")
    token_env = os.environ.get("COMPANY_KB_REAL_GITLAB_TOKEN_ENV")
    config_path = _write_url_e2e_config(tmp_path)
    params = StdioServerParameters(
        command="uv",
        args=["run", "company-kb-mcp", "serve", "--config", str(config_path)],
        cwd=Path.cwd(),
    )
    tool_args: dict[str, object] = {"url": url, "authMode": auth_mode, "force": True}
    if token_env:
        tool_args["tokenEnv"] = token_env

    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        tool_names = {tool.name for tool in tools.tools}
        assert {
            "company_kb_status",
            "company_kb_sync_repository",
            "company_kb_list_repositories",
            "company_kb_sync",
            "company_kb_search",
            "company_kb_open_doc",
            "company_kb_answer",
            "company_kb_recent_changes",
            "company_kb_remove_repository",
        }.issubset(tool_names)

        initial_status = _tool_payload(await session.call_tool("company_kb_status", {}))
        assert initial_status["status"] == "ok"

        sync = _tool_payload(await session.call_tool("company_kb_sync_repository", tool_args))
        assert sync["sync"]["status"] == "ok", sync
        assert sync["sync"]["repositoriesChecked"] == 1
        assert sync["sync"]["filesIndexed"] > 0
        assert sync["repository"]["project"]

        status = await session.read_resource(AnyUrl("company-kb://index/status"))
        status_payload = json.loads(status.contents[0].text)
        assert status_payload["index"]["documents"] > 0
        assert status_payload["index"]["chunks"] > 0

        listed = _tool_payload(await session.call_tool("company_kb_list_repositories", {}))
        assert listed["count"] == 1
        assert listed["repositories"][0]["project"] == sync["repository"]["project"]
        assert listed["repositories"][0]["documents"] > 0
        assert listed["repositories"][0]["chunks"] > 0

        search = _tool_payload(await session.call_tool("company_kb_search", {"query": query, "limit": 5}))
        assert search["results"]
        assert search["results"][0]["source"]["project"] == sync["repository"]["project"]
        assert search["results"][0]["source"]["path"]
        assert search["results"][0]["source"]["commit"]
        assert search["results"][0]["source"]["lineStart"] >= 1
        assert search["results"][0]["source"]["lineEnd"] >= search["results"][0]["source"]["lineStart"]
        assert search["results"][0]["source"]["url"].startswith("https://gitlab.com/")

        opened = _tool_payload(
            await session.call_tool(
                "company_kb_open_doc",
                {"chunkId": search["results"][0]["id"], "maxChars": 4000},
            )
        )
        assert opened["document"]["content"]
        assert opened["document"]["url"].startswith("https://gitlab.com/")

        answer = _tool_payload(await session.call_tool("company_kb_answer", {"question": query, "limit": 3}))
        assert answer["evidence"]
        assert answer["evidence"][0]["source"]["project"] == sync["repository"]["project"]

        recent = _tool_payload(
            await session.call_tool(
                "company_kb_recent_changes",
                {"days": 3650, "project": sync["repository"]["project"], "limit": 10},
            )
        )
        assert "changes" in recent, recent
        assert recent["changes"]

        refresh = _tool_payload(await session.call_tool("company_kb_sync", {}))
        assert refresh["status"] == "ok", refresh
        assert refresh["repositoriesChecked"] == 1

        removed = _tool_payload(
            await session.call_tool("company_kb_remove_repository", {"project": sync["repository"]["project"]})
        )
        assert removed["removed"] is True

        listed_after_remove = _tool_payload(await session.call_tool("company_kb_list_repositories", {}))
        assert listed_after_remove["count"] == 0

        search_after_remove = _tool_payload(await session.call_tool("company_kb_search", {"query": query, "limit": 5}))
        assert search_after_remove["results"] == []


async def _assert_real_mcp_flow(session: ClientSession, *, repo_url: str) -> None:
    status = _tool_payload(await session.call_tool("company_kb_status", {}))
    assert status["status"] == "ok"
    assert status["gitlab"]["authenticated"] is True

    sync = _tool_payload(
        await session.call_tool(
            "company_kb_sync_repository",
            {"url": repo_url, "authMode": "anonymous", "force": True},
        )
    )
    assert sync["sync"]["status"] == "ok", sync
    assert sync["sync"]["repositoriesChecked"] == 1
    assert sync["sync"]["filesIndexed"] == 1

    search = _tool_payload(
        await session.call_tool(
            "company_kb_search",
            {
                "query": "How do I recover service x after a failed release?",
                "limit": 3,
                "searchMode": "semantic",
            },
        )
    )
    assert search["semanticSearchUsed"] is True
    assert search["results"]
    assert search["results"][0]["source"]["project"] == PROJECT_PATH
    assert search["results"][0]["source"]["path"] == "docs/rollback.md"
    assert search["results"][0]["source"]["commit"]
    assert "#L" in search["results"][0]["source"]["url"]

    opened = _tool_payload(
        await session.call_tool("company_kb_open_doc", {"chunkId": search["results"][0]["id"], "maxChars": 4000})
    )
    assert "Helm rollback" in opened["document"]["content"]


def _tool_payload(result: Any) -> dict[str, Any]:
    return json.loads(result.content[0].text)


def _write_real_e2e_config(tmp_path: Path, base_url: str) -> Path:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        f"""
gitlab:
  baseUrl: {base_url}
  auth:
    mode: ssh-agent
repositories:
  exclude: []
sync:
  cacheDir: {tmp_path / "repos"}
  shallow: true
  depth: 1
  sparseCheckout:
    enabled: false
index:
  dataDir: {tmp_path / "index"}
  keywordSearch: true
  semanticSearch: true
  embedding:
    provider: fastembed
    model: BAAI/bge-small-en-v1.5
    dimension: 384
  vectorStore:
    provider: sqlite-vec
logging:
  level: error
  logFile: {tmp_path / "server.log"}
""",
        encoding="utf-8",
    )
    return config_path


def _write_url_e2e_config(tmp_path: Path) -> Path:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        f"""
gitlab:
  baseUrl: https://gitlab.example.com
  auth:
    mode: anonymous
repositories:
  exclude: []
sync:
  cacheDir: {tmp_path / "repos"}
  sparseCheckout:
    enabled: false
index:
  dataDir: {tmp_path / "index"}
logging:
  level: error
  logFile: {tmp_path / "server.log"}
""",
        encoding="utf-8",
    )
    return config_path


@contextmanager
def _gitlab_stub(origin: Path) -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _GitLabStubHandler)
    server.project_path = PROJECT_PATH
    server.origin = origin
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


class _GitLabStubHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/v4/user":
            self._send_json({"username": "company-kb-e2e"})
            return

        project_prefix = "/api/v4/projects/"
        if parsed.path.startswith(project_prefix):
            requested_project = urllib.parse.unquote(parsed.path[len(project_prefix) :])
            if requested_project == self.server.project_path:
                base_url = f"http://{self.server.server_address[0]}:{self.server.server_address[1]}"
                self._send_json(
                    {
                        "id": 1,
                        "path_with_namespace": self.server.project_path,
                        "default_branch": "main",
                        "http_url_to_repo": str(self.server.origin),
                        "web_url": f"{base_url}/{self.server.project_path}",
                        "archived": False,
                    }
                )
                return

        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        return None

    def _send_json(self, payload: dict[str, object]) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
