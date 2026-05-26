# Configuration

Copy `config.example.yaml` to the platform-specific config path, then edit the GitLab base URL and allowlist.

Default config paths:

- macOS: `~/Library/Application Support/company-kb/config.yaml`
- Linux: `~/.config/company-kb/config.yaml`
- Windows: `%APPDATA%\company-kb\config.yaml`

For MVP development, set a personal GitLab token in the environment:

```bash
export GITLAB_TOKEN="..."
```

Required GitLab token scopes:

- `read_api`
- `read_repository`

Do not put token values in `.mcp.json`, `plugin.json`, workspace settings, or checked-in config files.
