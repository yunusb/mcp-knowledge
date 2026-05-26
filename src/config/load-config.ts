import fs from 'node:fs';
import path from 'node:path';
import YAML from 'yaml';
import type { CompanyKbConfig } from '../types.js';
import { CompanyKbError } from '../utils/errors.js';
import { ensureAbsolutePath } from '../utils/path.js';
import { defaultConfigPath } from './default-paths.js';
import { ConfigSchema } from './schema.js';

export function resolveConfigPath(explicitPath?: string): string {
  return ensureAbsolutePath(explicitPath ?? process.env.COMPANY_KB_CONFIG ?? defaultConfigPath());
}

export function loadConfig(explicitPath?: string): CompanyKbConfig {
  const configPath = resolveConfigPath(explicitPath);
  if (!fs.existsSync(configPath)) {
    throw new CompanyKbError('CONFIG_NOT_FOUND', `Config file not found: ${configPath}`, {
      suggestedAction: 'Create config.yaml or set COMPANY_KB_CONFIG to an existing file.'
    });
  }

  const raw = fs.readFileSync(configPath, 'utf8');
  const parsedYaml = YAML.parse(raw) ?? {};
  const parsed = ConfigSchema.safeParse(parsedYaml);
  if (!parsed.success) {
    throw new CompanyKbError('CONFIG_INVALID', 'Configuration did not match the expected schema.', {
      safeDetails: parsed.error.issues.map(issue => `${issue.path.join('.')}: ${issue.message}`).join('; ')
    });
  }

  const cfg = parsed.data;
  const baseUrl = normalizeBaseUrl(cfg.gitlab.baseUrl);
  const allowedUrlHosts =
    cfg.security.allowedUrlHosts.length > 0 ? cfg.security.allowedUrlHosts : [new URL(baseUrl).host];

  return {
    configPath,
    gitlab: {
      baseUrl,
      auth: cfg.gitlab.auth
    },
    repositories: cfg.repositories,
    sync: {
      ...cfg.sync,
      cacheDir: ensureAbsolutePath(cfg.sync.cacheDir)
    },
    index: {
      ...cfg.index,
      dataDir: ensureAbsolutePath(cfg.index.dataDir)
    },
    security: {
      ...cfg.security,
      allowedUrlHosts
    },
    logging: {
      ...cfg.logging,
      logFile: ensureAbsolutePath(cfg.logging.logFile)
    }
  };
}

export function loadConfigOrDefaultForStatus(explicitPath?: string): CompanyKbConfig {
  try {
    return loadConfig(explicitPath);
  } catch (error) {
    if (!(error instanceof CompanyKbError) || error.code !== 'CONFIG_NOT_FOUND') throw error;
    const configPath = resolveConfigPath(explicitPath);
    const baseUrl = 'https://gitlab.example.com';
    return {
      configPath,
      gitlab: {
        baseUrl,
        auth: { mode: 'env', tokenEnv: 'GITLAB_TOKEN' }
      },
      repositories: {
        discovery: { mode: 'explicit', groups: [], includeSubgroups: true, includeArchived: false },
        allowlist: [],
        exclude: []
      },
      sync: {
        cacheDir: ensureAbsolutePath(path.join(path.dirname(configPath), 'repos')),
        defaultBranchOnly: true,
        shallow: true,
        depth: 1,
        intervalMinutes: 60,
        sparseCheckout: { enabled: true, patterns: ['README*', '**/*.md', '**/*.mdx', 'docs/**', 'adr/**', 'runbooks/**', 'playbooks/**'] }
      },
      index: {
        dataDir: ensureAbsolutePath(path.join(path.dirname(configPath), 'index')),
        chunkMaxTokens: 700,
        chunkOverlapTokens: 100,
        minChunkTokens: 80,
        keywordSearch: true,
        semanticSearch: false,
        embedding: { provider: 'disabled', model: 'all-MiniLM-L6-v2' },
        rerank: { enabled: false }
      },
      security: {
        readOnly: true,
        redactSecrets: true,
        maxReturnedChars: 12000,
        allowedUrlHosts: [new URL(baseUrl).host]
      },
      logging: {
        level: 'info',
        logFile: ensureAbsolutePath(path.join(path.dirname(configPath), 'company-kb-mcp.log'))
      }
    };
  }
}

function normalizeBaseUrl(value: string): string {
  return value.replace(/\/+$/, '');
}
