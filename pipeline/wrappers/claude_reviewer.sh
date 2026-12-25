#!/usr/bin/env bash
set -euo pipefail

# Template Reviewer wrapper for pipeline/orchestrator.py (Claude CLI).
# Must run on a different model/vendor than the Worker.
# Blind review: sees ONLY role card, Issue, git diff, and G1 gate output.
: "${JACOBIN_ROLE_CARD:?missing JACOBIN_ROLE_CARD}"
: "${JACOBIN_ISSUE_TITLE:?missing JACOBIN_ISSUE_TITLE}"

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

PROMPT="$(cat "$JACOBIN_ROLE_CARD")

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
