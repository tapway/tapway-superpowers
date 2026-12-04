---
name: repo-docs
description: >-
  Generate standardized technical documentation for any repository. Use this skill
  whenever a user says "document this repo", "write architecture docs", "generate
  db schema", "create workflow diagrams", "document this project", "write deployment
  steps", or any variation of producing technical docs for a codebase. Always use
  this skill before writing any documentation file for a project — it defines
  Tapway's standard format.
version: 1.2.0
author: Tapway (ported to Hermes by limcheehow)
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [documentation, docs, architecture, onboarding]
    related_skills: [writing-plans, brainstorming]
---

# Repo Docs Skill (Hermes port)

Generate a standardized `docs/` folder for any repository. Every repo at Tapway must have these documents before it is considered "production-ready" or handed off.

> **Hermes note:** In Hermes, delegate the repo reading to `delegate_task` (a leaf worker) or do the read yourself with `search_files` / `read_file`, then write the doc files with `write_file`. All diagrams use **Mermaid** syntax (renders natively in GitHub, Notion, and most markdown viewers).

## Incremental mode — coding-task completion and PRs

Use incremental mode when called from verification, PR, or autoship. Review
the final task diff (including staged, unstaged, and new task files); for a PR,
review the whole diff against its intended base. Check public behavior and
interfaces, schema, workflows, configuration, deployment, and operator guidance.
Read and update only the affected sections. Use the generation steps below for
an explicit full-docs request or missing applicable baseline docs, not routine edits.

Return exactly one plain PR-body line for coding changes: `Docs: updated —
docs/WORKFLOWS.md` (actual added/modified maintained docs, comma-separated), or
`Docs: no impact — <specific reason why existing docs remain accurate>`.
Planning artifacts, deleted docs, and unrelated edits are not evidence. Reuse a
prior result only if the reviewed code and docs diff still matches the task or PR.
Do not fabricate a no-impact result if the diff has not been reviewed.

CI also asks for a specific document when a change looks like one of these:

| Change | Document | If missing |
|---|---|---|
| Schema (migrations, SQL, ORM models). Only repos with storage | `docs/DB_SCHEMA.md` | fails |
| Deployment (Dockerfile, Compose, `deploy/`, `.env` examples) | `docs/DEPLOYMENT.md` | fails |
| Architecture (new module, dependencies, services) | `docs/ARCHITECTURE.md` | warns |
| Workflows (API routes, workers, jobs, adapters) | `docs/WORKFLOWS.md` | warns |

If that document really is still accurate, add one extra line per kind:
`Docs: no impact (schema) — <specific reason>`.

## Step 0 — Pick the Version to Document

Do this before reading any code. Docs that mix released and unreleased code are wrong.

1. `git fetch` (with tags) and confirm it worked.
2. Use the release, tag or branch the user names. If they name none, use the
   latest release (the production branch or tag), not an integration branch
   such as `staging`. If it is unclear which one is released, ask.
3. Read the source from that ref, for example in a detached worktree. The branch
   that will carry the docs may be ahead of it; do not read code from there.
4. Put one line under each document title:
   `Documented from <branch or tag> at <short sha>.`
5. Older docs and manuals are hints only. Check every claim against the ref, and
   check that each feature you describe exists in it.

---

## Step 0b — Understand the Repo First
Before writing anything, do a thorough read of the codebase:

```bash
# Get the top-level layout
find . -maxdepth 3 \
  -not -path '*/node_modules/*' -not -path '*/.git/*' \
  -not -path '*/dist/*' -not -path '*/__pycache__/*' \
  -not -path '*/venv/*' -not -path '*/.venv/*' | sort

# Read key config and entry points
cat package.json 2>/dev/null || cat pyproject.toml 2>/dev/null || \
  cat requirements.txt 2>/dev/null || cat go.mod 2>/dev/null || true
cat docker-compose.yml 2>/dev/null || cat Dockerfile 2>/dev/null || true
# Note presence of a sample env template only — do not dump secret-bearing files
ls .env.example .env.sample 2>/dev/null || true
```

Read all major source files to understand:
- What the service/app does
- Its external dependencies (databases, queues, APIs, cloud services)
- Data models and schemas
- Entry points and main flows
- How it is deployed

## Diagram Rules

A diagram that parses can still be unreadable. GitHub shrinks a wide diagram to
the page column, and the text shrinks with it. Every diagram must follow these:

- **One question per diagram.** Split rather than add. Several small diagrams
  beat one complete one.
- **Flowcharts:** at most 10 nodes and 12 edges. Prefer `flowchart TB`. A node
  label is a short name, at most about 25 characters: no file paths, no lists.
  An edge label is the protocol or verb, at most about 3 words. Put key
  patterns, topics, ports and paths in a table under the diagram.
- **System diagram:** if the system has more than about 8 dependencies, draw one
  diagram per view (who calls the service; what the service calls; the data path).
- **Sequence diagrams:** at most 5 participants and 12 messages, no nested
  `alt`. Message text at most about 35 characters. Draw the happy path; describe
  errors in a table below, or give an important error flow its own diagram.
  Merge participants that only pass calls through.
- **ER diagrams:** at most 6 entities, showing only primary and foreign keys.
  Split by domain. All other columns belong in the table definitions.
- **Give words room.** Start every sequence diagram with this line, so message
  text sits between lifelines instead of under them:
  `%%{init: {"sequence": {"messageAlign": "left", "width": 120, "actorMargin": 100, "messageMargin": 45}}}%%`
  and every ER diagram with this one, so relationship symbols and labels stay
  clear of the boxes:
  `%%{init: {"htmlLabels": false, "er": {"nodeSpacing": 90, "rankSpacing": 110}}}%%`
- **Detail goes in text.** Anything cut from a diagram goes in the prose or a
  table next to it, so nothing is lost.

Check the result, do not guess. This renders every block and fails any whose
on-screen text would be under 12 px, or whose
message text a lifeline runs through (`<skill-dir>` is the folder of this file):

```bash
uv run --with playwright python <skill-dir>/scripts/check_diagrams.py docs/*.md --png /tmp/diagrams
```

Then open the PNG files and look for crossing lines, labels on top of each other
and long edges; fix by reordering, grouping or splitting. If the script cannot
run here, say so and say the diagrams were not checked for readability.

---

## Step 1 — Create the `docs/` Folder
```bash
mkdir -p docs
```

Generate the following files.

### 1. `docs/ARCHITECTURE.md`
**Purpose:** High-level system design. Anyone joining the project must understand the full picture from this file alone.

Required sections: Overview (2–4 sentences); System Diagram (Mermaid `flowchart TB`, one per view, following the Diagram Rules, arrows labeled by protocol); Component Breakdown (one paragraph per major component); Data Flow (numbered steps for the primary use case); Key Design Decisions (non-obvious choices + reasons); External Dependencies table (Dependency / Type / Purpose / Notes).

### 2. `docs/DB_SCHEMA.md`
**Only generate if the service has a database, ORM models, or persistent storage.** Skip entirely if stateless.

Required sections: Storage Technology; Entity Relationship Diagrams (Mermaid `erDiagram`, keys only, split by domain); Table/Collection Definitions (per table: field, type, key, description); Access patterns (DynamoDB); Data Retention & Cleanup.

### 3. `docs/WORKFLOWS.md`
**Purpose:** Describe every significant runtime flow as a sequence diagram. Most important file for debugging and onboarding.

One section per major workflow (minimum: primary happy path + one error/retry path). Each: Trigger, Actor, Mermaid `sequenceDiagram`, step-by-step prose, Edge Cases / Failure Modes.

### 4. `docs/DEPLOYMENT.md`
Required sections: Environment Overview table; Prerequisites (tools, credentials, env vars, min versions); Environment Variables table; Build (actual commands); Deploy steps (edge/cloud); Health Check & Verification; Rollback; Common Issues table.

### 5. `docs/README.md` (optional but recommended)
If the repo root README is missing or outdated, generate a concise one linking the docs above.

## Step 2 — Quality Checklist
- [ ] Each document names the ref and commit it was written from, and describes nothing that is not in it
- [ ] The diagram check passes and you have looked at the rendered images
- [ ] Every Mermaid diagram is syntactically valid (no unclosed blocks)
- [ ] All external services mentioned in the code appear in ARCHITECTURE.md
- [ ] DB_SCHEMA.md was skipped if the service has no persistent storage
- [ ] WORKFLOWS.md covers at least the primary happy path AND one error path
- [ ] DEPLOYMENT.md has actual commands (not placeholders like `<command here>`)
- [ ] No section says "TODO" or is left blank

## Step 3 — Commit
Suggest this commit message after generating:
```
docs: add standardized architecture, workflow, and deployment docs

Generated via repo-docs skill. Covers:
- ARCHITECTURE.md — system diagram + component breakdown
- DB_SCHEMA.md — entity diagram + table definitions (if applicable)
- WORKFLOWS.md — sequence diagrams for all major flows
- DEPLOYMENT.md — build/deploy steps
```

## Notes for the Agent
- If the codebase is large, read the most important files first (entry points, models, config) and do not exhaustively read every file before starting.
- If something is genuinely unclear, note it as `<!-- TODO: verify -->` in the doc rather than inventing something incorrect.
- Mermaid diagrams must be inside fenced code blocks labeled `mermaid`.
- Do not generate placeholder content. Every field must reflect the actual code.
