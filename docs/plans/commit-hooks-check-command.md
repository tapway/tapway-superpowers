---
issue: 122
title: Commit hooks run only on a real git commit
---

## Plan: Commit hooks run only on a real git commit

**Goal:** stop the secret scan, quality gate, dependency audit and post-commit release note from running on commands that are not commits, without letting any real commit skip them.

**Why:** the hooks relied on `"if": "Bash(git commit:*)"`. Claude Code documents that filter as best-effort: it still runs the hook when the command has `$(...)`, backticks or `$VAR`, or cannot be split.

**Tasks:**
1. Shared check in `hooks/lib/hook_payload.py` and `.sh`: skip only when the command has no `commit` word. Unreadable payload or missing helper runs the hook.
2. Call it first in the four hooks.
3. Gate and audit write to stderr so the agent sees the failing check.
4. Secret scan checks added lines only, with diff flags that attributes, colour or an external diff tool cannot change.
5. Dependency audit runs only when a lockfile is staged (first step of #116).
6. `tests/test_commit_hooks.py`, run in `skills-tests.yml`.
