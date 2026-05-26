# Company KB MCP

Local-first MCP server and VS Code Agent Plugin for searching company Markdown knowledge stored in approved GitLab repositories.

The MVP is read-only:

- authenticates to GitLab with `GITLAB_TOKEN`;
- discovers explicit allowlist projects;
- clones or updates shallow local repository mirrors;
- indexes Markdown and MDX files into SQLite + FTS5;
- exposes Copilot-friendly MCP tools with GitLab citations;
- redacts token/secret-looking values from logs and tool output.

## Requirements

- Node.js 24 or newer
- Git 2.30 or newer
- GitLab token with `read_api` and `read_repository`

Node 24 is required because the MVP uses the built-in `node:sqlite` module to avoid shipping native SQLite bindings.

## Install

```bash
npm install
npm run build
```

For local development:

```bash
export GITLAB_TOKEN="..."
cp config.example.yaml ~/.company-kb/config.yaml
npm run sync -- --config ~/.company-kb/config.yaml
npm run dev -- --config ~/.company-kb/config.yaml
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
npm test
npm run test:unit
npm run test:integration
npm run test:e2e
npm run test:coverage
```

The e2e test starts the built MCP server over stdio, lists tools, calls status/search/open-doc, and reads an MCP resource. Coverage reports are written to `coverage/` with text, JSON summary, and lcov output.

## MCP Tools

- `company_kb_status`: diagnostic state for auth, sync, and index.
- `company_kb_sync`: read-only clone/pull and incremental Markdown indexing.
- `company_kb_search`: keyword-first search with project/path filters and citations.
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

- Semantic vector search is represented by a clean `VectorStore` interface but disabled by default.
- Production keychain and OAuth auth modes return clear unsupported-mode errors until implemented.
- The first implementation uses explicit allowlists as the safest discovery mode.
- `company_kb_open_doc` reads the current local cache; historical commit checkout is not implemented.
