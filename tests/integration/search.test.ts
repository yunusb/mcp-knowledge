import { describe, expect, it } from 'vitest';
import { RetrievalEngine } from '../../src/retrieval/hybrid-search.js';
import { DisabledVectorStore } from '../../src/retrieval/vector-store.js';
import { createDb, createTempDir, seedMarkdown, testConfig, testRepo } from '../helpers/company-kb-test-utils.js';

describe('keyword search integration', () => {
  it('indexes markdown chunks and returns citations', async () => {
    const tmp = createTempDir();
    const config = testConfig(tmp);
    const db = createDb(config);
    const repo = testRepo(tmp);

    const raw = `# Service X

## Production rollback

To roll back service X, use Helm release history and select the last stable revision.
`;
    seedMarkdown({ db, repo, raw });

    const retrieval = new RetrievalEngine(config, db, new DisabledVectorStore());
    const result = await retrieval.search({ query: 'rollback helm history', limit: 3, searchMode: 'keyword' });

    expect(result.results.length).toBeGreaterThanOrEqual(1);
    expect(result.results[0].source.project).toBe('engineering/platform/runbooks');
    expect(result.results[0].source.url).toContain('/-/blob/9f31a2c/docs/service-x/rollback.md#L');
    db.close();
  });
});
