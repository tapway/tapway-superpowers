#!/usr/bin/env python3
"""Normalise tool-call payloads from Claude Code, Codex and Hermes (B1).

Claude nests the arguments under ``tool_input``. Hermes' ``pre_tool_call``
sends ``{"tool_name": ..., "args": {...}}``. Codex sends a flatter shape. Every
gate reads one shape after this runs, so a payload change in one harness cannot
silently disable the gate in another.
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any

FLAT_KEYS = ("file_path", "path", "content", "new_string", "command")
NESTED_KEYS = ("tool_input", "args", "toolArgs", "input", "arguments")


def normalize(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"tool_name": "", "tool_input": {}}

    tool = ""
    for key in ("tool_name", "toolName", "tool", "name"):
        if isinstance(raw.get(key), str) and raw[key]:
            tool = raw[key]
            break

    tool_input: dict[str, Any] = {}
    for key in NESTED_KEYS:
        value = raw.get(key)
        if isinstance(value, dict):
            tool_input = dict(value)
            break

    for key in FLAT_KEYS:
        if key in raw and key not in tool_input:
            tool_input[key] = raw[key]

    merged = dict(raw)
    merged["tool_name"] = tool
    merged["tool_input"] = tool_input
    return merged


# Loose on purpose: skip a commit hook only when the command has no `commit`
# word at all. A false match just runs the hook; a missed `git -p commit`
# would skip the secret scan.
COMMIT_WORD = re.compile(r"\bcommit\b")


def is_git_commit(command: str) -> bool:
    return bool(COMMIT_WORD.search(command or ""))


def commit_gate() -> int:
    """Exit 0 when the commit hooks should run, 1 to skip (#122).

    Runs (fails closed) when the payload has no command we can read.
    """
    try:
        command = normalize(json.load(sys.stdin))["tool_input"].get("command")
    except Exception:  # anything unreadable: run the hook
        return 0
    if not isinstance(command, str) or not command:
        return 0
    return 0 if is_git_commit(command) else 1


def main() -> int:
    if sys.argv[1:] == ["--is-git-commit"]:
        return commit_gate()
    try:
        raw = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raw = {}
    json.dump(normalize(raw), sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())