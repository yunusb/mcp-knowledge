import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { loadConfig, resolveConfigPath } from '../../src/config/load-config.js';
import { CompanyKbError } from '../../src/utils/errors.js';
import { createTempDir } from '../helpers/company-kb-test-utils.js';

describe('loadConfig', () => {
  it('loads yaml, applies defaults, normalizes paths, and derives allowed hosts', () => {
    const tmp = createTempDir();
    const configPath = path.join(tmp, 'config.yaml');
    fs.writeFileSync(
      configPath,
      [
        'gitlab:',
        '  baseUrl: "https://gitlab.example.com/"',
        'repositories:',
        '  allowlist:',
        '    - "engineering/platform/runbooks"',
        'index:',
        '  dataDir: "./relative-index"',
        'sync:',
        '  cacheDir: "./relative-cache"'
      ].join('\n')
    );

    const config = loadConfig(configPath);

    expect(config.gitlab.baseUrl).toBe('https://gitlab.example.com');
    expect(config.gitlab.auth.tokenEnv).toBe('GITLAB_TOKEN');
    expect(config.repositories.discovery.mode).toBe('explicit');
    expect(config.security.allowedUrlHosts).toEqual(['gitlab.example.com']);
    expect(path.isAbsolute(config.index.dataDir)).toBe(true);
    expect(path.isAbsolute(config.sync.cacheDir)).toBe(true);
  });

  it('throws a structured error for missing config files', () => {
    const missing = path.join(createTempDir(), 'missing.yaml');

    expect(() => loadConfig(missing)).toThrow(CompanyKbError);
    expect(resolveConfigPath(missing)).toBe(missing);
  });
});
