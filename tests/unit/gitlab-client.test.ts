import { afterEach, describe, expect, it, vi } from 'vitest';
import { GitLabClient } from '../../src/gitlab/client.js';
import { CompanyKbError } from '../../src/utils/errors.js';
import { createTempDir, testConfig } from '../helpers/company-kb-test-utils.js';

describe('GitLabClient', () => {
  const originalFetch = globalThis.fetch;
  const originalToken = process.env.GITLAB_TOKEN;

  afterEach(() => {
    globalThis.fetch = originalFetch;
    if (originalToken === undefined) {
      delete process.env.GITLAB_TOKEN;
    } else {
      process.env.GITLAB_TOKEN = originalToken;
    }
    vi.restoreAllMocks();
  });

  it('validates auth through /user and sends private token header', async () => {
    process.env.GITLAB_TOKEN = 'token-abc';
    const fetchMock = vi.fn(async () => jsonResponse({ id: 1, username: 'yun' }));
    globalThis.fetch = fetchMock as typeof fetch;

    const result = await new GitLabClient(testConfig(createTempDir())).validateAuth();

    expect(result).toEqual({ authenticated: true });
    expect(fetchMock).toHaveBeenCalledWith(
      'https://gitlab.example.com/api/v4/user',
      expect.objectContaining({
        headers: expect.objectContaining({ 'PRIVATE-TOKEN': 'token-abc' })
      })
    );
  });

  it('maps GitLab project responses and defaults missing fields', async () => {
    process.env.GITLAB_TOKEN = 'token-abc';
    globalThis.fetch = vi.fn(async () =>
      jsonResponse({
        id: 42,
        path_with_namespace: 'engineering/platform/runbooks',
        http_url_to_repo: 'https://gitlab.example.com/engineering/platform/runbooks.git',
        web_url: 'https://gitlab.example.com/engineering/platform/runbooks'
      })
    ) as typeof fetch;

    const project = await new GitLabClient(testConfig(createTempDir())).getProject('engineering/platform/runbooks');

    expect(project.defaultBranch).toBe('main');
    expect(project.archived).toBe(false);
    expect(project.pathWithNamespace).toBe('engineering/platform/runbooks');
  });

  it('paginates group projects until the final short page', async () => {
    process.env.GITLAB_TOKEN = 'token-abc';
    const fullPage = Array.from({ length: 100 }, (_, index) => projectResponse(index));
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(fullPage))
      .mockResolvedValueOnce(jsonResponse([projectResponse(101)]));
    globalThis.fetch = fetchMock as typeof fetch;

    const projects = await new GitLabClient(testConfig(createTempDir())).listGroupProjects('engineering/platform', true);

    expect(projects).toHaveLength(101);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(String(fetchMock.mock.calls[0][0])).toContain('include_subgroups=true');
    expect(String(fetchMock.mock.calls[1][0])).toContain('page=2');
  });

  it('throws structured errors for auth, not found, and generic API failures', async () => {
    process.env.GITLAB_TOKEN = 'token-abc';
    const client = new GitLabClient(testConfig(createTempDir()));

    globalThis.fetch = vi.fn(async () => jsonResponse({}, { status: 401, statusText: 'Unauthorized' })) as typeof fetch;
    await expect(client.getProject('engineering/platform/runbooks')).rejects.toMatchObject({ code: 'GITLAB_AUTH_FAILED' });

    globalThis.fetch = vi.fn(async () => jsonResponse({}, { status: 404, statusText: 'Not Found' })) as typeof fetch;
    await expect(client.getProject('engineering/platform/runbooks')).rejects.toMatchObject({ code: 'GITLAB_NOT_FOUND' });

    globalThis.fetch = vi.fn(async () => jsonResponse({}, { status: 500, statusText: 'Server Error' })) as typeof fetch;
    await expect(client.getProject('engineering/platform/runbooks')).rejects.toMatchObject({ code: 'GITLAB_API_FAILED' });
  });

  it('reports missing token as unauthenticated during validation', async () => {
    delete process.env.GITLAB_TOKEN;

    const result = await new GitLabClient(testConfig(createTempDir())).validateAuth();

    expect(result.authenticated).toBe(false);
    expect(result.message).toContain('GITLAB_TOKEN');
  });
});

function jsonResponse(body: unknown, init: { status?: number; statusText?: string } = {}): Response {
  return {
    ok: (init.status ?? 200) >= 200 && (init.status ?? 200) < 300,
    status: init.status ?? 200,
    statusText: init.statusText ?? 'OK',
    json: async () => body
  } as Response;
}

function projectResponse(index: number): Record<string, unknown> {
  return {
    id: index,
    path_with_namespace: `engineering/platform/project-${index}`,
    default_branch: 'main',
    http_url_to_repo: `https://gitlab.example.com/engineering/platform/project-${index}.git`,
    web_url: `https://gitlab.example.com/engineering/platform/project-${index}`,
    archived: false
  };
}
