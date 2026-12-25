#!/usr/bin/env bash
set -euo pipefail

# Optional blind Reviewer wrapper (Claude CLI). Skipped cleanly if `claude` is not installed.
if ! command -v claude >/dev/null 2>&1; then
  echo "SKIP: 'claude' CLI is not installed." >&2
  exit 1
fi

: "${JACOBIN_ISSUE_TITLE:?missing JACOBIN_ISSUE_TITLE}"

CARD_TEXT="First line MUST be strictly APPROVE or REQUEST_CHANGES."
if [[ -n "${JACOBIN_ROLE_CARD:-}" && -f "$JACOBIN_ROLE_CARD" ]]; then
  CARD_TEXT="$(cat "$JACOBIN_ROLE_CARD")"
fi

BODY="${JACOBIN_ISSUE_BODY:-}"
if [[ -n "${JACOBIN_ISSUE_BODY_FILE:-}" && -f "$JACOBIN_ISSUE_BODY_FILE" ]]; then
  BODY="$(cat "$JACOBIN_ISSUE_BODY_FILE")"
fi
G1_OUT="${JACOBIN_G1_OUTPUT:-none}"
if [[ -n "${JACOBIN_G1_FILE:-}" && -f "$JACOBIN_G1_FILE" ]]; then
  G1_OUT="$(cat "$JACOBIN_G1_FILE")"
fi
DIFF_TEXT="${JACOBIN_DIFF:-}"
if [[ -n "${JACOBIN_DIFF_FILE:-}" && -f "$JACOBIN_DIFF_FILE" ]]; then
  DIFF_TEXT="$(cat "$JACOBIN_DIFF_FILE")"
fi

PROMPT="${CARD_TEXT}

## Blind Review Verdict Contract
- First non-empty line MUST be strictly APPROVE or REQUEST_CHANGES.
- Follow with at most 5 bullets: severity | file:line | issue | counterexample | minimal fix.
- Optionally append one final line when a clear defect pattern exists: gap=<short-kebab-slug> | owner=business|skill|unclear.

## Issue
Title: $JACOBIN_ISSUE_TITLE
Body:
$BODY

## G1 Gate Output
${G1_OUT:-none}

## Git Diff
$DIFF_TEXT
"

exec claude -p "$PROMPT"
