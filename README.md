# Company KB MCP

Local-first MCP server and VS Code Agent Plugin for pulling GitLab Markdown repositories into a local RAG index.

The MVP is read-only:

- pulls public GitLab repositories anonymously;
- uses `GITLAB_TOKEN` automatically when it is present for private repositories;
- remembers synchronized repositories in the local index so they can be refreshed, listed, or removed;
- clones or updates shallow local repository mirrors;
- indexes Markdown and MDX files into SQLite + FTS5;
- persists optional local vectors with `sqlite-vec`;
- exposes Copilot-friendly MCP tools with GitLab citations;
- redacts token/secret-looking values from logs and tool output.

## Requirements

- Python 3.11 or newer
- uv
- Git 2.30 or newer
- optional GitLab token with `read_api` and `read_repository` for private repositories

## Install

```bash
uv sync --dev
uv run company-kb-mcp status
```

Start the MCP server without creating a config file:

```bash
uv run company-kb-mcp serve
```

Then ask the MCP client to call `company_kb_sync_repository` with a GitLab URL. Public repositories use anonymous
auth. For private repositories, set `GITLAB_TOKEN` before starting the server.

For portable no-config deployments, these optional environment variables override the default local paths:
`COMPANY_KB_CACHE_DIR`, `COMPANY_KB_DATA_DIR`, and `COMPANY_KB_LOG_FILE`.

Logs are structured JSON lines. By default the logger streams to stdout when used directly, but CLI commands and the
stdio MCP server route stream logs to stderr so stdout stays valid for JSON output and the MCP protocol. Set
`logging.logFile` or `COMPANY_KB_LOG_FILE` to persist logs to a file instead.

For config-driven local development:

```bash
export GITLAB_TOKEN="..."
cp config.example.yaml ~/.company-kb/config.yaml
uv run company-kb-mcp sync --config ~/.company-kb/config.yaml
uv run company-kb-mcp serve --config ~/.company-kb/config.yaml
```

## CLI

```bash
company-kb-mcp serve --config /path/to/config.yaml
company-kb-mcp sync --config /path/to/config.yaml
company-kb-mcp sync-url --url https://gitlab.com/gitlab-org/cli
company-kb-mcp list
company-kb-mcp remove --url https://gitlab.com/gitlab-org/cli
company-kb-mcp status --config /path/to/config.yaml
```

`COMPANY_KB_CONFIG` can be used instead of `--config`.

## Tests and Coverage

```bash
uv run pytest
uv run pytest tests/unit
uv run pytest tests/integration
uv run pytest tests/e2e
COMPANY_KB_RUN_REAL_E2E=1 uv run pytest tests/e2e -m real_e2e
COMPANY_KB_RUN_REAL_GITLAB_E2E=1 uv run pytest tests/e2e -m real_gitlab
uv run pytest --cov=src/company_kb_mcp --cov-report=term --cov-report=xml
```

The default e2e test starts the real MCP server over stdio, lists tools, calls search, and reads an MCP resource.
The `real_e2e` test is opt-in because it runs the full local pipeline with a GitLab API stub, real git clone,
Markdown indexing, FastEmbed, persisted `sqlite-vec` vectors, and MCP semantic search. First run may download model
weights into the configured index directory.
The `real_gitlab` test is also opt-in and uses `company_kb_sync_repository` against a real GitLab URL. By default it
uses `https://gitlab.com/gitlab-org/cli` with anonymous auth; set `COMPANY_KB_REAL_GITLAB_URL`,
`COMPANY_KB_REAL_GITLAB_AUTH_MODE=env`, and `COMPANY_KB_REAL_GITLAB_TOKEN_ENV=GITLAB_TOKEN` for a private test repo.

Pre-commit replaces Husky:

```bash
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg --hook-type pre-push
```

Configured hooks enforce Conventional Commits, run unit tests before each commit, and run e2e tests before push.

## MCP Tools

- `company_kb_status`: diagnostic state for auth, sync, and index.
- `company_kb_sync`: read-only clone/pull and incremental Markdown indexing.
- `company_kb_sync_repository`: clone and index one GitLab repository by URL. Defaults to `GITLAB_TOKEN` when set,
  otherwise anonymous.
- `company_kb_list_repositories`: list repositories currently present in the local RAG cache.
- `company_kb_remove_repository`: remove one repository from the local RAG cache and vector index.
- `company_kb_search`: hybrid keyword/vector search with project/path filters and citations.
- `company_kb_open_doc`: open a chunk or exact source line range.
- `company_kb_answer`: evidence pack for Copilot synthesis.
- `company_kb_recent_changes`: recently changed indexed docs.

Every result includes source metadata: host, project, path, branch, commit, heading, line range, and canonical GitLab URL.

## VS Code Agent Plugin

The plugin bundle lives in `plugin/`:

```text
plugin/
  plugin.json
  .mcp.json
  agents/company-kb.agent.md
  skills/company-kb/SKILL.md
```

The `.mcp.json` uses a top-level `mcpServers` object for VS Code Agent Plugin compatibility.

## Configuration

Default config paths:

- macOS: `~/Library/Application Support/company-kb/config.yaml`
- Linux: `~/.config/company-kb/config.yaml`
- Windows: `%APPDATA%\company-kb\config.yaml`

See `config.example.yaml` for all options.

Config is optional for ad hoc MCP usage. Call `company_kb_sync_repository` with a URL:

```json
{
  "url": "https://gitlab.com/gitlab-org/cli"
}
```

Use `authMode: "env"` plus `tokenEnv: "GITLAB_TOKEN"` only when you need to override the default. Token values should
stay in the environment, never in MCP tool arguments.

Repositories are added explicitly by MCP or CLI URL sync. Existing synchronized repositories can be refreshed together:

```bash
company-kb-mcp sync
```

Set `sync.autoSyncOnStartup: true` or `COMPANY_KB_AUTO_SYNC_ON_STARTUP=1` to refresh synchronized repositories when the
MCP server starts.

## Current MVP Limitations

- The default vector path uses `sqlite-vec` plus FastEmbed with `BAAI/bge-small-en-v1.5`.
  The `hashing` provider remains available for tests and zero-download development.
  A TurboVec adapter can be added behind the same ports without changing MCP tools.
- Production keychain and OAuth auth modes return clear unsupported-mode errors until implemented.
- Group discovery is still not implemented; ad hoc URL sync is the simple path.
- `company_kb_open_doc` reads the current local cache; historical commit checkout is not implemented.
