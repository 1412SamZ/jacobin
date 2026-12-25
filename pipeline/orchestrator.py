#!/usr/bin/env python3
"""Minimal deterministic Master-Worker orchestrator for Jacobin Skill evolution.

Design:
- Python + SQLite owns queue, dedup, WIP cap, retry cap, worktrees, and gates.
- AI Worker / Reviewer run only via explicit argv commands with thin role cards.
- Default order: queued -> worktree -> patching -> gate_g1 -> cross_review
  -> gate_g2 -> draft_pr (local outbox only; never pushes or opens GitHub PRs).
- Separate from skills/jacobin/scripts/learning.py (which stores postflight
  task observations and the 3-task upgrade queue).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time

ISSUE_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
MAX_REVIEW_ROUNDS = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  issue_key TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  state TEXT NOT NULL,
  round INTEGER NOT NULL DEFAULT 0,
  worktree_path TEXT,
  branch TEXT,
  reviewer_used TEXT,
  g2_status TEXT NOT NULL DEFAULT 'needs_measurement',
  block_reason TEXT,
  patch_path TEXT,
  updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  issue_key TEXT NOT NULL,
  state TEXT NOT NULL,
  round INTEGER NOT NULL,
  detail TEXT NOT NULL
);
"""


def validate_issue_key(key: str) -> str:
    if not ISSUE_KEY_RE.match(key):
        raise ValueError(f"invalid issue_key: {key!r}")
    return key


def open_db(state_dir: Path) -> sqlite3.Connection:
    state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (state_dir.stat().st_mode & 0o077) != 0:
        os.chmod(state_dir, 0o700)
    db = sqlite3.connect(state_dir / "pipeline.sqlite3")
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def emit_event(
    db: sqlite3.Connection,
    issue_key: str,
    state: str,
    round_num: int,
    detail: str,
    events_jsonl: Path | None = None,
) -> None:
    now = time.time()
    safe_detail = detail.replace("\n", " ")[:240]
    db.execute(
        "INSERT INTO events(ts, issue_key, state, round, detail) VALUES(?,?,?,?,?)",
        (now, issue_key, state, round_num, safe_detail),
    )
    if events_jsonl is not None:
        events_jsonl.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "v": 1,
            "ts_ms": int(now * 1000),
            "source": "jacobin-pipeline",
            "issue_key": issue_key,
            "state": state,
            "round": round_num,
            "detail": safe_detail,
        }
        with events_jsonl.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def set_state(
    db: sqlite3.Connection,
    issue_key: str,
    state: str,
    *,
    events_jsonl: Path | None = None,
    detail: str = "",
    **cols,
) -> None:
    cols["state"] = state
    cols["updated_at"] = time.time()
    assignments = ", ".join(f"{k}=?" for k in cols)
    db.execute(f"UPDATE tasks SET {assignments} WHERE issue_key=?", (*cols.values(), issue_key))
    row = db.execute("SELECT round FROM tasks WHERE issue_key=?", (issue_key,)).fetchone()
    emit_event(db, issue_key, state, row["round"], detail or state, events_jsonl)
    db.commit()


def enqueue(
    db: sqlite3.Connection,
    issue_key: str,
    title: str,
    body: str,
    *,
    max_wip: int = 2,
    events_jsonl: Path | None = None,
) -> dict:
    validate_issue_key(issue_key)
    existing = db.execute("SELECT state FROM tasks WHERE issue_key=?", (issue_key,)).fetchone()
    if existing:
        return {"status": "duplicate", "issue_key": issue_key, "state": existing["state"]}
    active = db.execute(
        "SELECT count(*) FROM tasks WHERE state NOT IN ('draft_pr', 'blocked', 'human_merge')"
    ).fetchone()[0]
    if active >= max_wip:
        return {"status": "wip_limit", "active": active, "max_wip": max_wip}
    db.execute(
        "INSERT INTO tasks(issue_key, title, body, state, updated_at) VALUES(?,?,?,?,?)",
        (issue_key, title, body, "queued", time.time()),
    )
    emit_event(db, issue_key, "queued", 0, f"enqueued: {title[:80]}", events_jsonl)
    db.commit()
    return {"status": "queued", "issue_key": issue_key}


def enqueue_from_gh(
    db: sqlite3.Connection,
    issue_number: int,
    *,
    gh_repo: str | None = None,
    gh_bin: str = "gh",
    max_wip: int = 2,
    events_jsonl: Path | None = None,
) -> dict:
    """Read-only fetch of a user-created GitHub Issue via gh CLI."""
    if issue_number <= 0:
        raise ValueError(f"invalid issue_number: {issue_number}")
    argv = [gh_bin, "issue", "view", str(issue_number), "--json", "number,title,body"]
    if gh_repo:
        argv.extend(["--repo", gh_repo])
    res = subprocess.run(argv, text=True, capture_output=True, timeout=30)
    if res.returncode != 0:
        raise RuntimeError(f"gh issue view failed: {res.stderr.strip() or res.stdout.strip()}")
    payload = json.loads(res.stdout)
    key = f"gh-{int(payload['number'])}"
    return enqueue(
        db,
        key,
        str(payload.get("title", "")).strip() or key,
        str(payload.get("body", "")),
        max_wip=max_wip,
        events_jsonl=events_jsonl,
    )


def run_cmd(argv: list[str], cwd: Path, env_extra: dict[str, str] | None = None, timeout: int = 300) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    return subprocess.run(argv, cwd=cwd, env=env, text=True, capture_output=True, timeout=timeout)


def ensure_worktree(repo: Path, worktree_root: Path, issue_key: str, base_ref: str) -> tuple[Path, str]:
    wt = (worktree_root / issue_key).resolve()
    branch = f"auto/{issue_key}"
    if wt.exists():
        return wt, branch
    worktree_root.mkdir(parents=True, exist_ok=True)
    branch_exists = run_cmd(["git", "rev-parse", "--verify", f"refs/heads/{branch}"], cwd=repo).returncode == 0
    argv = (
        ["git", "worktree", "add", str(wt), branch]
        if branch_exists
        else ["git", "worktree", "add", "-b", branch, str(wt), base_ref]
    )
    res = run_cmd(argv, cwd=repo)
    if res.returncode != 0:
        raise RuntimeError(f"git worktree add failed: {res.stderr.strip()}")
    return wt, branch


def capture_worktree_diff(wt: Path, base_ref: str) -> str:
    """Capture tracked edits AND newly created non-ignored files without staging contents."""
    untracked = run_cmd(["git", "ls-files", "--others", "--exclude-standard", "-z"], cwd=wt)
    if untracked.returncode == 0 and untracked.stdout:
        paths = [p for p in untracked.stdout.split("\0") if p]
        if paths:
            run_cmd(["git", "add", "-N", "--", *paths], cwd=wt)
    diff_res = run_cmd(["git", "diff"], cwd=wt)
    if diff_res.stdout.strip():
        return diff_res.stdout
    return run_cmd(["git", "diff", base_ref], cwd=wt).stdout


def parse_review_verdict(output: str) -> str | None:
    for line in output.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped in ("APPROVE", "REQUEST_CHANGES"):
            return stripped
        return None
    return None


def parse_reviewers(spec: str | None) -> list[dict]:
    """Parse JSON list of {name, model, cmd:[...]} reviewer definitions."""
    if not spec:
        return []
    data = json.loads(spec)
    if not isinstance(data, list):
        raise ValueError("reviewers spec must be a JSON list")
    return data


def process_task(
    db: sqlite3.Connection,
    repo: Path,
    state_dir: Path,
    worktree_root: Path,
    issue_key: str,
    *,
    base_ref: str = "HEAD",
    worker_cmd: list[str] | None = None,
    worker_model: str = "unspecified",
    reviewers: list[dict] | None = None,
    g1_cmd: list[str] | None = None,
    g2_cmd: list[str] | None = None,
    events_jsonl: Path | None = None,
    timeout: int = 300,
) -> dict:
    row = db.execute("SELECT * FROM tasks WHERE issue_key=?", (issue_key,)).fetchone()
    if not row:
        raise KeyError(f"unknown issue_key: {issue_key}")

    # 1. Isolated git worktree
    wt, branch = ensure_worktree(repo, worktree_root, issue_key, base_ref)
    set_state(db, issue_key, "worktree", events_jsonl=events_jsonl, worktree_path=str(wt), branch=branch, detail=f"branch={branch}")

    review_feedback = ""
    current_round = int(row["round"])
    reviewer_list = reviewers or []
    g1_argv = g1_cmd or [sys.executable, "-B", "scripts/check_skills.py"]

    while True:
        current_round += 1
        set_state(db, issue_key, "patching", events_jsonl=events_jsonl, round=current_round, detail=f"round={current_round}")
        if not worker_cmd:
            set_state(db, issue_key, "blocked", events_jsonl=events_jsonl, block_reason="worker_cmd_not_configured")
            return {"issue_key": issue_key, "state": "blocked", "reason": "worker_cmd_not_configured"}

        worker_card = repo / "pipeline" / "cards" / "worker.md"
        run_dir = state_dir / "runs" / issue_key / f"r{current_round}"
        run_dir.mkdir(parents=True, exist_ok=True)
        body_file = run_dir / "issue-body.md"
        body_file.write_text(row["body"], encoding="utf-8")
        feedback_file = run_dir / "review-feedback.md"
        feedback_file.write_text(review_feedback, encoding="utf-8")
        worker_env = {
            "JACOBIN_ISSUE_KEY": issue_key,
            "JACOBIN_ISSUE_TITLE": row["title"],
            "JACOBIN_ISSUE_BODY_FILE": str(body_file),
            "JACOBIN_WORKTREE": str(wt),
            "JACOBIN_ROUND": str(current_round),
            "JACOBIN_ROLE_CARD": str(worker_card) if worker_card.is_file() else "",
            "JACOBIN_REVIEW_FEEDBACK_FILE": str(feedback_file),
        }
        if len(row["body"].encode("utf-8")) <= 32_768:
            worker_env["JACOBIN_ISSUE_BODY"] = row["body"]
        if len(review_feedback.encode("utf-8")) <= 32_768:
            worker_env["JACOBIN_REVIEW_FEEDBACK"] = review_feedback
        w_res = run_cmd(
            worker_cmd,
            cwd=wt,
            env_extra=worker_env,
            timeout=timeout,
        )
        if w_res.returncode != 0:
            set_state(db, issue_key, "blocked", events_jsonl=events_jsonl, block_reason=f"worker_failed:{w_res.returncode}")
            return {"issue_key": issue_key, "state": "blocked", "reason": "worker_failed"}

        # 2. Cheap deterministic gate G1 BEFORE expensive cross-model review
        set_state(db, issue_key, "gate_g1", events_jsonl=events_jsonl, detail="running G1 static/budget/guardrail gate")
        g1_res = run_cmd(g1_argv, cwd=wt, timeout=timeout)
        if g1_res.returncode != 0:
            set_state(db, issue_key, "blocked", events_jsonl=events_jsonl, block_reason="gate_g1_failed", detail=g1_res.stderr[:180] or g1_res.stdout[:180])
            return {"issue_key": issue_key, "state": "blocked", "reason": "gate_g1_failed"}

        g1_output = (g1_res.stdout + ("\n" + g1_res.stderr if g1_res.stderr else "")).strip()[-4000:]
        diff_text = capture_worktree_diff(wt, base_ref)
        if not diff_text.strip():
            set_state(db, issue_key, "blocked", events_jsonl=events_jsonl, block_reason="empty_diff")
            return {"issue_key": issue_key, "state": "blocked", "reason": "empty_diff"}

        diff_file = run_dir / "diff.patch"
        diff_file.write_text(diff_text, encoding="utf-8")
        g1_file = run_dir / "g1.txt"
        g1_file.write_text(g1_output, encoding="utf-8")

        # 3. Cross-model blind review with fallback chain (skip same model as worker)
        set_state(db, issue_key, "cross_review", events_jsonl=events_jsonl, detail=f"round={current_round}")
        verdict = None
        reviewer_used = None
        last_feedback = ""
        reviewer_card = repo / "pipeline" / "cards" / "reviewer.md"
        norm_worker_model = worker_model.strip().lower()
        for rv in reviewer_list:
            rv_model = str(rv.get("model", "")).strip()
            if not rv_model or rv_model.lower() == norm_worker_model:
                continue
            rv_env = {
                "JACOBIN_ISSUE_KEY": issue_key,
                "JACOBIN_ISSUE_TITLE": row["title"],
                "JACOBIN_ISSUE_BODY_FILE": str(body_file),
                "JACOBIN_ROLE_CARD": str(reviewer_card) if reviewer_card.is_file() else "",
                "JACOBIN_DIFF_FILE": str(diff_file),
                "JACOBIN_G1_FILE": str(g1_file),
                "JACOBIN_ROUND": str(current_round),
            }
            if len(row["body"].encode("utf-8")) <= 32_768:
                rv_env["JACOBIN_ISSUE_BODY"] = row["body"]
            if len(diff_text.encode("utf-8")) <= 32_768:
                rv_env["JACOBIN_DIFF"] = diff_text
            if len(g1_output.encode("utf-8")) <= 32_768:
                rv_env["JACOBIN_G1_OUTPUT"] = g1_output
            r_res = run_cmd(
                rv["cmd"],
                cwd=wt,
                env_extra=rv_env,
                timeout=timeout,
            )
            if r_res.returncode != 0:
                continue
            parsed = parse_review_verdict(r_res.stdout)
            if parsed is None:
                continue
            verdict = parsed
            reviewer_used = f"{rv.get('name', 'reviewer')}:{rv_model}"
            last_feedback = r_res.stdout.strip()
            break

        if verdict is None:
            set_state(db, issue_key, "blocked", events_jsonl=events_jsonl, block_reason="no_available_cross_reviewer")
            return {"issue_key": issue_key, "state": "blocked", "reason": "no_available_cross_reviewer"}

        if verdict == "REQUEST_CHANGES":
            if current_round >= MAX_REVIEW_ROUNDS + 1:
                set_state(
                    db,
                    issue_key,
                    "blocked",
                    events_jsonl=events_jsonl,
                    reviewer_used=reviewer_used,
                    block_reason=f"review_rounds_exceeded:{current_round}",
                )
                return {"issue_key": issue_key, "state": "blocked", "reason": "review_rounds_exceeded", "rounds": current_round}
            review_feedback = last_feedback
            continue

        # 4. Gate G2 (golden behavioral eval when configured; otherwise honest needs_measurement)
        set_state(db, issue_key, "gate_g2", events_jsonl=events_jsonl, reviewer_used=reviewer_used, detail="evaluating G2")
        g2_status = "needs_measurement"
        if g2_cmd:
            g2_res = run_cmd(g2_cmd, cwd=wt, timeout=timeout)
            if g2_res.returncode != 0:
                set_state(db, issue_key, "blocked", events_jsonl=events_jsonl, g2_status="failed", block_reason="gate_g2_failed")
                return {"issue_key": issue_key, "state": "blocked", "reason": "gate_g2_failed"}
            g2_status = "passed"

        # 5. Local Draft PR artifact (NEVER auto-push / auto-open PR without explicit authorization)
        outbox = state_dir / "outbox" / issue_key
        outbox.mkdir(parents=True, exist_ok=True)
        patch_file = outbox / f"{issue_key}.patch"
        patch_file.write_text(diff_text, encoding="utf-8")
        pr_body = outbox / "pr-body.md"
        pr_body.write_text(
            f"# Draft PR: {row['title']}\n\n"
            f"- Issue: `{issue_key}`\n"
            f"- Branch: `{branch}`\n"
            f"- Rounds: `{current_round}`\n"
            f"- Reviewer: `{reviewer_used}`\n"
            f"- G1 gate: `passed`\n"
            f"- G2 behavioral eval: `{g2_status}`\n"
            f"- Publication: `local_outbox_only` (human merge required)\n",
            encoding="utf-8",
        )
        set_state(
            db,
            issue_key,
            "draft_pr",
            events_jsonl=events_jsonl,
            reviewer_used=reviewer_used,
            g2_status=g2_status,
            patch_path=str(patch_file),
            detail=f"local patch ready (g2={g2_status})",
        )
        return {
            "issue_key": issue_key,
            "state": "draft_pr",
            "branch": branch,
            "rounds": current_round,
            "reviewer": reviewer_used,
            "g2_status": g2_status,
            "patch_path": str(patch_file),
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--events-jsonl", type=Path, default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_enq = sub.add_parser("enqueue")
    p_enq.add_argument("issue_key")
    p_enq.add_argument("--title", required=True)
    p_enq.add_argument("--body", default="")
    p_enq.add_argument("--max-wip", type=int, default=2)

    p_gh = sub.add_parser("enqueue-gh", help="Read-only fetch of an existing GitHub Issue via gh CLI")
    p_gh.add_argument("issue_number", type=int)
    p_gh.add_argument("--gh-repo", default=None, help="Optional owner/repo override")
    p_gh.add_argument("--gh-bin", default="gh")
    p_gh.add_argument("--max-wip", type=int, default=2)

    p_run = sub.add_parser("run")
    p_run.add_argument("issue_key")
    p_run.add_argument("--repo", type=Path, required=True)
    p_run.add_argument("--worktree-root", type=Path, required=True)
    p_run.add_argument("--base-ref", default="HEAD")
    p_run.add_argument("--worker-model", default="unspecified")
    p_run.add_argument("--worker-cmd-json", default=None)
    p_run.add_argument("--reviewers-json", default=None)
    p_run.add_argument("--g1-cmd-json", default=None)
    p_run.add_argument("--g2-cmd-json", default=None)

    p_st = sub.add_parser("status")
    p_st.add_argument("--issue-key", default=None)

    args = parser.parse_args(argv)
    db = open_db(args.state_dir.resolve())
    try:
        if args.cmd == "enqueue":
            out = enqueue(db, args.issue_key, args.title, args.body, max_wip=args.max_wip, events_jsonl=args.events_jsonl)
        elif args.cmd == "enqueue-gh":
            out = enqueue_from_gh(
                db,
                args.issue_number,
                gh_repo=args.gh_repo,
                gh_bin=args.gh_bin,
                max_wip=args.max_wip,
                events_jsonl=args.events_jsonl,
            )
        elif args.cmd == "run":
            out = process_task(
                db,
                args.repo.resolve(),
                args.state_dir.resolve(),
                args.worktree_root.resolve(),
                args.issue_key,
                base_ref=args.base_ref,
                worker_cmd=json.loads(args.worker_cmd_json) if args.worker_cmd_json else None,
                worker_model=args.worker_model,
                reviewers=parse_reviewers(args.reviewers_json),
                g1_cmd=json.loads(args.g1_cmd_json) if args.g1_cmd_json else None,
                g2_cmd=json.loads(args.g2_cmd_json) if args.g2_cmd_json else None,
                events_jsonl=args.events_jsonl,
            )
        else:
            q = "SELECT issue_key, state, round, reviewer_used, g2_status, block_reason, patch_path FROM tasks"
            params: tuple = ()
            if args.issue_key:
                q += " WHERE issue_key=?"
                params = (args.issue_key,)
            out = [dict(r) for r in db.execute(q, params).fetchall()]
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
