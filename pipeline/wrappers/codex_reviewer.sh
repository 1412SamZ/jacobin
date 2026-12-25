#!/usr/bin/env bash
set -euo pipefail

# Blind cross-model Reviewer wrapper for pipeline/orchestrator.py (Codex CLI).
# Must run on a different model/vendor than the author/worker.
# Reads ONLY role/skill card, Issue/PR title & body, G1 output, and git diff.
if ! command -v codex >/dev/null 2>&1; then
  echo "SKIP: 'codex' CLI is not installed." >&2
  exit 1
fi
: "${JACOBIN_ISSUE_TITLE:?missing JACOBIN_ISSUE_TITLE}"

CARD_TEXT="First line MUST be exactly APPROVE or REQUEST_CHANGES."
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

OUT_FILE="$(mktemp)"
trap 'rm -f "$OUT_FILE"' EXIT

{
  printf '%s\n\n' "$CARD_TEXT"
  cat <<'EOF'
## Blind Review Verdict Contract
- Your VERY FIRST non-empty line MUST be strictly `APPROVE` or `REQUEST_CHANGES` (no markdown, no preamble).
- Follow with at most 5 bullets: `severity | file:line | issue | counterexample | minimal fix`.
- Optionally append one final line when a clear defect pattern exists: `gap=<short-kebab-slug> | owner=business|skill|unclear`.
- Base findings strictly on the diff, title/body, and G1 output below. Do NOT modify files.

EOF
  printf '## Change / Issue\nTitle: %s\nBody:\n%s\n\n' "$JACOBIN_ISSUE_TITLE" "$BODY"
  printf '## G1 Gate Output\n%s\n\n' "${G1_OUT:-none}"
  printf '## Git Diff\n%s\n' "$DIFF_TEXT"
} | codex exec --ephemeral --color never -s read-only -o "$OUT_FILE" - >/dev/null 2>&1

cat "$OUT_FILE"
