---
issue: 120
title: repo-docs - readable diagrams and a stated version
date: 2026-12-04
---

# repo-docs: readable diagrams and a stated version — Implementation Plan

Written after the change, to record it.

**Goal:** Docs made by `repo-docs` describe one named version and have diagrams a person can read.

**Problem:** The skill only checked that diagrams parse, and never said which version of the code to document.

**Out of scope:** A unit test for the checker; changing the other documentation skills.

## Branch 1: fix/repo-docs-readable-diagrams

### Task 1.1: Pick the version first

**Files:**
- Modify: `skills/repo-docs/SKILL.md` and its Codex and Hermes copies

**Acceptance:**
- [x] The skill picks a release or named ref before reading code and stamps it in each document

### Task 1.2: Readable diagrams

**Files:**
- Modify: `skills/repo-docs/SKILL.md` and its copies
- Create: `skills/repo-docs/scripts/check_diagrams.py` and its copies

**Acceptance:**
- [x] Limits and spacing settings are stated
- [x] The script fails diagrams that do not render, have on-screen text under 12 px, or have message text crossed by a lifeline
- [x] Hermes plugin mirror check and port tests pass
