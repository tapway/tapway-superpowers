#!/bin/bash
# Pre-commit secrets scanner — blocks commits containing secrets

# Run only for a real `git commit`: the hooks.json `if` filter alone also let
# other commands through (#122).
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
# shellcheck source=../lib/hook_payload.sh
# A missing helper leaves the hook running (fails closed).
. "$ROOT/hooks/lib/hook_payload.sh" 2>/dev/null && ! payload_is_git_commit && exit 0

SECRETS_PATTERNS=(
  "sk-[a-zA-Z0-9]{32,}"          # OpenAI keys
  "AKIA[0-9A-Z]{16}"             # AWS access keys
  "ghp_[a-zA-Z0-9]{36}"         # GitHub tokens
  "password\s*=\s*['\"][^'\"]+['\"]"  # Hardcoded passwords
  "secret\s*=\s*['\"][^'\"]{8,}['\"]" # Hardcoded secrets
  "api_key\s*=\s*['\"][^'\"]{8,}['\"]" # API keys
)

STAGED=$(git diff --cached --name-only)

for FILE in $STAGED; do
  for PATTERN in "${SECRETS_PATTERNS[@]}"; do
    if git diff --cached --no-color --no-ext-diff --no-textconv --text -U0 -- "$FILE" 2>/dev/null | grep '^+' | grep -v '^+++ ' | grep -qiE "$PATTERN"; then
      echo "❌ BLOCKED: Possible secret detected in $FILE (pattern: $PATTERN)" >&2
      echo "   Use environment variables instead. See .env.example" >&2
      exit 2
    fi
  done
done

echo "✅ No secrets detected in staged files."
exit 0