#!/usr/bin/env python3

"""
Parse a local Claude Code session transcript without opening Claude.

Usage:
    python claude-history.py <session-id-or-prefix>
    python claude-history.py <session-id-or-prefix> --format markdown
    python claude-history.py <session-id-or-prefix> --include-tools
    python claude-history.py <session-id-or-prefix> --claude-dir ~/.claude
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def expand_path(path: str) -> Path:
    return Path(path).expanduser().resolve()


def find_session_files(claude_dir: Path, session_id: str) -> list[Path]:
    projects_dir = claude_dir / "projects"

    if not projects_dir.exists():
        raise FileNotFoundError(f"Claude projects directory not found: {projects_dir}")

    matches: list[Path] = []

    for path in projects_dir.rglob("*.jsonl"):
        stem = path.stem

        if stem == session_id or stem.startswith(session_id):
            matches.append(path)

    return sorted(matches, key=lambda p: p.stat().st_mtime, reverse=True)


def extract_text_from_content(content: Any) -> str:
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts: list[str] = []

        for block in content:
            if isinstance(block, str):
                parts.append(block)
                continue

            if not isinstance(block, dict):
                continue

            block_type = block.get("type")

            if block_type == "text":
                text = block.get("text")
                if text:
                    parts.append(str(text))

            elif block_type == "tool_use":
                name = block.get("name", "unknown_tool")
                tool_input = block.get("input", {})
                parts.append(f"[tool_use: {name}]\n{json.dumps(tool_input, indent=2)}")

            elif block_type == "tool_result":
                result = block.get("content", "")
                parts.append(f"[tool_result]\n{result}")

        return "\n\n".join(parts)

    return ""


def normalize_message(record: dict[str, Any], include_tools: bool) -> tuple[str, str, str | None] | None:
    timestamp = record.get("timestamp") or record.get("created_at")

    message = record.get("message")
    if isinstance(message, dict):
        role = message.get("role")
        content = extract_text_from_content(message.get("content"))

        if not include_tools and content.startswith("[tool_"):
            return None

        if role and content:
            return role, content, timestamp

    record_type = record.get("type")

    if record_type in {"user", "assistant", "system"}:
        content = extract_text_from_content(record.get("content") or record.get("text") or record.get("message"))

        if content:
            return record_type, content, timestamp

    if include_tools and record_type:
        content = extract_text_from_content(record.get("content") or record.get("toolUseResult") or record)

        if content:
            return record_type, content, timestamp

    return None


def render_plain(messages: list[tuple[str, str, str | None]]) -> str:
    output: list[str] = []

    for role, content, timestamp in messages:
        header = role.upper()
        if timestamp:
            header += f"  {timestamp}"

        output.append("=" * len(header))
        output.append(header)
        output.append("=" * len(header))
        output.append(content.strip())
        output.append("")

    return "\n".join(output).rstrip() + "\n"


def render_markdown(messages: list[tuple[str, str, str | None]]) -> str:
    output: list[str] = []

    for role, content, timestamp in messages:
        title = role.title()
        if timestamp:
            title += f" — `{timestamp}`"

        output.append(f"##### {title}")
        output.append("")
        output.append(content.strip())
        output.append("")

    return "\n".join(output).rstrip() + "\n"


def parse_transcript(path: Path, include_tools: bool) -> list[tuple[str, str, str | None]]:
    messages: list[tuple[str, str, str | None]] = []

    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            line = line.strip()

            if not line:
                continue

            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                print(f"Skipping invalid JSON on line {line_number}: {error}", file=sys.stderr)
                continue

            normalized = normalize_message(record, include_tools=include_tools)

            if normalized:
                messages.append(normalized)

    return messages


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read a Claude Code session transcript from local JSONL files."
    )
    parser.add_argument(
        "session_id",
        help="Claude session ID or unique prefix, same value you would pass to claude --resume.",
    )
    parser.add_argument(
        "--claude-dir",
        default="~/.claude",
        help="Claude config directory. Default: ~/.claude",
    )
    parser.add_argument(
        "--format",
        choices=["plain", "markdown"],
        default="plain",
        help="Output format. Default: plain",
    )
    parser.add_argument(
        "--include-tools",
        action="store_true",
        help="Include tool calls and tool results where available.",
    )
    parser.add_argument(
        "--path-only",
        action="store_true",
        help="Only print the resolved JSONL transcript path.",
    )

    args = parser.parse_args()

    claude_dir = expand_path(args.claude_dir)
    matches = find_session_files(claude_dir, args.session_id)

    if not matches:
        print(f"No Claude transcript found for session ID/prefix: {args.session_id}", file=sys.stderr)
        print(f"Searched under: {claude_dir / 'projects'}", file=sys.stderr)
        return 1

    if len(matches) > 1:
        print("Multiple matching sessions found. Use a longer session ID prefix:", file=sys.stderr)
        for match in matches:
            print(f"  {match}", file=sys.stderr)
        return 2

    transcript_path = matches[0]

    if args.path_only:
        print(transcript_path)
        return 0

    messages = parse_transcript(transcript_path, include_tools=args.include_tools)

    if args.format == "markdown":
        print(render_markdown(messages), end="")
    else:
        print(render_plain(messages), end="")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
