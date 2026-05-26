import type { RepositoryRecord } from '../types.js';
import { encodeProjectPath, normalizePosixPath } from '../utils/path.js';

export function projectApiPath(projectPath: string): string {
  return encodeProjectPath(projectPath);
}

export function canonicalGitLabBlobUrl(repo: RepositoryRecord, filePath: string, commitSha: string, lineStart?: number, lineEnd?: number): string {
  const normalizedPath = normalizePosixPath(filePath)
    .split('/')
    .map(part => encodeURIComponent(part))
    .join('/');
  const base = `${repo.webUrl.replace(/\/+$/, '')}/-/blob/${encodeURIComponent(commitSha)}/${normalizedPath}`;
  if (lineStart && lineEnd) return `${base}#L${lineStart}-${lineEnd}`;
  if (lineStart) return `${base}#L${lineStart}`;
  return base;
}
