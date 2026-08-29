# Marketplace Publishing

This guide is for internal platform and marketplace engineers publishing Company KB MCP to a company plugin
marketplace. After reading it, the reader should be able to create a marketplace entry that installs the MCP server for
GitHub Copilot and Claude Code without embedding user secrets.

## Publishing Model

Publish Company KB as a local stdio MCP server. The marketplace entry should describe how to start the server, not host
the server itself.

The runtime command is:

```bash
uvx --from company-kb-mcp==0.1.0 company-kb-mcp serve
```

Required client-side dependencies:

- Python 3.11 or newer.
- `uv` with access to the package registry that contains `company-kb-mcp==0.1.0`.
- Git 2.30 or newer.
- Optional `GITLAB_TOKEN` for private GitLab repositories.

The package should be published to the company Python package registry before the marketplace entry is enabled. If the
package registry is private, document the registry bootstrap step in the marketplace install page.

## Canonical Metadata

Use one canonical marketplace record, then render target-specific install instructions from it. The MCP registry
`server.json` shape is a good base because it separates package metadata, transport, runtime, and environment variables.

Example:

```json
{
  "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
  "name": "com.company/company-kb",
  "title": "Company KB",
  "description": "Search and answer questions from company Markdown knowledge stored in GitLab repositories.",
  "version": "0.1.0",
  "packages": [
    {
      "registryType": "pypi",
      "registryBaseUrl": "https://pypi.company.example",
      "identifier": "company-kb-mcp",
      "version": "0.1.0",
      "runtimeHint": "uvx",
      "transport": {
        "type": "stdio"
      },
      "environmentVariables": [
        {
          "name": "GITLAB_TOKEN",
          "description": "Optional GitLab token for private repositories. Requires read_api and read_repository.",
          "isRequired": false,
          "isSecret": true
        },
        {
          "name": "COMPANY_KB_CONFIG",
          "description": "Optional path to a Company KB YAML config file.",
          "isRequired": false
        },
        {
          "name": "COMPANY_KB_CACHE_DIR",
          "description": "Optional override for local repository cache storage.",
          "isRequired": false
        },
        {
          "name": "COMPANY_KB_DATA_DIR",
          "description": "Optional override for local SQLite index storage.",
          "isRequired": false
        },
        {
          "name": "COMPANY_KB_LOG_FILE",
          "description": "Optional path for structured JSONL logs.",
          "isRequired": false
        }
      ]
    }
  ]
}
```

Replace the package registry URL with the actual company package registry. Do not publish real token values in this
metadata.

## GitHub Copilot

For GitHub Copilot IDE manual MCP configuration, render a top-level `servers` object:

```json
{
  "servers": {
    "company-kb": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--from", "company-kb-mcp==0.1.0", "company-kb-mcp", "serve"]
    }
  }
}
```

If the marketplace supports prompting for secrets, map `GITLAB_TOKEN` to a secret input using the marketplace's own
secret-reference syntax. If it does not, instruct users to set `GITLAB_TOKEN` before starting their IDE.

The existing VS Code Agent Plugin bundle uses `mcpServers` at the plugin root. Keep that format for the bundled plugin,
but render `servers` for Copilot IDE `mcp.json` snippets.

## Claude Code

For Claude Code, render a `claude mcp add-json` command:

```bash
claude mcp add-json --scope user company-kb \
  '{"type":"stdio","command":"uvx","args":["--from","company-kb-mcp==0.1.0","company-kb-mcp","serve"],"env":{"GITLAB_TOKEN":"${GITLAB_TOKEN:-}"}}'
```

Use `--scope user` for a personal install that works across projects. Use `--scope project` only when the resulting
`.mcp.json` should be checked into a specific repository for a team.

For a project-scoped Claude Code config, render this shape:

```json
{
  "mcpServers": {
    "company-kb": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--from", "company-kb-mcp==0.1.0", "company-kb-mcp", "serve"],
      "env": {
        "GITLAB_TOKEN": "${GITLAB_TOKEN:-}"
      }
    }
  }
}
```

Claude Code also supports plugin-provided MCP servers. If the company marketplace installs Claude Code plugins directly,
ship the existing plugin bundle and keep the MCP definition in the plugin root.

## Secrets and Auth

Do not store token values in marketplace metadata, checked-in MCP config, plugin manifests, or docs.

Recommended handling:

- Public repositories: no token required.
- Private repositories: read `GITLAB_TOKEN` from the user's environment.
- Enterprise managed desktops: deploy the environment variable or credential helper through device management.
- Future remote HTTP deployment: prefer OAuth or per-user dynamic headers instead of shared static tokens.

The GitLab token needs `read_api` and `read_repository`.

## Validation Checklist

Before publishing the marketplace entry:

- The package version exists in the package registry and resolves through `uvx`.
- `uvx --from company-kb-mcp==0.1.0 company-kb-mcp serve` starts the server over stdio.
- A Copilot install produces a config with top-level `servers`.
- A Claude Code install produces a config with top-level `mcpServers`, or uses `claude mcp add-json`.
- `GITLAB_TOKEN` is documented as a secret input, not stored as a literal value.
- Public repository sync works without a token.
- Private repository sync works when `GITLAB_TOKEN` is present.
- The user can call `company_kb_sync_repository`, then `company_kb_search`, from the target client.

## References

- GitHub Copilot MCP configuration: https://docs.github.com/en/enterprise-cloud@latest/copilot/how-tos/provide-context/use-mcp-in-your-ide/extend-copilot-chat-with-mcp
- Claude Code MCP configuration: https://code.claude.com/docs/en/mcp
- MCP `server.json` format: https://github.com/modelcontextprotocol/registry/blob/main/docs/reference/server-json/generic-server-json.md
