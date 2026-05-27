# Configuration

Configuration is optional for ad hoc use. Start the MCP server and add repositories with `company_kb_sync_repository`
or `company-kb-mcp sync-url`.

Default config paths:

- macOS: `~/Library/Application Support/company-kb/config.yaml`
- Linux: `~/.config/company-kb/config.yaml`
- Windows: `%APPDATA%\company-kb\config.yaml`

For private repositories, set a personal GitLab token in the environment before starting the MCP server:

```bash
export GITLAB_TOKEN="..."
```

Required GitLab token scopes:

- `read_api`
- `read_repository`

Do not put token values in `.mcp.json`, `plugin.json`, workspace settings, or checked-in config files.

Optional local path overrides:

- `COMPANY_KB_CACHE_DIR`
- `COMPANY_KB_DATA_DIR`
- `COMPANY_KB_LOG_FILE`
