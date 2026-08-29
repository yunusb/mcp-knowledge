from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import yaml
from markdown_it import MarkdownIt
from markdown_it.token import Token

from company_kb_mcp.domain.citations import canonical_gitlab_blob_url
from company_kb_mcp.domain.models import ChunkRecord, RepositoryRecord
from company_kb_mcp.domain.utils import approximate_token_count, normalize_posix_path, sha256
from company_kb_mcp.ports.markdown_indexer import MarkdownIndexerPort


@dataclass(frozen=True)
class ParsedMarkdown:
    title: str | None
    frontmatter: dict[str, object]
    line_count: int
    chunks: list[dict[str, Any]]


class MarkdownIndexer(MarkdownIndexerPort):
    def __init__(self, *, chunk_max_tokens: int, chunk_overlap_tokens: int, min_chunk_tokens: int) -> None:
        self._chunk_max_tokens = chunk_max_tokens
        self._chunk_overlap_tokens = chunk_overlap_tokens
        self._min_chunk_tokens = min_chunk_tokens
        self._parser = MarkdownIt("commonmark")

    def parse(self, raw: str) -> ParsedMarkdown:
        frontmatter, body_offset = _extract_frontmatter(raw)
        tokens = self._parser.parse(raw)
        lines = raw.splitlines()
        title = frontmatter.get("title") if isinstance(frontmatter.get("title"), str) else None
        sections: list[dict[str, Any]] = []
        heading_stack: list[tuple[int, str]] = []
        current: dict[str, Any] | None = None

        for index, token in enumerate(tokens):
            if token.type != "heading_open" or not token.map:
                continue
            text = _heading_text(tokens, index)
            if not title and text:
                title = text
            depth = int(token.tag[1:]) if token.tag.startswith("h") and token.tag[1:].isdigit() else 1
            line_start = token.map[0] + 1
            if current:
                current["line_end"] = max(current["line_start"], line_start - 1)
                sections.append(current)
            while heading_stack and heading_stack[-1][0] >= depth:
                heading_stack.pop()
            if text:
                heading_stack.append((depth, text))
            current = {
                "heading_path": " > ".join(item[1] for item in heading_stack) or None,
                "line_start": line_start,
                "line_end": token.map[1],
            }

        if current:
            current["line_end"] = len(lines)
            sections.append(current)

        if not sections and raw.strip():
            first_line = body_offset + 1 if body_offset else 1
            sections.append({"heading_path": title, "line_start": first_line, "line_end": len(lines)})

        chunks = [
            chunk
            for section in sections
            for chunk in _split_section(
                lines,
                section,
                chunk_max_tokens=self._chunk_max_tokens,
                chunk_overlap_tokens=self._chunk_overlap_tokens,
            )
        ]
        return ParsedMarkdown(title=title, frontmatter=frontmatter, line_count=len(lines), chunks=chunks)

    def materialize_chunks(
        self,
        *,
        repo: RepositoryRecord,
        file_path: str,
        commit_sha: str,
        parsed: ParsedMarkdown,
    ) -> list[ChunkRecord]:
        normalized = normalize_posix_path(file_path)
        doc_id = document_id(repo.id, normalized, commit_sha)
        records: list[ChunkRecord] = []
        for chunk in parsed.chunks:
            heading_path = chunk.get("heading_path")
            body = str(chunk["body"])
            retrieval_content = "\n".join(
                item
                for item in [
                    f"Project: {repo.project_path}",
                    f"Path: {normalized}",
                    f"Headings: {heading_path}" if heading_path else "",
                    "",
                    body,
                ]
                if item != ""
            )
            line_start = int(chunk["line_start"])
            line_end = int(chunk["line_end"])
            records.append(
                ChunkRecord(
                    id=chunk_id(repo.id, normalized, commit_sha, line_start, line_end, retrieval_content),
                    document_id=doc_id,
                    repository_id=repo.id,
                    path=normalized,
                    commit_sha=commit_sha,
                    heading_path=str(heading_path) if heading_path else None,
                    line_start=line_start,
                    line_end=line_end,
                    content=retrieval_content,
                    content_hash=sha256(retrieval_content),
                    token_count=approximate_token_count(retrieval_content),
                    metadata_json=json.dumps(
                        {
                            "canonicalUrl": canonical_gitlab_blob_url(
                                repo, normalized, commit_sha, line_start, line_end
                            ),
                            "frontmatter": parsed.frontmatter,
                            "tags": _frontmatter_tags(parsed.frontmatter),
                        }
                    ),
                )
            )
        return records


def document_id(repository_id: str, file_path: str, commit_sha: str) -> str:
    return f"doc_{sha256(f'{repository_id}:{normalize_posix_path(file_path)}:{commit_sha}')[:32]}"


def chunk_id(repository_id: str, file_path: str, commit_sha: str, line_start: int, line_end: int, content: str) -> str:
    value = f"{repository_id}:{normalize_posix_path(file_path)}:{commit_sha}:{line_start}:{line_end}:{content}"
    return f"chunk_{sha256(value)[:32]}"


def _extract_frontmatter(raw: str) -> tuple[dict[str, object], int]:
    lines = raw.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, 0
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            data = yaml.safe_load("\n".join(lines[1:index])) or {}
            return (data if isinstance(data, dict) else {}), index + 1
    return {}, 0


def _frontmatter_tags(frontmatter: dict[str, object]) -> list[str]:
    tags = frontmatter.get("tags")
    if isinstance(tags, str):
        return [tags]
    if isinstance(tags, list):
        return [str(tag) for tag in tags]
    return []


def _heading_text(tokens: list[Token], index: int) -> str:
    if index + 1 < len(tokens) and tokens[index + 1].type == "inline":
        return tokens[index + 1].content.strip()
    return ""


def _split_section(
    lines: list[str],
    section: dict[str, Any],
    *,
    chunk_max_tokens: int,
    chunk_overlap_tokens: int,
) -> list[dict[str, Any]]:
    line_start = int(section["line_start"])
    line_end = int(section["line_end"])
    body = _slice_lines(lines, line_start, line_end)
    if approximate_token_count(body) <= chunk_max_tokens:
        return [
            {
                "heading_path": section["heading_path"],
                "line_start": line_start,
                "line_end": line_end,
                "body": body,
                "token_count": approximate_token_count(body),
            }
        ]

    blocks = _paragraph_blocks(lines, line_start, line_end)
    chunks: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    pending_tokens = 0
    for block in blocks:
        next_tokens = pending_tokens + int(block["token_count"])
        if pending and next_tokens > chunk_max_tokens:
            chunks.append(_to_chunk(section["heading_path"], pending))
            pending = _carry_overlap(pending, chunk_overlap_tokens)
            pending_tokens = sum(int(item["token_count"]) for item in pending)
        pending.append(block)
        pending_tokens += int(block["token_count"])
    if pending:
        chunks.append(_to_chunk(section["heading_path"], pending))
    return chunks


def _paragraph_blocks(lines: list[str], line_start: int, line_end: int) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    start: int | None = None
    current: list[str] = []
    for line_no in range(line_start, line_end + 1):
        text = lines[line_no - 1] if line_no - 1 < len(lines) else ""
        if not text.strip():
            if start is not None:
                blocks.append(_make_block(start, line_no - 1, current))
                start = None
                current = []
            continue
        if start is None:
            start = line_no
        current.append(text)
    if start is not None:
        blocks.append(_make_block(start, line_end, current))
    return blocks


def _make_block(line_start: int, line_end: int, lines: list[str]) -> dict[str, Any]:
    text = "\n".join(lines)
    return {"line_start": line_start, "line_end": line_end, "text": text, "token_count": approximate_token_count(text)}


def _to_chunk(heading_path: str | None, blocks: list[dict[str, Any]]) -> dict[str, Any]:
    body = "\n\n".join(str(block["text"]) for block in blocks)
    return {
        "heading_path": heading_path,
        "line_start": blocks[0]["line_start"],
        "line_end": blocks[-1]["line_end"],
        "body": body,
        "token_count": approximate_token_count(body),
    }


def _carry_overlap(blocks: list[dict[str, Any]], overlap_tokens: int) -> list[dict[str, Any]]:
    if overlap_tokens <= 0:
        return []
    carried: list[dict[str, Any]] = []
    count = 0
    for block in reversed(blocks):
        token_count = int(block["token_count"])
        if count + token_count > overlap_tokens and carried:
            break
        carried.insert(0, block)
        count += token_count
        if count >= overlap_tokens:
            break
    return carried


def _slice_lines(lines: list[str], line_start: int, line_end: int) -> str:
    return "\n".join(lines[line_start - 1 : line_end]).rstrip()
