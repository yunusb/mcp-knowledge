import type { CompanyKbConfig, GitLabProject } from '../types.js';
import { resolveGitLabAuth } from '../auth/gitlab-auth.js';
import { CompanyKbError } from '../utils/errors.js';
import { projectApiPath } from './url-builder.js';

type GitLabProjectResponse = {
  id: number;
  path_with_namespace: string;
  default_branch?: string;
  http_url_to_repo: string;
  ssh_url_to_repo?: string;
  web_url: string;
  archived?: boolean;
};

type GitLabUserResponse = {
  id: number;
  username: string;
};

export class GitLabClient {
  constructor(private readonly config: CompanyKbConfig) {}

  async validateAuth(): Promise<{ authenticated: boolean; message?: string }> {
    try {
      const auth = resolveGitLabAuth(this.config, { requireToken: this.config.gitlab.auth.mode === 'env' });
      if (auth.mode === 'ssh-agent') {
        return { authenticated: true, message: 'SSH agent mode does not validate GitLab REST auth in MVP.' };
      }
      await this.request<GitLabUserResponse>('/api/v4/user');
      return { authenticated: true };
    } catch (error) {
      if (error instanceof CompanyKbError) {
        return { authenticated: false, message: error.message };
      }
      return { authenticated: false, message: error instanceof Error ? error.message : String(error) };
    }
  }

  async getProject(projectPath: string): Promise<GitLabProject> {
    const response = await this.request<GitLabProjectResponse>(`/api/v4/projects/${projectApiPath(projectPath)}`);
    return this.toProject(response);
  }

  async listGroupProjects(groupPath: string, includeSubgroups: boolean): Promise<GitLabProject[]> {
    const group = projectApiPath(groupPath);
    const projects: GitLabProject[] = [];
    let page = 1;
    for (;;) {
      const params = new URLSearchParams({
        include_subgroups: includeSubgroups ? 'true' : 'false',
        simple: 'true',
        per_page: '100',
        page: String(page)
      });
      const batch = await this.request<GitLabProjectResponse[]>(`/api/v4/groups/${group}/projects?${params.toString()}`);
      projects.push(...batch.map(item => this.toProject(item)));
      if (batch.length < 100) break;
      page += 1;
    }
    return projects;
  }

  private async request<T>(path: string): Promise<T> {
    const auth = resolveGitLabAuth(this.config, { requireToken: this.config.gitlab.auth.mode === 'env' });
    const headers: HeadersInit = {
      Accept: 'application/json'
    };
    if (auth.token) {
      headers['PRIVATE-TOKEN'] = auth.token;
    }

    const response = await fetch(`${this.config.gitlab.baseUrl}${path}`, { headers });
    if (response.status === 401 || response.status === 403) {
      throw new CompanyKbError('GITLAB_AUTH_FAILED', 'GitLab authentication failed.', {
        safeDetails: `${response.status} ${response.statusText}`,
        suggestedAction: 'Configure a valid token with read_api and read_repository scopes.'
      });
    }
    if (response.status === 404) {
      throw new CompanyKbError('GITLAB_NOT_FOUND', 'GitLab project or group was not found or is inaccessible.', {
        safeDetails: `${response.status} ${response.statusText}`
      });
    }
    if (!response.ok) {
      throw new CompanyKbError('GITLAB_API_FAILED', 'GitLab API request failed.', {
        safeDetails: `${response.status} ${response.statusText}`
      });
    }
    return (await response.json()) as T;
  }

  private toProject(item: GitLabProjectResponse): GitLabProject {
    return {
      id: item.id,
      pathWithNamespace: item.path_with_namespace,
      defaultBranch: item.default_branch ?? 'main',
      httpUrlToRepo: item.http_url_to_repo,
      sshUrlToRepo: item.ssh_url_to_repo,
      webUrl: item.web_url,
      archived: item.archived ?? false
    };
  }
}
