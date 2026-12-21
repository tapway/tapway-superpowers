#!/bin/bash
# Post-commit release note generator
# Parses conventional commit messages and appends to CHANGELOG.unreleased.md

# Run only after a real `git commit`: the hooks.json `if` filter alone also let
# other commands through and re-appended the last commit (#122).
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
# shellcheck source=../lib/hook_payload.sh
# A missing helper leaves the hook running (fails closed).
. "$ROOT/hooks/lib/hook_payload.sh" 2>/dev/null && ! payload_is_git_commit && exit 0

COMMIT_MSG=$(git log -1 --format=%B 2>/dev/null)
SHORT_HASH=$(git log -1 --format=%h 2>/dev/null)
COMMIT_DATE=$(git log -1 --format=%ad --date=short 2>/dev/null)

if [[ -z "$COMMIT_MSG" ]]; then
  exit 0
fi

# Parse conventional commit format: type(scope): message or type: message
# Also handle breaking change: type(scope)!: message or type!: message
if [[ "$COMMIT_MSG" =~ ^([a-zA-Z]+)(\([a-zA-Z0-9._-]+\))?(!)?:[[:space:]]+(.*) ]]; then
  TYPE="${BASH_REMATCH[1]}"
  SCOPE="${BASH_REMATCH[2]}"
  BREAKING="${BASH_REMATCH[3]}"
  DESCRIPTION="${BASH_REMATCH[4]}"
else
  # Not a conventional commit — exit silently
  exit 0
fi

CHANGELOG="CHANGELOG.unreleased.md"

if [[ ! -f "$CHANGELOG" ]]; then
  echo "## Unreleased" > "$CHANGELOG"
  echo "" >> "$CHANGELOG"
fi

CHANGELOG_LINE="- **${TYPE}${SCOPE}${BREAKING}:** ${DESCRIPTION} (${COMMIT_DATE}, ${SHORT_HASH})"
echo "${CHANGELOG_LINE}" >> "$CHANGELOG"

exit 0