import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { LockManager } from '../../src/sync/lock-manager.js';
import { createTempDir } from '../helpers/company-kb-test-utils.js';

describe('LockManager', () => {
  it('creates and removes lock files around successful work', async () => {
    const tmp = createTempDir();
    const lockDir = path.join(tmp, 'locks');
    const manager = new LockManager();

    const result = await manager.withLock(lockDir, 'repo', async () => {
      expect(fs.existsSync(path.join(lockDir, 'repo.lock'))).toBe(true);
      return 42;
    });

    expect(result).toBe(42);
    expect(fs.existsSync(path.join(lockDir, 'repo.lock'))).toBe(false);
  });

  it('rejects concurrent locks and still cleans up after errors', async () => {
    const tmp = createTempDir();
    const lockDir = path.join(tmp, 'locks');
    const manager = new LockManager();

    await expect(
      manager.withLock(lockDir, 'repo', async () => {
        await expect(manager.withLock(lockDir, 'repo', async () => 'nested')).rejects.toMatchObject({ code: 'SYNC_LOCKED' });
        throw new Error('work failed');
      })
    ).rejects.toThrow('work failed');

    expect(fs.existsSync(path.join(lockDir, 'repo.lock'))).toBe(false);
  });
});
