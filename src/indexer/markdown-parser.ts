import matter from 'gray-matter';
import { toString } from 'mdast-util-to-string';
import remarkFrontmatter from 'remark-frontmatter';
import remarkParse from 'remark-parse';
import { unified } from 'unified';
import type { ChunkRecord, RepositoryRecord } from '../types.js';
import { canonicalGitLabBlobUrl } from '../gitlab/url-builder.js';
import { chunkId, documentId } from '../storage/sqlite.js';
import { sha256 } from '../utils/hash.js';
import { normalizePosixPath } from '../utils/path.js';

type MdNode = {
  type: string;
  depth?: number;
  children?: MdNode[];
  position?: {
    start: { line: number; column: number; offset?: number };
    end: { line: number; column: number; offset?: number };
  };
  value?: string;
};

export type ParsedMarkdown = {
  title: string | null;
  frontmatter: Record<string, unknown>;
  lineCount: number;
  chunks: Array<{
    headingPath: string | null;
    lineStart: number;
    lineEnd: number;
    body: string;
    tokenCount: number;
  }>;
};

export type MarkdownChunkingOptions = {
  chunkMaxTokens: number;
  chunkOverlapTokens: number;
  minChunkTokens: number;
};

export function parseMarkdown(raw: string, options: MarkdownChunkingOptions): ParsedMarkdown {
  const front = matter(raw);
  const tree = unified().use(remarkParse).use(remarkFrontmatter, ['yaml', 'toml']).parse(raw) as MdNode;
  const lines = raw.split(/\r?\n/);
  const children = tree.children ?? [];
  const headingStack: Array<{ depth: number; text: string }> = [];
  const sections: Array<{ headingPath: string | null; lineStart: number; lineEnd: number }> = [];
  let title: string | null = typeof front.data.title === 'string' ? front.data.title : null;
  let current: { headingPath: string | null; lineStart: number; lineEnd: number } | null = null;

  for (const child of children) {
    if (!child.position || child.type === 'yaml' || child.type === 'toml') continue;

    if (child.type === 'heading') {
      if (current) {
        current.lineEnd = Math.max(current.lineStart, child.position.start.line - 1);
        sections.push(current);
      }

      const text = toString(child as never).trim();
      if (!title && text) title = text;
      const depth = child.depth ?? 1;
      while (headingStack.length && headingStack[headingStack.length - 1].depth >= depth) {
        headingStack.pop();
      }
      if (text) headingStack.push({ depth, text });
      current = {
        headingPath: headingStack.map(item => item.text).join(' > ') || null,
        lineStart: child.position.start.line,
        lineEnd: child.position.end.line
      };
      continue;
    }

    if (!current) {
      current = {
        headingPath: title,
        lineStart: child.position.start.line,
        lineEnd: child.position.end.line
      };
    } else {
      current.lineEnd = child.position.end.line;
    }
  }

  if (current) sections.push(current);

  if (sections.length === 0 && raw.trim()) {
    sections.push({ headingPath: title, lineStart: 1, lineEnd: lines.length });
  }

  const chunks = sections.flatMap(section => splitSection(lines, section, options));

  return {
    title,
    frontmatter: front.data,
    lineCount: lines.length,
    chunks
  };
}

export function materializeChunkRecords(params: {
  repo: RepositoryRecord;
  filePath: string;
  commitSha: string;
  parsed: ParsedMarkdown;
}): ChunkRecord[] {
  const normalizedPath = normalizePosixPath(params.filePath);
  const docId = documentId(params.repo.id, normalizedPath, params.commitSha);
  return params.parsed.chunks.map(chunk => {
    const retrievalContent = [
      `Project: ${params.repo.projectPath}`,
      `Path: ${normalizedPath}`,
      chunk.headingPath ? `Headings: ${chunk.headingPath}` : undefined,
      '',
      chunk.body
    ]
      .filter(Boolean)
      .join('\n');
    return {
      id: chunkId(params.repo.id, normalizedPath, params.commitSha, chunk.lineStart, chunk.lineEnd, retrievalContent),
      documentId: docId,
      repositoryId: params.repo.id,
      path: normalizedPath,
      commitSha: params.commitSha,
      headingPath: chunk.headingPath,
      lineStart: chunk.lineStart,
      lineEnd: chunk.lineEnd,
      content: retrievalContent,
      contentHash: sha256(retrievalContent),
      tokenCount: approximateTokenCount(retrievalContent),
      metadataJson: JSON.stringify({
        canonicalUrl: canonicalGitLabBlobUrl(params.repo, normalizedPath, params.commitSha, chunk.lineStart, chunk.lineEnd)
      }),
      embeddingId: null
    };
  });
}

export function approximateTokenCount(text: string): number {
  const tokens = text.match(/\S+/g);
  return tokens?.length ?? 0;
}

function splitSection(
  lines: string[],
  section: { headingPath: string | null; lineStart: number; lineEnd: number },
  options: MarkdownChunkingOptions
): ParsedMarkdown['chunks'] {
  const body = sliceLines(lines, section.lineStart, section.lineEnd);
  if (approximateTokenCount(body) <= options.chunkMaxTokens) {
    return [
      {
        headingPath: section.headingPath,
        lineStart: section.lineStart,
        lineEnd: section.lineEnd,
        body,
        tokenCount: approximateTokenCount(body)
      }
    ];
  }

  const blocks = paragraphBlocks(lines, section.lineStart, section.lineEnd);
  const chunks: ParsedMarkdown['chunks'] = [];
  let pending: typeof blocks = [];
  let pendingTokens = 0;

  for (const block of blocks) {
    const nextTokens = pendingTokens + block.tokenCount;
    if (pending.length > 0 && nextTokens > options.chunkMaxTokens) {
      chunks.push(toChunk(section.headingPath, pending));
      pending = carryOverlap(pending, options.chunkOverlapTokens);
      pendingTokens = pending.reduce((sum, item) => sum + item.tokenCount, 0);
    }
    pending.push(block);
    pendingTokens += block.tokenCount;
  }

  if (pending.length > 0) {
    chunks.push(toChunk(section.headingPath, pending));
  }

  return chunks;
}

function paragraphBlocks(lines: string[], lineStart: number, lineEnd: number): Array<{ lineStart: number; lineEnd: number; text: string; tokenCount: number }> {
  const blocks: Array<{ lineStart: number; lineEnd: number; text: string; tokenCount: number }> = [];
  let start: number | null = null;
  let current: string[] = [];

  for (let line = lineStart; line <= lineEnd; line += 1) {
    const text = lines[line - 1] ?? '';
    if (text.trim() === '') {
      if (start !== null) {
        blocks.push(makeBlock(start, line - 1, current));
        start = null;
        current = [];
      }
      continue;
    }
    if (start === null) start = line;
    current.push(text);
  }

  if (start !== null) {
    blocks.push(makeBlock(start, lineEnd, current));
  }
  return blocks;
}

function makeBlock(lineStart: number, lineEnd: number, lines: string[]): { lineStart: number; lineEnd: number; text: string; tokenCount: number } {
  const text = lines.join('\n');
  return { lineStart, lineEnd, text, tokenCount: approximateTokenCount(text) };
}

function toChunk(
  headingPath: string | null,
  blocks: Array<{ lineStart: number; lineEnd: number; text: string; tokenCount: number }>
): ParsedMarkdown['chunks'][number] {
  const body = blocks.map(block => block.text).join('\n\n');
  return {
    headingPath,
    lineStart: blocks[0].lineStart,
    lineEnd: blocks[blocks.length - 1].lineEnd,
    body,
    tokenCount: approximateTokenCount(body)
  };
}

function carryOverlap(
  blocks: Array<{ lineStart: number; lineEnd: number; text: string; tokenCount: number }>,
  overlapTokens: number
): Array<{ lineStart: number; lineEnd: number; text: string; tokenCount: number }> {
  if (overlapTokens <= 0) return [];
  const carried: typeof blocks = [];
  let count = 0;
  for (let index = blocks.length - 1; index >= 0; index -= 1) {
    const block = blocks[index];
    if (count + block.tokenCount > overlapTokens && carried.length > 0) break;
    carried.unshift(block);
    count += block.tokenCount;
    if (count >= overlapTokens) break;
  }
  return carried;
}

function sliceLines(lines: string[], lineStart: number, lineEnd: number): string {
  return lines.slice(lineStart - 1, lineEnd).join('\n').trimEnd();
}
