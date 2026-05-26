import { describe, expect, it } from 'vitest';
import { canonicalGitLabBlobUrl } from '../../src/gitlab/url-builder.js';
import type { RepositoryRecord } from '../../src/types.js';

describe('canonicalGitLabBlobUrl', () => {
  it('builds commit-stable GitLab URLs with line ranges', () => {
    const repo: RepositoryRecord = {
      id: 'r1',
      host: 'gitlab.example.com',
      projectId: 1,
      projectPath: 'engineering/platform/runbooks',
      defaultBranch: 'main',
      cloneUrl: 'https://gitlab.example.com/engineering/platform/runbooks.git',
      webUrl: 'https://gitlab.example.com/engineering/platform/runbooks',
      localPath: '/tmp/repo',
      headSha: 'abc',
      lastSyncAt: null,
      accessible: true
    };

    expect(canonicalGitLabBlobUrl(repo, 'docs/service x/rollback.md', '9f31a2c', 12, 48)).toBe(
      'https://gitlab.example.com/engineering/platform/runbooks/-/blob/9f31a2c/docs/service%20x/rollback.md#L12-48'
    );
  });
});
