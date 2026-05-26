#!/usr/bin/env node
import { loadConfig, loadConfigOrDefaultForStatus } from './config/load-config.js';
import { GitLabClient } from './gitlab/client.js';
import { createRuntime, serve } from './mcp/server.js';
import { toSafeError } from './utils/errors.js';

type CliArgs = {
  command: 'serve' | 'sync' | 'status' | 'help';
  config?: string;
  project?: string;
  force: boolean;
};

async function main(): Promise<void> {
  const args = parseArgs(process.argv.slice(2));
  if (args.command === 'help') {
    printHelp();
    return;
  }

  if (args.command === 'status') {
    const config = loadConfigOrDefaultForStatus(args.config);
    const runtime = createRuntime(config);
    try {
      const auth = await new GitLabClient(config).validateAuth();
      const counts = runtime.db.statusCounts();
      console.log(
        JSON.stringify(
          {
            status: auth.authenticated ? 'ok' : 'degraded',
            gitlab: {
              baseUrl: config.gitlab.baseUrl,
              authenticated: auth.authenticated,
              authMode: config.gitlab.auth.mode,
              message: auth.message
            },
            repositories: {
              configured: config.repositories.allowlist.length,
              cloned: counts.cloned,
              lastSyncAt: counts.lastSyncAt
            },
            index: {
              documents: counts.documents,
              chunks: counts.chunks,
              semanticSearch: config.index.semanticSearch,
              keywordSearch: config.index.keywordSearch
            }
          },
          null,
          2
        )
      );
    } finally {
      runtime.db.close();
    }
    return;
  }

  const config = loadConfig(args.config);
  if (args.command === 'serve') {
    await serve(config);
    return;
  }

  if (args.command === 'sync') {
    const runtime = createRuntime(config);
    try {
      const result = await runtime.syncManager.sync({
        scope: args.project ? 'project' : 'changed',
        project: args.project,
        force: args.force
      });
      console.log(JSON.stringify(result, null, 2));
    } finally {
      runtime.db.close();
    }
  }
}

function parseArgs(argv: string[]): CliArgs {
  const command = (argv[0] ?? 'serve') as CliArgs['command'];
  const args: CliArgs = ['serve', 'sync', 'status'].includes(command) ? { command, force: false } : { command: 'help', force: false };
  for (let index = 1; index < argv.length; index += 1) {
    const arg = argv[index];
    if (arg === '--config') {
      args.config = argv[index + 1];
      index += 1;
    } else if (arg === '--project') {
      args.project = argv[index + 1];
      index += 1;
    } else if (arg === '--force') {
      args.force = true;
    } else if (arg === '-h' || arg === '--help') {
      args.command = 'help';
    }
  }
  return args;
}

function printHelp(): void {
  console.log(`company-kb-mcp

Usage:
  company-kb-mcp serve --config /path/to/config.yaml
  company-kb-mcp sync --config /path/to/config.yaml [--project group/project] [--force]
  company-kb-mcp status --config /path/to/config.yaml

Environment:
  COMPANY_KB_CONFIG   Optional default config path.
  GITLAB_TOKEN        MVP GitLab token when gitlab.auth.mode is env.
`);
}

main().catch(error => {
  console.error(JSON.stringify({ error: toSafeError(error) }, null, 2));
  process.exit(1);
});
