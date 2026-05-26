from __future__ import annotations

import json
from pathlib import Path

import anyio
from mcp.client.stdio import stdio_client
from pydantic import AnyUrl

from mcp import ClientSession, StdioServerParameters
from tests.helpers.factories import make_config, seed_document


def test_mcp_stdio_lists_tools_searches_and_reads_resource(tmp_path: Path) -> None:
    anyio.run(_run_mcp_e2e, tmp_path)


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
  allowlist:
    - engineering/platform/runbooks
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
