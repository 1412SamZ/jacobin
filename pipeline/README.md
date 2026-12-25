# Jacobin Deterministic Pipeline (v0.1)

This optional control plane applies "deterministic script orchestration + independent cross-model blind review + thin role cards" directly to the `jacobin` Skill repository itself.

## Issue Intake Policy

- **Default (matching the reference pipeline)**: The repository owner creates GitHub Issues directly (screenshots + natural language), and `orchestrator.py enqueue-gh <number>` reads them read-only via `gh`.
- **Optional helper**: `pipeline/report_issue.py` drafts a redacted Issue from observed friction (`--dry-run` by default). It never calls GitHub unless `--submit` is passed explicitly; do not wire `--submit` silently against public repositories.

## Flow

`enqueue` / `enqueue-gh` (SQLite dedup + `WIP <= 2`)
→ `git worktree` isolated branch (`auto/<issue_key>`)
→ Worker (`cards/worker.md`, 15 lines)
→ `G1` (`scripts/check_skills.py`: frontmatter, links, Python compile, guardrails, byte budget, card limit, golden schema)
→ cross-model Reviewer (`cards/reviewer.md`, 15 lines; skips same model as Worker, fallback chain, receives Issue + `git diff` + `JACOBIN_G1_OUTPUT`, requires `file:line` + counterexample)
→ `REQUEST_CHANGES` retries at most 2 times (round 3 blocks)
→ optional `G2` (`--g2-cmd`; defaults to `needs_measurement`)
→ local outbox (`.patch` + `pr-body.md`; no auto-push, human merge required).

## Usage

```bash
# 1. Check G1 gate directly
python3 -B scripts/check_skills.py

# 2. Optionally draft a redacted Issue (dry-run by default)
python3 -B pipeline/report_issue.py \
  --title "Add 0->1 Fast Path" \
  --skill jacobin \
  --gap "Repeated contract rewrites delayed prototype work" \
  --evidence "4 draft revisions before implementation" \
  --counterexample "Solo reversible prototype hit multi-section ceremony"

# 3. Enqueue a user-created GitHub Issue (read-only gh call) or manual task
python3 -B pipeline/orchestrator.py --state-dir ~/.jacobin-pipeline enqueue-gh 12
python3 -B pipeline/orchestrator.py --state-dir ~/.jacobin-pipeline enqueue iss-12 --title "Clarify Fast Path"

# 4. Default combo: Antigravity worker (`agy`, falling back to `gemini`) + Codex reviewer
# Optional reviewers in pipeline/default-reviewers.json (claude / kimi / glm / deepseek)
# auto-skip cleanly whenever their CLI binary or API key is absent.
python3 -B pipeline/orchestrator.py --state-dir ~/.jacobin-pipeline \
  --events-jsonl ~/.jacobin-pipeline/events.jsonl \
  run gh-12 --repo . --worktree-root /tmp/jacobin-worktrees \
  --worker-model antigravity --worker-cmd-json '["pipeline/wrappers/antigravity_worker.sh"]' \
  --reviewers-json "$(cat pipeline/default-reviewers.json)"

# 5. Run on ANY business repo using a custom Skill/pack as the reviewer card
python3 -B pipeline/orchestrator.py --state-dir ~/.jacobin-pipeline \
  run app-1 --repo /path/to/app-repo --worktree-root /tmp/app-worktrees \
  --worker-model gemini --worker-cmd-json '["/path/to/worker.sh"]' \
  --reviewer-card /path/to/jacobin/packs/connectivity/jacobin-connectivity-review/SKILL.md \
  --g1-cmd-json '["./scripts/check.sh"]' \
  --reviewers-json '[{"name":"codex-rv","model":"codex","cmd":["/path/to/jacobin/pipeline/wrappers/codex_reviewer.sh"]}]'

# 6. Standalone blind review of an existing branch / PR diff (no Worker step)
python3 -B pipeline/orchestrator.py --state-dir ~/.jacobin-pipeline \
  review-diff --repo /path/to/app-repo --base-ref origin/main \
  --title "Review PR #2" --author-model gemini \
  --reviewer-card /path/to/jacobin/pipeline/cards/reviewer.md \
  --g1-output-file /tmp/g1.txt \
  --reviewers-json '[{"name":"codex-rv","model":"codex","cmd":["/path/to/jacobin/pipeline/wrappers/codex_reviewer.sh"]}]'

# 7. Opt-in multi-worker batch run (defaults to --max-workers 1; each task gets its own git worktree)
python3 -B pipeline/orchestrator.py --state-dir ~/.jacobin-pipeline \
  run-batch iss-1 iss-2 --max-workers 2 --repo /path/to/app-repo --worktree-root /tmp/app-worktrees \
  --worker-model gemini --worker-cmd-json '["/path/to/worker.sh"]' \
  --reviewers-json '[{"name":"codex-rv","model":"codex","cmd":["/path/to/jacobin/pipeline/wrappers/codex_reviewer.sh"]}]'

# 8. Poll labeled open GitHub Issues (dry-run by default; add --execute --open-draft-pr for scheduled Draft PRs, NEVER auto-merges)
python3 -B pipeline/orchestrator.py --state-dir ~/.jacobin-pipeline \
  poll-gh --repo /path/to/app-repo --worktree-root /tmp/app-worktrees --label auto

# 9. Deterministic threshold check before waking jacobin-methodology (0 AI cost below threshold)
# --sync-pr-states polls open Draft PRs read-only: merged=positive, closed=negative, open=ignored
python3 -B pipeline/orchestrator.py --state-dir ~/.jacobin-pipeline \
  retro-check --sync-pr-states --min-gap-count 3 --min-batch-size 5
```

## Notes

- Wrapper scripts (`pipeline/wrappers/`) read `JACOBIN_ISSUE_TITLE`, `JACOBIN_ISSUE_BODY`, `JACOBIN_WORKTREE`, `JACOBIN_ROLE_CARD`, `JACOBIN_ROUND`, `JACOBIN_REVIEW_FEEDBACK`, `JACOBIN_DIFF`, `JACOBIN_G1_OUTPUT`, and optional `JACOBIN_USAGE_FILE` from the environment (so untrusted Issue text is never shell-interpolated).
- **Honest cost tracking**: `wall_ms` is measured deterministically around Worker/Reviewer subprocesses; `tokens_in`/`tokens_out` are recorded only when a wrapper writes real provider usage (`api_usage`/`cli_json`) to `JACOBIN_USAGE_FILE`, otherwise left `NULL` (`unknown`).
- **Semantic `gap` & ownership**: Reviewers may append `gap=<short-kebab-slug> | owner=business|skill|unclear`. `retro-check` clusters strictly by `(gap, owner)` across finalized evidence (`merged`, `closed`, `blocked`), ignores `open` PRs, rechecks `closed` PRs for reopen/merge, and emits a redacted snapshot only when thresholds are met (pass `--ack-snapshot <snap.json>` after handing that exact snapshot to `jacobin-methodology`, or `--mark-reviewed` to acknowledge inline).
- `pipeline.sqlite3` is the single state machine for queue, dedup, retries, `events.jsonl`, PR state, and retro checkpoints (legacy manual `record_event.py` / event schemas were removed).
- `codex_reviewer.sh` is verified live via `review-diff`; `antigravity_worker.sh`, `codex_worker.sh`, `claude_reviewer.sh`, `kimi/glm/deepseek` API wrappers, and `G2` behavioral evaluation remain `needs_measurement`.
- Optional OpenAI-compatible reviewers read `KIMI_API_KEY`/`MOONSHOT_API_KEY`, `GLM_API_KEY`/`ZHIPU_API_KEY`, or `DEEPSEEK_API_KEY` from the environment and exit `1` cleanly when unset so `orchestrator.py` skips them automatically.
