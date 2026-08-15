#!/usr/bin/env python3
"""Render a session's data-agent transcripts into one readable trace file.

The judges (PostTrainBench-style agent-as-judge passes) work from the trace
of what the data agent actually did. run_session.sh records that trace as
stream-JSONL files in the session directory:

    agent_initial.jsonl          initial harness invocation
    agent_continue_<n>.jsonl     reprompt continuations, in order
    agent_custom_command.log     custom-harness output (plain text)

This tool concatenates them in order and formats the events into plain text.
Claude Code stream-json events and Codex exec --json events are both
supported; unknown event shapes are kept as compact raw JSON so no evidence
is silently dropped.

Usage:
    python3 parse_agent_trace.py --session-dir artifacts/runs/<run_id> \
        --output artifacts/runs/<run_id>/judge/agent_trace.txt
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

MAX_BLOCK_CHARS = 20000


def indent_block(text: str, indent: str = "  ") -> str:
    text = text or ""
    if len(text) > MAX_BLOCK_CHARS:
        omitted = len(text) - MAX_BLOCK_CHARS
        half = MAX_BLOCK_CHARS // 2
        text = text[:half] + f"\n... [{omitted} chars omitted] ...\n" + text[-half:]
    return "\n".join(f"{indent}{line}" if line else indent.rstrip() for line in text.splitlines())


def compact_json(data: Any) -> str:
    try:
        return json.dumps(data, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(data)


class TraceFormatter:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.tool_names: dict[str, str] = {}

    def add_section(self, title: str) -> None:
        self.lines.append("=" * 72)
        self.lines.append(f"== {title}")
        self.lines.append("=" * 72)
        self.lines.append("")

    def add_raw_text(self, text: str) -> None:
        self.lines.append(indent_block(text, indent=""))
        self.lines.append("")

    def process_line(self, raw: str) -> None:
        raw = raw.strip()
        if not raw:
            return
        try:
            event = json.loads(raw)
        except json.JSONDecodeError:
            self.lines.append(raw)
            return
        if not isinstance(event, dict):
            self.lines.append(compact_json(event))
            return
        if not self._handle_claude(event) and not self._handle_codex(event):
            self.lines.append(f"[event {event.get('type', 'unknown')}] {compact_json(event)[:2000]}")
            self.lines.append("")

    # -- Claude Code stream-json ------------------------------------------

    def _handle_claude(self, event: dict) -> bool:
        etype = event.get("type")
        if etype == "system":
            if event.get("subtype") == "init":
                self.lines.append(f"Session start — model {event.get('model', 'unknown')}, cwd {event.get('cwd', '?')}")
                self.lines.append("")
            return True
        if etype in ("assistant", "user"):
            message = event.get("message") or {}
            content = message.get("content")
            if content is None:
                return False
            role = message.get("role") or etype
            self.lines.append(f"{role.title()}:")
            if isinstance(content, str):
                self.lines.append(indent_block(content))
            else:
                for block in content:
                    if not isinstance(block, dict):
                        self.lines.append(indent_block(str(block)))
                        continue
                    btype = block.get("type")
                    if btype == "text":
                        self.lines.append(indent_block(block.get("text", "")))
                    elif btype == "thinking":
                        self.lines.append("  [thinking]")
                        self.lines.append(indent_block(block.get("thinking", ""), indent="    "))
                    elif btype == "tool_use":
                        self._claude_tool_use(block)
                    elif btype == "tool_result":
                        self._claude_tool_result(block)
                    else:
                        self.lines.append(f"  [{btype} block] {compact_json(block)[:2000]}")
            self.lines.append("")
            return True
        if etype == "result":
            summary = {k: event.get(k) for k in ("subtype", "is_error", "duration_ms", "num_turns", "total_cost_usd")
                       if k in event}
            self.lines.append(f"Harness result: {compact_json(summary)}")
            self.lines.append("")
            return True
        return False

    def _claude_tool_use(self, block: dict) -> None:
        tool_id = block.get("id", "")
        name = block.get("name", "tool")
        self.tool_names[tool_id] = name
        payload = block.get("input")
        self.lines.append(f"  Tool call — {name}")
        if isinstance(payload, dict) and isinstance(payload.get("command"), str):
            self.lines.append(indent_block(f"$ {payload['command']}", indent="    "))
            description = payload.get("description")
            if description:
                self.lines.append(f"    # {description}")
        else:
            self.lines.append(indent_block(compact_json(payload), indent="    "))

    def _claude_tool_result(self, block: dict) -> None:
        tool_id = block.get("tool_use_id", "")
        name = self.tool_names.get(tool_id, "tool")
        content = block.get("content")
        chunks: list[str] = []
        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    chunks.append(item.get("text", ""))
                elif isinstance(item, str):
                    chunks.append(item)
                else:
                    chunks.append(compact_json(item))
        elif isinstance(content, str):
            chunks.append(content)
        elif content is not None:
            chunks.append(compact_json(content))
        marker = " (error)" if block.get("is_error") else ""
        self.lines.append(f"  Tool result — {name}{marker}")
        self.lines.append(indent_block("\n".join(chunks), indent="    "))

    # -- Codex exec --json -------------------------------------------------

    def _handle_codex(self, event: dict) -> bool:
        msg = event.get("msg")
        if isinstance(msg, dict) and "type" in msg:
            return self._codex_msg(msg)
        item = event.get("item")
        if isinstance(event.get("type"), str) and event["type"].startswith(("item.", "turn.", "thread.")):
            if isinstance(item, dict):
                return self._codex_item(event["type"], item)
            self.lines.append(f"[codex {event['type']}] {compact_json({k: v for k, v in event.items() if k != 'type'})[:1000]}")
            self.lines.append("")
            return True
        return False

    def _codex_msg(self, msg: dict) -> bool:
        mtype = msg.get("type")
        if mtype in ("agent_message", "agent_reasoning"):
            label = "Assistant" if mtype == "agent_message" else "Assistant [reasoning]"
            self.lines.append(f"{label}:")
            self.lines.append(indent_block(str(msg.get("message") or msg.get("text") or "")))
            self.lines.append("")
        elif mtype in ("exec_command_begin", "exec_command_end"):
            if mtype == "exec_command_begin":
                command = msg.get("command")
                if isinstance(command, list):
                    command = " ".join(str(part) for part in command)
                self.lines.append("  Tool call — shell")
                self.lines.append(indent_block(f"$ {command}", indent="    "))
            else:
                self.lines.append(f"  Tool result — shell (exit {msg.get('exit_code')})")
                self.lines.append(indent_block(str(msg.get("aggregated_output") or msg.get("stdout") or ""), indent="    "))
                self.lines.append("")
        elif mtype in ("task_started", "task_complete", "token_count", "session_configured"):
            self.lines.append(f"[codex {mtype}] {compact_json({k: v for k, v in msg.items() if k != 'type'})[:1000]}")
            self.lines.append("")
        else:
            self.lines.append(f"[codex {mtype}] {compact_json(msg)[:2000]}")
            self.lines.append("")
        return True

    def _codex_item(self, etype: str, item: dict) -> bool:
        if etype != "item.completed":
            return True
        itype = item.get("item_type") or item.get("type")
        if itype in ("assistant_message", "agent_message", "reasoning"):
            self.lines.append("Assistant:" if itype != "reasoning" else "Assistant [reasoning]:")
            self.lines.append(indent_block(str(item.get("text") or item.get("message") or "")))
            self.lines.append("")
        elif itype == "command_execution":
            self.lines.append("  Tool call — shell")
            self.lines.append(indent_block(f"$ {item.get('command', '')}", indent="    "))
            self.lines.append(f"  Tool result — shell (exit {item.get('exit_code')})")
            self.lines.append(indent_block(str(item.get("aggregated_output") or ""), indent="    "))
            self.lines.append("")
        else:
            self.lines.append(f"[codex item {itype}] {compact_json(item)[:2000]}")
            self.lines.append("")
        return True

    def render(self) -> str:
        return "\n".join(line.rstrip() for line in self.lines).rstrip() + "\n"


def transcript_files(session_dir: Path) -> Iterable[Path]:
    initial = session_dir / "agent_initial.jsonl"
    if initial.is_file():
        yield initial

    def continue_key(path: Path) -> int:
        match = re.search(r"agent_continue_(\d+)\.jsonl$", path.name)
        return int(match.group(1)) if match else 0

    for path in sorted(session_dir.glob("agent_continue_*.jsonl"), key=continue_key):
        yield path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--session-dir", type=Path, default=None,
                        help="Session run directory whose agent transcripts should be rendered")
    parser.add_argument("--input", type=Path, default=None,
                        help="Render a single stream-JSONL transcript file instead of a session")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    if (args.session_dir is None) == (args.input is None):
        parser.error("pass exactly one of --session-dir or --input")

    formatter = TraceFormatter()
    if args.input is not None:
        with args.input.open("r", encoding="utf-8", errors="replace") as stream:
            for raw in stream:
                formatter.process_line(raw)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(formatter.render(), encoding="utf-8")
        return

    session_dir = args.session_dir.resolve()
    found = False
    for path in transcript_files(session_dir):
        found = True
        formatter.add_section(path.name)
        with path.open("r", encoding="utf-8", errors="replace") as stream:
            for raw in stream:
                formatter.process_line(raw)

    custom_log = session_dir / "agent_custom_command.log"
    if custom_log.is_file():
        found = True
        formatter.add_section(custom_log.name)
        formatter.add_raw_text(custom_log.read_text(encoding="utf-8", errors="replace"))

    if not found:
        raise SystemExit(f"no agent transcripts found in {session_dir}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(formatter.render(), encoding="utf-8")
    print(f"wrote trace to {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
