import { describe, expect, it } from 'vitest';
import { parseMarkdown } from '../../src/indexer/markdown-parser.js';

describe('parseMarkdown', () => {
  it('extracts frontmatter, title, heading path, and line ranges', () => {
    const raw = `---
title: Rollback Guide
tags:
  - runbook
---
# Service X

Intro.

## Production rollback

1. Disable deploys.
2. Roll back Helm.
`;

    const parsed = parseMarkdown(raw, {
      chunkMaxTokens: 700,
      chunkOverlapTokens: 100,
      minChunkTokens: 80
    });

    expect(parsed.title).toBe('Rollback Guide');
    expect(parsed.frontmatter.tags).toEqual(['runbook']);
    expect(parsed.chunks.some(chunk => chunk.headingPath === 'Service X > Production rollback')).toBe(true);
    const rollback = parsed.chunks.find(chunk => chunk.headingPath === 'Service X > Production rollback');
    expect(rollback?.lineStart).toBe(10);
    expect(rollback?.lineEnd).toBe(13);
  });

  it('splits large sections without losing source lines', () => {
    const body = Array.from({ length: 20 }, (_, index) => `Paragraph ${index} words words words.`).join('\n\n');
    const parsed = parseMarkdown(`# Big\n\n${body}`, {
      chunkMaxTokens: 20,
      chunkOverlapTokens: 5,
      minChunkTokens: 1
    });

    expect(parsed.chunks.length).toBeGreaterThan(1);
    expect(parsed.chunks[0].lineStart).toBe(1);
    expect(parsed.chunks.at(-1)?.lineEnd).toBeGreaterThan(parsed.chunks[0].lineEnd);
  });
});
