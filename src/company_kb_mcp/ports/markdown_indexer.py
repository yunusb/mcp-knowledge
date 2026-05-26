from __future__ import annotations

from typing import Protocol

from company_kb_mcp.domain.models import ChunkRecord, RepositoryRecord


class ParsedMarkdown(Protocol):
    title: str | None
    frontmatter: dict[str, object]
    line_count: int
    chunks: list[dict[str, object]]


class MarkdownIndexerPort(Protocol):
    def parse(self, raw: str) -> ParsedMarkdown: ...

    def materialize_chunks(
        self,
        *,
        repo: RepositoryRecord,
        file_path: str,
        commit_sha: str,
        parsed: ParsedMarkdown,
    ) -> list[ChunkRecord]: ...
