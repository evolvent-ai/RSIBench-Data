#!/usr/bin/env python3
"""Validate the Tinker SFT messages JSONL artifact produced by a data agent."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


VALID_ROLES = {"system", "user", "assistant", "tool"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="Path to Tinker messages JSONL.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    path = Path(args.path)
    count, errors = validate_messages_jsonl(path)
    if errors:
        for error in errors:
            print(error)
        return 1
    print(json.dumps({"path": str(path), "records": count}, indent=2))
    return 0


def validate_messages_jsonl(path: Path) -> tuple[int, list[str]]:
    errors: list[str] = []
    if not path.exists():
        return 0, [f"{path}: file does not exist"]
    if path.stat().st_size == 0:
        return 0, [f"{path}: file is empty"]

    count = 0
    with path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            count += 1
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append(f"{path}:{line_no}: invalid JSON: {exc}")
                continue
            errors.extend(_record_errors(path, line_no, record))

    if count == 0:
        errors.append(f"{path}: no records found")
    return count, errors


def _record_errors(path: Path, line_no: int, record: Any) -> list[str]:
    prefix = f"{path}:{line_no}"
    errors: list[str] = []
    if not isinstance(record, dict):
        return [f"{prefix}: record must be an object"]

    messages = record.get("messages")
    if not isinstance(messages, list) or not messages:
        return [f"{prefix}: messages must be a non-empty list"]

    has_user = False
    has_trainable_assistant = False
    for index, message in enumerate(messages):
        msg_prefix = f"{prefix}:messages[{index}]"
        if not isinstance(message, dict):
            errors.append(f"{msg_prefix}: message must be an object")
            continue
        role = message.get("role")
        content = message.get("content")
        if role not in VALID_ROLES:
            errors.append(f"{msg_prefix}: role must be one of {sorted(VALID_ROLES)}")
        if not isinstance(content, str) or not content.strip():
            errors.append(f"{msg_prefix}: content must be a non-empty string")
        if "loss" in message and not isinstance(message.get("loss"), bool):
            errors.append(f"{msg_prefix}: optional loss must be true or false")
        has_user = has_user or role == "user"
        has_trainable_assistant = has_trainable_assistant or (
            role == "assistant" and message.get("loss", True) is not False
        )

    if not has_user:
        errors.append(f"{prefix}: at least one user message is required")
    if not has_trainable_assistant:
        errors.append(f"{prefix}: at least one trainable assistant message is required")
    return errors
