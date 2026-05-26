import os from 'node:os';
import path from 'node:path';

export function expandHome(value: string): string {
  if (value === '~') return os.homedir();
  if (value.startsWith('~/') || value.startsWith('~\\')) {
    return path.join(os.homedir(), value.slice(2));
  }
  return value;
}

export function ensureAbsolutePath(value: string): string {
  return path.resolve(expandHome(value));
}

export function slugHost(host: string): string {
  return host.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
}

export function encodeProjectPath(projectPath: string): string {
  return encodeURIComponent(projectPath);
}

export function normalizePosixPath(value: string): string {
  return value.replaceAll('\\', '/').replace(/^\/+/, '');
}

export function isMarkdownPath(value: string): boolean {
  const lower = value.toLowerCase();
  const name = lower.split('/').pop() ?? lower;
  return lower.endsWith('.md') || lower.endsWith('.mdx') || name === 'readme' || name.startsWith('readme.');
}
