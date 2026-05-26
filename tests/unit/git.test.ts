import { describe, expect, it } from 'vitest';
import { gitAvailable, runGit } from '../../src/sync/git.js';

describe('git command wrapper', () => {
  it('runs git commands and reports availability', async () => {
    await expect(gitAvailable()).resolves.toBe(true);

    const version = await runGit(['--version']);

    expect(version).toContain('git version');
  });

  it('returns structured errors for failing git commands', async () => {
    await expect(runGit(['not-a-real-git-command'], { timeoutMs: 10000 })).rejects.toMatchObject({
      code: 'GIT_COMMAND_FAILED'
    });
  });
});
