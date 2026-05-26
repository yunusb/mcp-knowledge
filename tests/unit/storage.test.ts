import { describe, expect, it } from 'vitest';
import { createDb, createTempDir, seedMarkdown, testConfig, testRepo } from '../helpers/company-kb-test-utils.js';

describe('KnowledgeDatabase mutations', () => {
  it('tracks status, recent changes, document deletion, and inaccessible repositories', () => {
    const tmp = createTempDir();
    const config = testConfig(tmp);
    const db = createDb(config);
    const repo = testRepo(tmp);

    seedMarkdown({
      db,
      repo,
      raw: '# Service X\n\n## Rollback\n\nUse Helm rollback.',
      filePath: 'docs/service-x/rollback.md'
    });

    expect(db.statusCounts()).toMatchObject({ repositories: 1, cloned: 1, documents: 1 });
    expect(db.listRecentChanges(90, undefined, 10)).toHaveLength(1);

    db.deleteDocumentByPath(repo.id, 'docs/service-x/rollback.md');
    expect(db.statusCounts().documents).toBe(0);
    expect(db.keywordSearch('rollback', {}, 5)).toEqual([]);

    seedMarkdown({
      db,
      repo,
      raw: '# Service X\n\n## Rollback\n\nUse Helm rollback.',
      filePath: 'docs/service-x/rollback.md'
    });
    db.markRepositoryInaccessible(repo.id);

    expect(db.getRepository(repo.id)?.accessible).toBe(false);
    expect(db.statusCounts().documents).toBe(0);
    db.close();
  });
});
