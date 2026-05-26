import { describe, expect, it } from 'vitest';
import { redactKnownValues, redactSecrets } from '../../src/utils/redaction.js';

describe('redaction', () => {
  it('redacts GitLab tokens and private keys', () => {
    const input = 'token glpat-abcdefghijklmnopqrstuvwxyz and -----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----';
    const result = redactSecrets(input);
    expect(result.redactionsApplied).toBe(true);
    expect(result.text).not.toContain('glpat-');
    expect(result.text).not.toContain('abc');
  });

  it('redacts explicit known values', () => {
    expect(redactKnownValues('secret=very-sensitive-token', ['very-sensitive-token'])).toContain('REDACTED');
  });
});
