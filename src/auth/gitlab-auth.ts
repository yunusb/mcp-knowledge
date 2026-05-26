import type { CompanyKbConfig } from '../types.js';
import { CompanyKbError } from '../utils/errors.js';

export type GitLabAuth = {
  mode: CompanyKbConfig['gitlab']['auth']['mode'];
  token?: string;
  tokenEnv?: string;
};

export function resolveGitLabAuth(config: CompanyKbConfig, options: { requireToken?: boolean } = {}): GitLabAuth {
  const mode = config.gitlab.auth.mode;

  if (mode === 'env') {
    const token = process.env[config.gitlab.auth.tokenEnv];
    if (!token && options.requireToken) {
      throw new CompanyKbError('GITLAB_TOKEN_MISSING', `GitLab token environment variable ${config.gitlab.auth.tokenEnv} is not set.`, {
        suggestedAction: `Set ${config.gitlab.auth.tokenEnv} or change gitlab.auth.mode in config.yaml.`
      });
    }
    return { mode, token, tokenEnv: config.gitlab.auth.tokenEnv };
  }

  if (mode === 'ssh-agent') {
    return { mode };
  }

  throw new CompanyKbError('AUTH_MODE_UNSUPPORTED', `Authentication mode ${mode} is not implemented in the MVP.`, {
    suggestedAction: 'Use gitlab.auth.mode: env for MVP, or implement the keychain/OAuth provider interface.'
  });
}

export function gitHttpEnv(config: CompanyKbConfig, auth: GitLabAuth): NodeJS.ProcessEnv {
  if (auth.mode !== 'env' || !auth.token) {
    return { ...process.env };
  }

  const base = new URL(config.gitlab.baseUrl);
  const basic = Buffer.from(`oauth2:${auth.token}`).toString('base64');
  return {
    ...process.env,
    GIT_CONFIG_COUNT: '1',
    GIT_CONFIG_KEY_0: `http.${base.origin}/.extraHeader`,
    GIT_CONFIG_VALUE_0: `Authorization: Basic ${basic}`
  };
}
