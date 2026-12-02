# /release — Bump this plugin's version and prepare its release

Bumps the version of **this plugin** in `plugin.json` and `marketplace.json`, adds a `## [X.Y.Z]` section to `CHANGELOG.md`, and — only after you have filled that section in — commits it. It does not read pull requests and it does not make release notes for a product repo: those come from `scripts/release_notes.py`, run by the release workflow (`release.yml`) on every merge.

## Usage
```
/release patch     # 1.0.0 → 1.0.1
/release minor     # 1.0.0 → 1.1.0
/release major     # 1.0.0 → 2.0.0
/release commit    # after the changelog section is filled in
```

## What it does
1. **`prepare`** reads the version from `.claude-plugin/plugin.json`, bumps it, writes it to both manifests and adds a new `## [X.Y.Z] — YYYY-MM-DD` section to `CHANGELOG.md` with a placeholder line. **It makes no commit and no push.**
2. You write what changed under that section (or ask the agent to draft it from the merged PRs and read it before it is kept).
3. **`commit`** refuses while the placeholder is still there. Once it is gone it commits the three files and nothing else, with `chore: bump version to X.Y.Z`. It pushes only when you ask (`--push`), and only the **current branch**, never a hard-coded one.
4. It prints the tag and release commands to run locally.

> **Note:** the tag itself must be pushed from a local machine — the Claude Code web environment cannot push git tags.

## Implementation

All the logic lives in `scripts/bump_release.py` (tested in `tests/test_bump_release.py`).

```bash
set -e
KIND="${1:-}"

case "$KIND" in
  patch|minor|major)
    python3 scripts/bump_release.py prepare "$KIND"
    echo ""
    echo "Fill in the new section of CHANGELOG.md, then run: /release commit"
    ;;
  commit)
    # Refuses (exit 1) while the changelog still has the placeholder. Add --push only if the user asked for it.
    python3 scripts/bump_release.py commit
    ;;
  *)
    echo "ERROR: argument must be one of: patch, minor, major, commit" >&2
    exit 1
    ;;
esac
```

Other subcommands, for reference:

```bash
python3 scripts/bump_release.py check                      # exit 1 while the placeholder is there
python3 scripts/bump_release.py notes --version 1.2.3      # that version's section, for `gh release create --notes-file`
```
