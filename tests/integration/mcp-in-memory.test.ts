import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js';
import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { createRuntime, createServer } from '../../src/mcp/server.js';
import { createTempDir, seedMarkdown, testConfig, testRepo } from '../helpers/company-kb-test-utils.js';

describe('company-kb MCP server with in-memory transport', () => {
  it('serves registered tools in-process for coverage and protocol validation', async () => {
    const tmp = createTempDir('company-kb-mcp-memory-');
    const config = testConfig(tmp, {
      gitlab: {
        baseUrl: 'https://gitlab.example.com',
        auth: { mode: 'env', tokenEnv: 'COMPANY_KB_MEMORY_TOKEN' }
      }
    });
    const runtime = createRuntime(config);
    const repo = testRepo(tmp);
    fs.mkdirSync(path.join(repo.localPath, 'docs', 'service-x'), { recursive: true });
    fs.writeFileSync(
      path.join(repo.localPath, 'docs', 'service-x', 'rollback.md'),
      '# Service X\n\n## Production rollback\n\nUse Helm release history for rollback and cite this runbook.\n'
    );
    seedMarkdown({
      db: runtime.db,
      repo,
      raw: `# Service X

## Production rollback

Use Helm release history for rollback and cite this runbook.
`
    });

    const server = createServer(config, runtime);
    const client = new Client({ name: 'company-kb-memory-test', version: '0.0.0' });
    const [clientTransport, serverTransport] = InMemoryTransport.createLinkedPair();

    try {
      await server.connect(serverTransport);
      await client.connect(clientTransport);

      const tools = await client.listTools();
      expect(tools.tools.some(tool => tool.name === 'company_kb_answer')).toBe(true);

      const status = await client.callTool({ name: 'company_kb_status', arguments: {} });
      const statusPayload = payload(status);
      expect(statusPayload.index.chunks).toBeGreaterThan(0);
      expect(statusPayload.gitlab.authenticated).toBe(false);

      const missingReference = await client.callTool({ name: 'company_kb_open_doc', arguments: {} });
      expect(payload(missingReference).error.code).toBe('OPEN_DOC_REFERENCE_REQUIRED');

      const openedByPath = await client.callTool({
        name: 'company_kb_open_doc',
        arguments: {
          project: 'engineering/platform/runbooks',
          path: 'docs/service-x/rollback.md',
          lineStart: 1,
          lineEnd: 5
        }
      });
      expect(payload(openedByPath).document.content).toContain('Helm release history');

      const answer = await client.callTool({
        name: 'company_kb_answer',
        arguments: { question: 'How do we roll back service X?', limit: 3 }
      });
      const answerPayload = payload(answer);
      expect(answerPayload.evidence.length).toBeGreaterThan(0);
      expect(answerPayload.evidence[0].source.url).toContain('/-/blob/9f31a2c/');

      const recent = await client.callTool({ name: 'company_kb_recent_changes', arguments: { days: 90, limit: 5 } });
      expect(recent.isError, JSON.stringify(recent, null, 2)).toBeFalsy();
      const recentPayload = payload(recent);
      expect(recentPayload).toHaveProperty('changes');
      expect(recentPayload.changes.length).toBeGreaterThan(0);

      const sync = await client.callTool({ name: 'company_kb_sync', arguments: { scope: 'changed' } });
      const syncPayload = payload(sync);
      expect(syncPayload.status).toBe('error');
      expect(syncPayload.errors[0].code).toBe('GITLAB_TOKEN_MISSING');
    } finally {
      await client.close();
      await server.close();
      runtime.db.close();
    }
  });
});

function payload(result: { structuredContent?: Record<string, unknown>; content?: Array<{ type: string; text?: string }> }): any {
  if (result.structuredContent) return result.structuredContent;
  const text = result.content?.find(item => item.type === 'text')?.text;
  if (!text) throw new Error('MCP result did not include structured content or text JSON');
  return JSON.parse(text);
}
