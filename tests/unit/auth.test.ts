import { afterEach, describe, expect, it } from 'vitest';
import { gitHttpEnv, resolveGitLabAuth } from '../../src/auth/gitlab-auth.js';
import { CompanyKbError } from '../../src/utils/errors.js';
import { createTempDir, testConfig } from '../helpers/company-kb-test-utils.js';

describe('GitLab auth helpers', () => {
  const originalToken = process.env.GITLAB_TOKEN;

  afterEach(() => {
    if (originalToken === undefined) {
      delete process.env.GITLAB_TOKEN;
    } else {
      process.env.GITLAB_TOKEN = originalToken;
    }
  });

  it('resolves env token auth and builds a safe git extraHeader environment', () => {
    process.env.GITLAB_TOKEN = 'token-123';
    const config = testConfig(createTempDir());

    const auth = resolveGitLabAuth(config, { requireToken: true });
    const env = gitHttpEnv(config, auth);

    expect(auth).toEqual({ mode: 'env', token: 'token-123', tokenEnv: 'GITLAB_TOKEN' });
    expect(env.GIT_CONFIG_COUNT).toBe('1');
    expect(env.GIT_CONFIG_KEY_0).toBe('http.https://gitlab.example.com/.extraHeader');
    expect(env.GIT_CONFIG_VALUE_0).toBe(`Authorization: Basic ${Buffer.from('oauth2:token-123').toString('base64')}`);
  });

  it('throws a structured error when a required env token is missing', () => {
    delete process.env.GITLAB_TOKEN;
    const config = testConfig(createTempDir());

    expect(() => resolveGitLabAuth(config, { requireToken: true })).toThrow(CompanyKbError);
  });

  it('accepts ssh-agent mode and rejects unsupported production modes in the MVP', () => {
    const tmp = createTempDir();
    expect(
      resolveGitLabAuth(
        testConfig(tmp, {
          gitlab: { baseUrl: 'https://gitlab.example.com', auth: { mode: 'ssh-agent', tokenEnv: 'GITLAB_TOKEN' } }
        })
      )
    ).toEqual({ mode: 'ssh-agent' });

    expect(() =>
      resolveGitLabAuth(
        testConfig(tmp, {
          gitlab: { baseUrl: 'https://gitlab.example.com', auth: { mode: 'oauth', tokenEnv: 'GITLAB_TOKEN' } }
        })
      )
    ).toThrow(CompanyKbError);
  });
});
