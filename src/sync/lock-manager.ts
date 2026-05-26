import fs from 'node:fs';
import path from 'node:path';
import { CompanyKbError } from '../utils/errors.js';

export class LockManager {
  async withLock<T>(lockDir: string, name: string, fn: () => Promise<T>): Promise<T> {
    fs.mkdirSync(lockDir, { recursive: true, mode: 0o700 });
    const lockFile = path.join(lockDir, `${name}.lock`);
    let fd: number | null = null;
    try {
      fd = fs.openSync(lockFile, 'wx', 0o600);
      fs.writeFileSync(fd, JSON.stringify({ pid: process.pid, acquiredAt: new Date().toISOString() }));
    } catch (error) {
      throw new CompanyKbError('SYNC_LOCKED', 'Repository sync is already running.', {
        safeDetails: error instanceof Error ? error.message : String(error)
      });
    }

    try {
      return await fn();
    } finally {
      if (fd !== null) fs.closeSync(fd);
      fs.rmSync(lockFile, { force: true });
    }
  }
}
