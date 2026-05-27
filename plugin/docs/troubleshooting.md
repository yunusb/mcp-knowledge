# Troubleshooting

Run:

```bash
company-kb-mcp status --config /path/to/config.yaml
```

Common issues:

- `GITLAB_TOKEN` is missing or expired.
- `git` is not installed or not on `PATH`.
- The repository URL points to a project the user cannot access.
- Sparse checkout is unsupported by the installed Git version; the server falls back to shallow clone.
- The configured cache or index directory is not writable.
