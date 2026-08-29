# Architecture

Company KB MCP is a local stdio MCP server for searching GitLab-hosted Markdown knowledge. Its main job is to turn
selected GitLab repositories into a local, read-only retrieval index that AI coding assistants can query safely.

## Runtime Shape

The process starts as a command-line program and then runs as an MCP stdio server. The MCP layer owns the external tool
contract. The application layer owns orchestration. Adapters own filesystem, GitLab, Git, SQLite, embeddings, vector
search, logging, and config details.

```mermaid
flowchart LR
  Client[GitHub Copilot or Claude Code] -->|MCP stdio| MCP[MCP Interface]
  MCP --> Container[Application Container]

  Container --> Config[Config Loader]
  Container --> Sync[Sync Service]
  Container --> Retrieval[Retrieval Service]
  Container --> Store[SQLite Document Store]
  Container --> Logger[JSON Logger]

  Sync --> GitLab[GitLab Client]
  Sync --> Git[Subprocess Git Runner]
  Sync --> Locks[Repository Lock Manager]
  Sync --> Indexer[Markdown Indexer]
  Sync --> Store
  Sync --> Embeddings[Embedding Provider]
  Sync --> Vectors[Vector Index]

  Retrieval --> Store
  Retrieval --> Embeddings
  Retrieval --> Vectors
  Retrieval --> Security[Secret Redaction and Untrusted Content Guard]

  GitLab --> GitLabAPI[GitLab API]
  Git --> Cache[Local Repository Cache]
  Store --> SQLite[(SQLite + FTS5)]
  Vectors --> SQLiteVec[(sqlite-vec)]
  Embeddings --> Model[FastEmbed or Disabled Provider]
```

## Major Components

### MCP Interface

The MCP interface registers tools, resources, and prompts with FastMCP. It converts MCP tool inputs into application
calls and wraps failures into safe error payloads.

Tools exposed to clients:

- `company_kb_status`
- `company_kb_sync`
- `company_kb_sync_repository`
- `company_kb_list_repositories`
- `company_kb_remove_repository`
- `company_kb_search`
- `company_kb_open_doc`
- `company_kb_answer`
- `company_kb_recent_changes`

Resources exposed to clients:

- `company-kb://index/status`
- `company-kb://chunk/{chunk_id}`

Prompts exposed to clients:

- `company-kb.answer-with-citations`
- `company-kb.find-runbook`
- `company-kb.compare-docs`
- `company-kb.explain-architecture-decision`

### Command-Line Interface

The CLI starts the MCP server and exposes maintenance commands for local development and debugging:

- `serve`
- `sync`
- `sync-url`
- `list`
- `remove`
- `status`

The MCP server routes logs to stderr so stdout remains reserved for the MCP protocol.

### Application Container

The application container builds and owns the runtime dependencies. It loads config, creates the logger, opens the local
SQLite store, selects embedding and vector providers, and wires the sync and retrieval services.

It also implements repository-level convenience operations:

- Sync one repository by GitLab URL.
- List repositories already present in the local index.
- Remove a repository from the local index and optionally delete the cached clone.

### Config Loader

The config loader reads YAML config when present and otherwise builds a default config. Environment variables can override
common paths and startup behavior.

Important defaults:

- GitLab base URL: `https://gitlab.com`
- Auth mode: anonymous unless a repository sync request selects env auth.
- Discovery mode: explicit repository URLs.
- Sync mode: shallow clone with sparse checkout patterns for Markdown-oriented paths.
- Keyword search: enabled.
- Semantic search: disabled unless configured.
- Secret redaction: enabled.

### GitLab Client and Auth

The GitLab client resolves projects and validates tokens through the GitLab API. Auth supports:

- Anonymous access for public repositories.
- Environment-token access through `GITLAB_TOKEN` or another configured token variable.
- SSH-agent clone mode for clone-only workflows.

For HTTPS git clone with a token, the auth adapter creates a local `GIT_ASKPASS` helper so token values are not embedded
in Git remote URLs.

### Sync Service

The sync service owns repository refresh and indexing.

For each repository it:

1. Acquires a per-repository lock.
2. Resolves auth.
3. Clones the repository if it is missing, or fetches the configured branch if cached.
4. Detects whether HEAD changed.
5. Lists changed Markdown files, or all Markdown files for first sync and forced sync.
6. Parses, chunks, and stores changed documents.
7. Deletes index entries for removed documents.
8. Updates vector embeddings when semantic search is enabled.

The service returns a sync summary with checked repositories, updated repositories, indexed files, deleted files, and
safe errors.

### Git Runner and Lock Manager

The Git runner wraps subprocess calls to `git` and turns command failures into safe application errors. The lock manager
prevents concurrent sync work from corrupting the same repository cache or index records.

### Markdown Indexer

The Markdown indexer parses Markdown with CommonMark, extracts YAML frontmatter, identifies headings, and splits content
into retrieval chunks. Each chunk includes project, path, heading, line range, content hash, and canonical GitLab source
metadata.

### SQLite Document Store

The document store persists:

- Repositories.
- Documents.
- Chunks.
- FTS5 rows for keyword search.

It also supports repository summaries, chunk lookup, recent changes, status counts, and repository/document deletion.

### Embedding Provider and Vector Index

Semantic search is optional. When enabled, the embedding provider creates local embeddings for chunks and queries. The
sqlite-vec adapter stores vectors in the same SQLite database and filters vector search by project, group, path prefix,
and updated-after constraints.

When semantic search is disabled, disabled provider adapters keep the same application contracts without doing vector
work.

### Retrieval Service

The retrieval service handles search and chunk opening. It can run keyword search, semantic search, or hybrid search.
Hybrid search merges keyword and semantic results by chunk ID and returns ranked snippets with source metadata.

All returned documentation content is treated as untrusted source material. Secret-looking values are redacted before
content reaches the MCP client.

### Telemetry and Safe Errors

Logs are structured JSON messages. Sensitive keys and secret-looking strings are redacted before output.

Tool failures are caught at the MCP boundary and returned as safe error objects rather than raw exceptions.

## Main Flows

### Add a Repository by URL

This flow is used when the assistant calls `company_kb_sync_repository`.

```mermaid
sequenceDiagram
  participant User
  participant Client as Copilot or Claude Code
  participant MCP as MCP Interface
  participant App as Application Container
  participant GitLab as GitLab Client
  participant Sync as Sync Service
  participant Git as Git Runner
  participant Indexer as Markdown Indexer
  participant Store as SQLite Store
  participant Vec as Vector Index

  User->>Client: Ask to add a GitLab repository URL
  Client->>MCP: company_kb_sync_repository(url)
  MCP->>App: sync_repository_url(url)
  App->>App: Parse URL, choose auth mode, build request config
  App->>Sync: sync(scope=project, project)
  Sync->>GitLab: get_project(project path)
  GitLab-->>Sync: Project metadata
  Sync->>Sync: Acquire repository lock
  Sync->>Git: clone repository if cache is missing
  Git-->>Sync: Local worktree
  Sync->>Git: rev-parse HEAD
  Sync->>Git: list Markdown files
  Sync->>Indexer: Parse and chunk Markdown
  Indexer-->>Sync: Document chunks
  Sync->>Store: Upsert repository, documents, chunks, FTS rows
  opt semantic search enabled
    Sync->>Vec: Delete old vectors and upsert new embeddings
  end
  Sync-->>App: Sync summary
  App-->>MCP: Repository and sync result
  MCP-->>Client: Safe JSON result
  Client-->>User: Repository is indexed
```

### Refresh Existing Repositories

This flow is used when the assistant calls `company_kb_sync` without a project, or when auto-sync on startup is enabled.

```mermaid
sequenceDiagram
  participant Client as Copilot or Claude Code
  participant MCP as MCP Interface
  participant Sync as Sync Service
  participant Store as SQLite Store
  participant Git as Git Runner
  participant Indexer as Markdown Indexer
  participant Vec as Vector Index

  Client->>MCP: company_kb_sync(scope=changed)
  MCP->>Sync: sync_cached_repositories()
  Sync->>Store: list_repositories()
  Store-->>Sync: Cached repositories
  loop each repository
    Sync->>Sync: Acquire repository lock
    Sync->>Git: rev-parse current HEAD
    Sync->>Git: fetch default branch
    Sync->>Git: checkout FETCH_HEAD
    Sync->>Git: rev-parse new HEAD
    alt repository unchanged and force is false
      Sync-->>Sync: Skip indexing
    else repository changed
      Sync->>Git: diff old HEAD to new HEAD
      Sync->>Indexer: Parse changed Markdown files
      Sync->>Store: Replace changed documents and chunks
      Sync->>Store: Delete removed documents
      opt semantic search enabled
        Sync->>Vec: Replace affected vectors
      end
    end
  end
  Sync-->>MCP: Sync summary
  MCP-->>Client: Safe JSON result
```

### Search and Answer With Citations

This flow is used by `company_kb_search` and by `company_kb_answer`, which builds an evidence pack from search results.

```mermaid
sequenceDiagram
  participant User
  participant Client as Copilot or Claude Code
  participant MCP as MCP Interface
  participant Retrieval as Retrieval Service
  participant Store as SQLite Store
  participant Emb as Embedding Provider
  participant Vec as Vector Index
  participant Security as Redaction

  User->>Client: Ask a question about company docs
  Client->>MCP: company_kb_search(query) or company_kb_answer(question)
  MCP->>Retrieval: search(query, filters, mode)
  Retrieval->>Store: keyword_search(query, filters)
  Store-->>Retrieval: FTS-ranked chunks
  opt semantic or hybrid search enabled
    Retrieval->>Emb: embed_query(query)
    Emb-->>Retrieval: Query vector
    Retrieval->>Vec: search(query vector, filters)
    Vec-->>Retrieval: Vector hits
    Retrieval->>Store: get_chunks(hit IDs)
    Store-->>Retrieval: Chunk rows
  end
  Retrieval->>Retrieval: Merge and rank results
  Retrieval->>Security: Redact secrets and add untrusted-content guard
  Security-->>Retrieval: Safe snippets
  Retrieval-->>MCP: Results with source metadata and URLs
  MCP-->>Client: Evidence or search result JSON
  Client-->>User: Cited answer
```

### Open a Document or Chunk

This flow is used when search results need surrounding source context.

```mermaid
sequenceDiagram
  participant Client as Copilot or Claude Code
  participant MCP as MCP Interface
  participant Retrieval as Retrieval Service
  participant Store as SQLite Store
  participant Cache as Local Repository Cache
  participant Security as Redaction

  Client->>MCP: company_kb_open_doc(chunkId or project + path)
  alt chunkId provided
    MCP->>Retrieval: open_chunk(chunkId)
    Retrieval->>Store: get_chunk(chunkId)
    Store-->>Retrieval: Indexed chunk row
    Retrieval-->>MCP: Safe chunk content
  else project and path provided
    MCP->>Store: get_repository_by_project(project)
    Store-->>MCP: Repository record
    MCP->>Cache: Read file from cached worktree
    Cache-->>MCP: Requested line range
  end
  MCP->>Security: Redact secrets and add untrusted-content guard
  Security-->>MCP: Safe excerpt
  MCP-->>Client: Document content with GitLab URL
```

### Remove a Repository

This flow is used when the assistant calls `company_kb_remove_repository`.

```mermaid
sequenceDiagram
  participant User
  participant Client as Copilot or Claude Code
  participant MCP as MCP Interface
  participant App as Application Container
  participant Store as SQLite Store
  participant Vec as Vector Index
  participant Cache as Local Repository Cache

  User->>Client: Ask to remove a repository from company-kb
  Client->>MCP: company_kb_remove_repository(project or url)
  MCP->>App: remove_repository(project or url, deleteCache)
  App->>Store: get_repository_by_project(project)
  Store-->>App: Repository record
  App->>Store: list_chunk_ids_for_repository(repository)
  Store-->>App: Chunk IDs
  App->>Vec: delete(chunk IDs)
  App->>Store: delete_repository(repository)
  opt deleteCache is true
    App->>Cache: Delete cached repository directory
  end
  App-->>MCP: Removal result
  MCP-->>Client: Safe JSON result
  Client-->>User: Repository removed locally
```

## Data Boundaries

- Source repositories stay in GitLab and are cloned read-only into a per-user local cache.
- The SQLite index and optional vectors are local to the user's machine.
- Tokens are read from environment variables at runtime and are not stored in the SQLite index.
- Git remote URLs do not contain token values.
- Tool outputs include source citations but redact secret-looking content.

## Operational Notes

- The stdio MCP server must keep stdout reserved for MCP protocol messages.
- Logs should go to stderr or a file.
- Repository sync is lock-protected per project.
- First semantic indexing can be slower because the embedding model may need to be downloaded locally.
- If a repository has not changed and force is false, sync skips re-indexing.
