# Company KB MCP

Local-first MCP server and VS Code Agent Plugin for searching company Markdown knowledge stored in approved GitLab repositories.

The MVP is read-only:

- authenticates to GitLab with `GITLAB_TOKEN`;
- discovers explicit allowlist projects;
- clones or updates shallow local repository mirrors;
- indexes Markdown and MDX files into SQLite + FTS5;
- persists optional local vectors with `sqlite-vec`;
- exposes Copilot-friendly MCP tools with GitLab citations;
- redacts token/secret-looking values from logs and tool output.

## Requirements

- Python 3.11 or newer
- uv
- Git 2.30 or newer
- GitLab token with `read_api` and `read_repository`

## Install

```bash
uv sync --dev
uv run company-kb-mcp status
```

For local development:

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
uv run pytest --cov=src/company_kb_mcp --cov-report=term --cov-report=xml
```

The default e2e test starts the real MCP server over stdio, lists tools, calls search, and reads an MCP resource.
The `real_e2e` test is opt-in because it runs the full local pipeline with a GitLab API stub, real git clone,
Markdown indexing, FastEmbed, persisted `sqlite-vec` vectors, and MCP semantic search. First run may download model
weights into the configured index directory.

Pre-commit replaces Husky:

```bash
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg --hook-type pre-push
```

Configured hooks enforce Conventional Commits, run unit tests before each commit, and run e2e tests before push.

## MCP Tools

- `company_kb_status`: diagnostic state for auth, sync, and index.
- `company_kb_sync`: read-only clone/pull and incremental Markdown indexing.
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

## Current MVP Limitations

- The default vector path uses `sqlite-vec` plus FastEmbed with `BAAI/bge-small-en-v1.5`.
  The `hashing` provider remains available for tests and zero-download development.
  A TurboVec adapter can be added behind the same ports without changing MCP tools.
- Production keychain and OAuth auth modes return clear unsupported-mode errors until implemented.
- The first implementation uses explicit allowlists as the safest discovery mode.
- `company_kb_open_doc` reads the current local cache; historical commit checkout is not implemented.
