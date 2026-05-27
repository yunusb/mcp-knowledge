from __future__ import annotations

import argparse
import json
from typing import Any

from company_kb_mcp.application.container import build_container
from company_kb_mcp.interface.mcp.server import serve_stdio


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="company-kb-mcp")
    parser.add_argument("command", choices=["serve", "sync", "sync-url", "list", "remove", "status"])
    parser.add_argument("--config", dest="config_path")
    parser.add_argument("--project")
    parser.add_argument("--url")
    parser.add_argument("--auth-mode")
    parser.add_argument("--token-env")
    parser.add_argument("--keep-cache", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "serve":
        serve_stdio(args.config_path, allow_missing_config=True)
        return 0

    container = build_container(args.config_path, allow_missing_config=True, log_stream="stderr")
    try:
        if args.command == "sync":
            result: dict[str, Any] = container.sync.sync(
                scope="project" if args.project else "changed",
                project=args.project,
                force=args.force,
            ).to_dict()
        elif args.command == "sync-url":
            if not args.url:
                parser.error("sync-url requires --url")
            result = container.sync_repository_url(
                url=args.url,
                auth_mode=args.auth_mode,
                token_env=args.token_env,
                force=args.force,
            )
        elif args.command == "list":
            result = container.list_synced_repositories()
        elif args.command == "remove":
            result = container.remove_repository(
                project=args.project,
                url=args.url,
                delete_cache=not args.keep_cache,
            )
        else:
            auth = container.gitlab.validate_auth()
            counts = container.store.status_counts()
            status_ok = auth.get("authenticated") or container.config.gitlab.auth.mode == "anonymous"
            result = {
                "status": "ok" if status_ok else "degraded",
                "gitlab": {
                    "baseUrl": container.config.gitlab.base_url,
                    "authenticated": auth.get("authenticated"),
                    "authMode": container.config.gitlab.auth.mode,
                    "message": auth.get("message"),
                },
                "repositories": {
                    "configured": 0,
                    "synchronized": counts["repositories"],
                    "cloned": counts["cloned"],
                    "lastSyncAt": counts["lastSyncAt"],
                },
                "index": {
                    "documents": counts["documents"],
                    "chunks": counts["chunks"],
                    "semanticSearch": container.config.index.semantic_search,
                    "keywordSearch": container.config.index.keyword_search,
                },
            }
        print(json.dumps(result, indent=2))
        return 0
    finally:
        container.close()


if __name__ == "__main__":
    raise SystemExit(main())
