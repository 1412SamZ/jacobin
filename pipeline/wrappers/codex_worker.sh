#!/usr/bin/env bash
set -euo pipefail

# Template Worker wrapper for pipeline/orchestrator.py (Codex CLI).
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

PROMPT="$(cat "$JACOBIN_ROLE_CARD")

## Issue
Title: $JACOBIN_ISSUE_TITLE
Body:
$BODY

## Previous Review Feedback (round ${JACOBIN_ROUND:-1})
${FEEDBACK:-none}
"

exec codex exec --cd "$JACOBIN_WORKTREE" "$PROMPT"
