import { z } from 'zod';
import { defaultCacheDir, defaultDataDir, defaultLogFile } from './default-paths.js';

export const ConfigSchema = z.object({
  gitlab: z.object({
    baseUrl: z.string().url(),
    auth: z
      .object({
        mode: z.enum(['env', 'token-from-keychain', 'oauth', 'ssh-agent']).default('env'),
        tokenEnv: z.string().default('GITLAB_TOKEN')
      })
      .default({ mode: 'env', tokenEnv: 'GITLAB_TOKEN' })
  }),
  repositories: z
    .object({
      discovery: z
        .object({
          mode: z.enum(['explicit', 'groups']).default('explicit'),
          groups: z.array(z.string()).default([]),
          includeSubgroups: z.boolean().default(true),
          includeArchived: z.boolean().default(false)
        })
        .default({ mode: 'explicit', groups: [], includeSubgroups: true, includeArchived: false }),
      allowlist: z.array(z.string()).default([]),
      exclude: z.array(z.string()).default([])
    })
    .default({
      discovery: { mode: 'explicit', groups: [], includeSubgroups: true, includeArchived: false },
      allowlist: [],
      exclude: []
    }),
  sync: z
    .object({
      cacheDir: z.string().default(defaultCacheDir()),
      defaultBranchOnly: z.boolean().default(true),
      shallow: z.boolean().default(true),
      depth: z.number().int().positive().default(1),
      intervalMinutes: z.number().int().positive().default(60),
      sparseCheckout: z
        .object({
          enabled: z.boolean().default(true),
          patterns: z
            .array(z.string())
            .default(['README*', '**/*.md', '**/*.mdx', 'docs/**', 'adr/**', 'runbooks/**', 'playbooks/**'])
        })
        .default({ enabled: true, patterns: ['README*', '**/*.md', '**/*.mdx', 'docs/**', 'adr/**', 'runbooks/**', 'playbooks/**'] })
    })
    .default({
      cacheDir: defaultCacheDir(),
      defaultBranchOnly: true,
      shallow: true,
      depth: 1,
      intervalMinutes: 60,
      sparseCheckout: {
        enabled: true,
        patterns: ['README*', '**/*.md', '**/*.mdx', 'docs/**', 'adr/**', 'runbooks/**', 'playbooks/**']
      }
    }),
  index: z
    .object({
      dataDir: z.string().default(defaultDataDir()),
      chunkMaxTokens: z.number().int().positive().default(700),
      chunkOverlapTokens: z.number().int().nonnegative().default(100),
      minChunkTokens: z.number().int().nonnegative().default(80),
      keywordSearch: z.boolean().default(true),
      semanticSearch: z.boolean().default(false),
      embedding: z
        .object({
          provider: z.enum(['local', 'openai', 'azure-openai', 'disabled']).default('disabled'),
          model: z.string().default('all-MiniLM-L6-v2')
        })
        .default({ provider: 'disabled', model: 'all-MiniLM-L6-v2' }),
      rerank: z
        .object({
          enabled: z.boolean().default(false)
        })
        .default({ enabled: false })
    })
    .default({
      dataDir: defaultDataDir(),
      chunkMaxTokens: 700,
      chunkOverlapTokens: 100,
      minChunkTokens: 80,
      keywordSearch: true,
      semanticSearch: false,
      embedding: { provider: 'disabled', model: 'all-MiniLM-L6-v2' },
      rerank: { enabled: false }
    }),
  security: z
    .object({
      readOnly: z.boolean().default(true),
      redactSecrets: z.boolean().default(true),
      maxReturnedChars: z.number().int().positive().default(12000),
      allowedUrlHosts: z.array(z.string()).default([])
    })
    .default({ readOnly: true, redactSecrets: true, maxReturnedChars: 12000, allowedUrlHosts: [] }),
  logging: z
    .object({
      level: z.enum(['debug', 'info', 'warn', 'error']).default('info'),
      logFile: z.string().default(defaultLogFile())
    })
    .default({ level: 'info', logFile: defaultLogFile() })
});

export type ParsedConfig = z.infer<typeof ConfigSchema>;
