from __future__ import annotations

from company_kb_mcp.adapters.indexing.markdown import MarkdownIndexer
from tests.helpers.factories import make_repo


def test_parse_markdown_extracts_frontmatter_headings_and_lines() -> None:
    raw = """---
title: Rollback Guide
tags:
  - ops
---
# Service X

Intro.

## Production rollback

Run helm rollback.
"""

    parsed = MarkdownIndexer(chunk_max_tokens=700, chunk_overlap_tokens=100, min_chunk_tokens=80).parse(raw)

    assert parsed.title == "Rollback Guide"
    assert parsed.frontmatter["tags"] == ["ops"]
    assert parsed.chunks[0]["heading_path"] == "Service X"
    assert parsed.chunks[1]["heading_path"] == "Service X > Production rollback"
    assert parsed.chunks[1]["line_start"] == 10


def test_materialize_chunks_adds_retrieval_metadata(tmp_path) -> None:
    repo = make_repo(tmp_path)
    indexer = MarkdownIndexer(chunk_max_tokens=700, chunk_overlap_tokens=100, min_chunk_tokens=80)
    parsed = indexer.parse("# Rollback\n\nRun helm rollback.")

    chunks = indexer.materialize_chunks(repo=repo, file_path="docs/rollback.md", commit_sha="abc123", parsed=parsed)

    assert chunks[0].id.startswith("chunk_")
    assert "Project: engineering/platform/runbooks" in chunks[0].content
    assert "Headings: Rollback" in chunks[0].content
    assert "canonicalUrl" in (chunks[0].metadata_json or "")
