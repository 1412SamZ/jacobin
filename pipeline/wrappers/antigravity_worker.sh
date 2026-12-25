#!/usr/bin/env bash
set -euo pipefail

# Default Worker wrapper: prefers Antigravity CLI (`agy`), falls back to Gemini CLI (`gemini`).
# Reads untrusted Issue data strictly from JACOBIN_* environment variables.
: "${JACOBIN_WORKTREE:?missing JACOBIN_WORKTREE}"
: "${JACOBIN_ROLE_CARD:?missing JACOBIN_ROLE_CARD}"
: "${JACOBIN_ISSUE_TITLE:?missing JACOBIN_ISSUE_TITLE}"

BODY="${JACOBIN_ISSUE_BODY:-}"
if [[ -n "${JACOBIN_ISSUE_BODY_FILE:-}" && -f "$JACOBIN_ISSUE_BODY_FILE" ]]; then
  BODY="$(cat "$JACOBIN_ISSUE_BODY_FILE")"
fi
FEEDBACK="${JACOBIN_REVIEW_FEEDBACK:-none}"
if [[ -n "${JACOBIN_REVIEW_FEEDBACK_FILE:-}" && -f "$JACOBIN_REVIEW_FEEDBACK_FILE" ]]; then
  FEEDBACK="$(cat "$JACOBIN_REVIEW_FEEDBACK_FILE")"
fi

build_prompt() {
  cat "$JACOBIN_ROLE_CARD"
  printf '\n\n## Issue\nTitle: %s\nBody:\n%s\n\n## Previous Review Feedback (round %s)\n%s\n' \
    "$JACOBIN_ISSUE_TITLE" "$BODY" "${JACOBIN_ROUND:-1}" "${FEEDBACK:-none}"
}

cd "$JACOBIN_WORKTREE"
if command -v agy >/dev/null 2>&1; then
  exec agy -p "$(build_prompt)"
elif command -v gemini >/dev/null 2>&1; then
  build_prompt | exec gemini --approval-mode auto_edit -p "Apply the minimal change requested on stdin inside this worktree."
else
  echo "SKIP: neither 'agy' nor 'gemini' CLI is installed." >&2
  exit 1
fi
