# Security

The MVP server is read-only. It does not push commits, update files, create branches, or create merge requests.

The server indexes only configured allowlist projects or projects discovered from configured groups after allowlist/exclude filtering. Cache and index directories are per OS user.

Token and secret handling:

- Tokens are read from the configured auth source at runtime.
- Tokens are not stored in SQLite.
- Tokens are not written into Git remote URLs.
- Logs and tool results are redacted before output.
- Secret-looking snippets are redacted before they are returned to Copilot.
