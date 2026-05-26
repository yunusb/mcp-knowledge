import { describe, expect, it } from 'vitest';
import { CompanyKbError, toSafeError } from '../../src/utils/errors.js';
import { shortHash } from '../../src/utils/hash.js';
import { jsonResult } from '../../src/utils/json.js';
import { encodeProjectPath, expandHome, isMarkdownPath, normalizePosixPath, slugHost } from '../../src/utils/path.js';

describe('utility helpers', () => {
  it('normalizes paths and identifies markdown files', () => {
    expect(expandHome('~/config.yaml')).toContain('config.yaml');
    expect(slugHost('GitLab.Example.COM:443')).toBe('gitlab-example-com-443');
    expect(encodeProjectPath('engineering/platform/runbooks')).toBe('engineering%2Fplatform%2Frunbooks');
    expect(normalizePosixPath('\\docs\\service.md')).toBe('docs/service.md');
    expect(isMarkdownPath('README')).toBe(true);
    expect(isMarkdownPath('guide.mdx')).toBe(true);
    expect(isMarkdownPath('image.png')).toBe(false);
  });

  it('converts known and unknown errors into safe structured errors', () => {
    const known = toSafeError(
      new CompanyKbError('BAD_THING', 'token glpat-abcdefghijklmnopqrstuvwxyz failed', {
        safeDetails: 'Bearer abcdefghijklmnopqrstuvwxyz',
        suggestedAction: 'Try again.'
      })
    );

    expect(known.code).toBe('BAD_THING');
    expect(known.message).not.toContain('glpat-');
    expect(known.safeDetails).toBe('Bearer [REDACTED_TOKEN]');
    expect(known.suggestedAction).toBe('Try again.');

    expect(toSafeError('plain failure')).toEqual({ code: 'UNKNOWN_ERROR', message: 'plain failure' });
  });

  it('formats JSON MCP-style content and structured content', () => {
    expect(jsonResult({ ok: true }).structuredContent).toEqual({ ok: true });
    expect(jsonResult(['a']).structuredContent).toEqual({ value: ['a'] });
    expect(jsonResult({ ok: true }).content[0].text).toContain('"ok": true');
  });

  it('creates short deterministic hashes', () => {
    expect(shortHash('same input')).toBe(shortHash('same input'));
    expect(shortHash('same input', 8)).toHaveLength(8);
  });
});
