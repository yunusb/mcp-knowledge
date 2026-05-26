export type AuthMode = 'env' | 'token-from-keychain' | 'oauth' | 'ssh-agent';
export type DiscoveryMode = 'explicit' | 'groups';
export type SearchMode = 'hybrid' | 'keyword' | 'semantic';
export type SyncScope = 'all' | 'changed' | 'project';

export type GitLabProject = {
  id: number;
  pathWithNamespace: string;
  defaultBranch: string;
  httpUrlToRepo: string;
  sshUrlToRepo?: string;
  webUrl: string;
  archived: boolean;
};

export type CompanyKbConfig = {
  configPath: string;
  gitlab: {
    baseUrl: string;
    auth: {
      mode: AuthMode;
      tokenEnv: string;
    };
  };
  repositories: {
    discovery: {
      mode: DiscoveryMode;
      groups: string[];
      includeSubgroups: boolean;
      includeArchived: boolean;
    };
    allowlist: string[];
    exclude: string[];
  };
  sync: {
    cacheDir: string;
    defaultBranchOnly: boolean;
    shallow: boolean;
    depth: number;
    intervalMinutes: number;
    sparseCheckout: {
      enabled: boolean;
      patterns: string[];
    };
  };
  index: {
    dataDir: string;
    chunkMaxTokens: number;
    chunkOverlapTokens: number;
    minChunkTokens: number;
    keywordSearch: boolean;
    semanticSearch: boolean;
    embedding: {
      provider: 'local' | 'openai' | 'azure-openai' | 'disabled';
      model: string;
    };
    rerank: {
      enabled: boolean;
    };
  };
  security: {
    readOnly: boolean;
    redactSecrets: boolean;
    maxReturnedChars: number;
    allowedUrlHosts: string[];
  };
  logging: {
    level: 'debug' | 'info' | 'warn' | 'error';
    logFile: string;
  };
};

export type RepositoryRecord = {
  id: string;
  host: string;
  projectId: number | null;
  projectPath: string;
  defaultBranch: string;
  cloneUrl: string;
  webUrl: string;
  localPath: string;
  headSha: string | null;
  lastSyncAt: string | null;
  accessible: boolean;
};

export type DocumentRecord = {
  id: string;
  repositoryId: string;
  path: string;
  commitSha: string;
  blobSha: string | null;
  title: string | null;
  frontmatterJson: string | null;
  lineCount: number;
  sizeBytes: number;
  lastCommitAt: string | null;
  canonicalUrl: string;
  indexedAt: string;
};

export type ChunkRecord = {
  id: string;
  documentId: string;
  repositoryId: string;
  path: string;
  commitSha: string;
  headingPath: string | null;
  lineStart: number;
  lineEnd: number;
  content: string;
  contentHash: string;
  tokenCount: number;
  metadataJson: string | null;
  embeddingId: string | null;
};

export type SourceCitation = {
  host: string;
  project: string;
  path: string;
  branch: string;
  commit: string;
  heading: string | null;
  lineStart: number;
  lineEnd: number;
  url: string;
};

export type SearchResult = {
  id: string;
  title: string;
  summary: string;
  snippet: string;
  score: number;
  redactionsApplied: boolean;
  source: SourceCitation;
};

export type SearchFilters = {
  project?: string;
  group?: string;
  pathPrefix?: string;
  tags?: string[];
  updatedAfter?: string;
};

export type SyncSummary = {
  status: 'ok' | 'partial' | 'error';
  startedAt: string;
  finishedAt: string;
  repositoriesChecked: number;
  repositoriesUpdated: number;
  filesIndexed: number;
  filesDeleted: number;
  errors: Array<{
    project?: string;
    code: string;
    message: string;
    safeDetails?: string;
    suggestedAction?: string;
  }>;
};

export type StatusResult = {
  status: 'ok' | 'degraded' | 'error';
  gitlab: {
    baseUrl: string;
    authenticated: boolean;
    authMode: AuthMode;
    message?: string;
  };
  repositories: {
    configured: number;
    cloned: number;
    lastSyncAt: string | null;
  };
  index: {
    documents: number;
    chunks: number;
    semanticSearch: boolean;
    keywordSearch: boolean;
  };
};
