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
from concurrent.futures import ThreadPoolExecutor, as_completed
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
import time

def _load_redact():
    ri_path = Path(__file__).resolve().parent / "report_issue.py"
    spec = importlib.util.spec_from_file_location("_jacobin_report_issue", ri_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"missing {ri_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.redact


REDACT = _load_redact()

ISSUE_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
GAP_LINE_RE = re.compile(
    r"^\s*(?:[-*]\s*)?gap\s*=\s*([a-z0-9][a-z0-9_-]{0,63})\s*\|\s*owner\s*=\s*(business|skill|unclear)\s*$",
    re.IGNORECASE,
)
MAX_REVIEW_ROUNDS = 2
WORKTREE_LOCK = threading.Lock()
EVENTS_LOCK = threading.Lock()

TASKS_MIGRATIONS = (
    ("gap", "TEXT NOT NULL DEFAULT ''"),
    ("owner", "TEXT NOT NULL DEFAULT 'unclear'"),
    ("pr_url", "TEXT NOT NULL DEFAULT ''"),
    ("pr_state", "TEXT NOT NULL DEFAULT ''"),
    ("wall_ms", "INTEGER NOT NULL DEFAULT 0"),
    ("tokens_in", "INTEGER"),
    ("tokens_out", "INTEGER"),
    ("token_source", "TEXT NOT NULL DEFAULT 'unknown'"),
)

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
  gap TEXT NOT NULL DEFAULT '',
  owner TEXT NOT NULL DEFAULT 'unclear',
  pr_url TEXT NOT NULL DEFAULT '',
  pr_state TEXT NOT NULL DEFAULT '',
  wall_ms INTEGER NOT NULL DEFAULT 0,
  tokens_in INTEGER,
  tokens_out INTEGER,
  token_source TEXT NOT NULL DEFAULT 'unknown',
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
CREATE TABLE IF NOT EXISTS retro_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  finalized_count INTEGER NOT NULL,
  summary_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS retro_acks (
  issue_key TEXT PRIMARY KEY,
  ack_updated_at REAL NOT NULL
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
    db = sqlite3.connect(state_dir / "pipeline.sqlite3", timeout=15.0)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    existing_cols = {r[1] for r in db.execute("PRAGMA table_info(tasks)").fetchall()}
    for col_name, col_def in TASKS_MIGRATIONS:
        if col_name not in existing_cols:
            db.execute(f"ALTER TABLE tasks ADD COLUMN {col_name} {col_def}")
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
        with EVENTS_LOCK:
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


def open_github_draft_pr(
    wt: Path,
    branch: str,
    base_ref: str,
    issue_key: str,
    title: str,
    body_file: Path,
    *,
    gh_bin: str = "gh",
    gh_repo: str | None = None,
    timeout: int = 60,
) -> tuple[bool, str]:
    """Commit worktree changes, push branch, and create a Draft PR (never merges)."""
    target_base = base_ref.removeprefix("origin/")
    run_cmd(["git", "add", "-A"], cwd=wt, timeout=timeout)
    status = run_cmd(["git", "status", "--porcelain"], cwd=wt, timeout=timeout)
    if status.stdout.strip():
        c_res = run_cmd(["git", "commit", "-m", f"chore(auto): {issue_key} {title[:60]}"], cwd=wt, timeout=timeout)
        if c_res.returncode != 0:
            return False, f"git commit failed: {(c_res.stderr or c_res.stdout).strip()[:180]}"
    p_res = run_cmd(["git", "push", "-u", "origin", branch], cwd=wt, timeout=timeout)
    if p_res.returncode != 0:
        return False, f"git push failed: {(p_res.stderr or p_res.stdout).strip()[:180]}"
    argv = [
        gh_bin, "pr", "create", "--draft",
        "--head", branch, "--base", target_base,
        "--title", f"[auto] {title}",
        "--body-file", str(body_file),
    ]
    if gh_repo:
        argv.extend(["--repo", gh_repo])
    pr_res = subprocess.run(argv, cwd=wt, text=True, capture_output=True, timeout=timeout)
    if pr_res.returncode != 0:
        return False, f"gh pr create failed: {(pr_res.stderr or pr_res.stdout).strip()[:180]}"
    url = pr_res.stdout.strip().splitlines()[-1] if pr_res.stdout.strip() else ""
    return True, url


def poll_gh_issues(
    db: sqlite3.Connection,
    state_dir: Path,
    repo: Path,
    worktree_root: Path,
    *,
    label: str = "auto",
    limit: int = 10,
    max_wip: int = 2,
    execute: bool = False,
    open_draft_pr: bool = False,
    gh_bin: str = "gh",
    gh_repo: str | None = None,
    max_workers: int = 1,
    base_ref: str = "origin/main",
    worker_cmd: list[str] | None = None,
    worker_model: str = "unspecified",
    worker_card_path: Path | None = None,
    reviewer_card_path: Path | None = None,
    reviewers: list[dict] | None = None,
    g1_cmd: list[str] | None = None,
    g2_cmd: list[str] | None = None,
    events_jsonl: Path | None = None,
    timeout: int = 300,
) -> dict:
    """List labeled open GitHub Issues; dry-run by default unless execute=True."""
    argv = [gh_bin, "issue", "list", "--state", "open", "--label", label, "--json", "number,title,body", "--limit", str(limit)]
    if gh_repo:
        argv.extend(["--repo", gh_repo])
    res = subprocess.run(argv, cwd=repo, text=True, capture_output=True, timeout=30)
    if res.returncode != 0:
        raise RuntimeError(f"gh issue list failed: {(res.stderr or res.stdout).strip()}")
    items = json.loads(res.stdout or "[]")
    discovered: list[str] = []
    skipped: list[str] = []
    queued: list[str] = []

    for item in items:
        key = f"gh-{int(item['number'])}"
        discovered.append(key)
        existing = db.execute("SELECT state FROM tasks WHERE issue_key=?", (key,)).fetchone()
        if existing:
            skipped.append(key)
            continue
        if not execute:
            queued.append(key)
            continue
        enq = enqueue(db, key, str(item.get("title", "")).strip() or key, str(item.get("body", "")), max_wip=max_wip, events_jsonl=events_jsonl)
        if enq["status"] == "queued":
            queued.append(key)
        else:
            skipped.append(key)

    if not execute:
        return {"mode": "dry_run", "label": label, "discovered": discovered, "would_enqueue": queued, "already_known": skipped}

    batch = run_batch(
        state_dir,
        repo,
        worktree_root,
        queued,
        max_workers=max_workers,
        base_ref=base_ref,
        worker_cmd=worker_cmd,
        worker_model=worker_model,
        worker_card_path=worker_card_path,
        reviewer_card_path=reviewer_card_path,
        reviewers=reviewers,
        g1_cmd=g1_cmd,
        g2_cmd=g2_cmd,
        open_draft_pr=open_draft_pr,
        gh_bin=gh_bin,
        gh_repo=gh_repo,
        events_jsonl=events_jsonl,
        timeout=timeout,
    )
    return {"mode": "execute", "label": label, "discovered": discovered, "enqueued": queued, "skipped": skipped, "batch": batch}


def run_cmd(argv: list[str], cwd: Path, env_extra: dict[str, str] | None = None, timeout: int = 300) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    return subprocess.run(argv, cwd=cwd, env=env, text=True, capture_output=True, timeout=timeout)


def ensure_worktree(repo: Path, worktree_root: Path, issue_key: str, base_ref: str) -> tuple[Path, str]:
    with WORKTREE_LOCK:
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


def parse_review_meta(output: str) -> tuple[str, str]:
    """Extract optional trailing `gap=<slug> | owner=business|skill|unclear` metadata."""
    gap, owner = "", "unclear"
    for line in output.splitlines():
        match = GAP_LINE_RE.match(line)
        if match:
            candidate = match.group(1).lower()
            if REDACT(candidate) == candidate:
                gap = candidate
                owner = match.group(2).lower()
    return gap, owner


def _is_nonneg_int(val: object) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val >= 0


def read_usage_file(path: Path | None) -> tuple[int | None, int | None, str]:
    """Read real token usage JSON emitted by a wrapper; never fabricates estimates."""
    if path is None or not path.is_file():
        return None, None, "unknown"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None, "unknown"
    if not isinstance(data, dict):
        return None, None, "unknown"
    tin, tout, src = data.get("tokens_in"), data.get("tokens_out"), data.get("source")
    if src not in ("api_usage", "cli_json") or not (_is_nonneg_int(tin) and _is_nonneg_int(tout)):
        return None, None, "unknown"
    return int(tin), int(tout), str(src)


def new_usage_acc() -> dict:
    return {"has_known": False, "has_unknown": False, "sources": set(), "tokens_in": 0, "tokens_out": 0}


def accumulate_usage(acc: dict, tin: int | None, tout: int | None, src: str) -> None:
    if tin is not None and tout is not None and src in ("api_usage", "cli_json"):
        acc["has_known"] = True
        acc["sources"].add(src)
        acc["tokens_in"] += tin
        acc["tokens_out"] += tout
    else:
        acc["has_unknown"] = True


def merge_usage_acc(dst: dict, src: dict) -> None:
    if src.get("has_known"):
        dst["has_known"] = True
        dst["sources"].update(src.get("sources", ()))
        dst["tokens_in"] += int(src.get("tokens_in", 0))
        dst["tokens_out"] += int(src.get("tokens_out", 0))
    if src.get("has_unknown"):
        dst["has_unknown"] = True


def finalize_usage(acc: dict) -> tuple[int | None, int | None, str]:
    if not acc["has_known"]:
        return None, None, "unknown"
    if acc["has_unknown"]:
        return int(acc["tokens_in"]), int(acc["tokens_out"]), "partial"
    if len(acc["sources"]) == 1:
        return int(acc["tokens_in"]), int(acc["tokens_out"]), next(iter(acc["sources"]))
    return int(acc["tokens_in"]), int(acc["tokens_out"]), "mixed"


def parse_reviewers(spec: str | None) -> list[dict]:
    """Parse JSON list of {name, model, cmd:[...]} reviewer definitions."""
    if not spec:
        return []
    data = json.loads(spec)
    if not isinstance(data, list):
        raise ValueError("reviewers spec must be a JSON list")
    return data


def run_cross_review(
    reviewer_list: list[dict],
    *,
    author_model: str,
    cwd: Path,
    issue_key: str,
    title: str,
    body: str,
    body_file: Path,
    reviewer_card: Path | None,
    diff_text: str,
    diff_file: Path,
    g1_output: str,
    g1_file: Path,
    round_num: int,
    timeout: int,
    usage_file: Path | None = None,
    meta_out: dict | None = None,
) -> tuple[str | None, str | None, str]:
    """Run independent cross-model blind review, skipping the author model."""
    norm_author = author_model.strip().lower()
    card_str = str(reviewer_card) if (reviewer_card and reviewer_card.is_file()) else ""
    usage_acc = new_usage_acc()
    total_wall_ms = 0
    for rv in reviewer_list:
        rv_model = str(rv.get("model", "")).strip()
        if not rv_model or rv_model.lower() == norm_author:
            continue
        rv_env = {
            "JACOBIN_ISSUE_KEY": issue_key,
            "JACOBIN_ISSUE_TITLE": title,
            "JACOBIN_ISSUE_BODY_FILE": str(body_file),
            "JACOBIN_ROLE_CARD": card_str,
            "JACOBIN_DIFF_FILE": str(diff_file),
            "JACOBIN_G1_FILE": str(g1_file),
            "JACOBIN_ROUND": str(round_num),
        }
        if usage_file is not None:
            usage_file.unlink(missing_ok=True)
            rv_env["JACOBIN_USAGE_FILE"] = str(usage_file)
        if len(body.encode("utf-8")) <= 32_768:
            rv_env["JACOBIN_ISSUE_BODY"] = body
        if len(diff_text.encode("utf-8")) <= 32_768:
            rv_env["JACOBIN_DIFF"] = diff_text
        if len(g1_output.encode("utf-8")) <= 32_768:
            rv_env["JACOBIN_G1_OUTPUT"] = g1_output
        t0 = time.monotonic()
        r_res = run_cmd(rv["cmd"], cwd=cwd, env_extra=rv_env, timeout=timeout)
        total_wall_ms += int((time.monotonic() - t0) * 1000)
        tin, tout, src = read_usage_file(usage_file)
        if r_res.returncode != 0:
            if tin is not None:
                accumulate_usage(usage_acc, tin, tout, src)
            elif not (r_res.stderr or "").lstrip().startswith("SKIP:"):
                accumulate_usage(usage_acc, None, None, "unknown")
            continue
        parsed = parse_review_verdict(r_res.stdout)
        if parsed is None:
            accumulate_usage(usage_acc, tin, tout, src)
            continue
        accumulate_usage(usage_acc, tin, tout, src)
        gap, owner = parse_review_meta(r_res.stdout)
        if meta_out is not None:
            f_tin, f_tout, f_src = finalize_usage(usage_acc)
            meta_out.update({
                "wall_ms": total_wall_ms,
                "tokens_in": f_tin,
                "tokens_out": f_tout,
                "token_source": f_src,
                "usage_acc": usage_acc,
                "gap": gap,
                "owner": owner,
            })
        return parsed, f"{rv.get('name', 'reviewer')}:{rv_model}", r_res.stdout.strip()
    if meta_out is not None:
        f_tin, f_tout, f_src = finalize_usage(usage_acc)
        meta_out.update({
            "wall_ms": total_wall_ms,
            "tokens_in": f_tin,
            "tokens_out": f_tout,
            "token_source": f_src,
            "usage_acc": usage_acc,
            "gap": "",
            "owner": "unclear",
        })
    return None, None, ""


def review_diff(
    state_dir: Path,
    repo: Path,
    *,
    base_ref: str,
    title: str,
    body: str = "",
    author_model: str = "unspecified",
    reviewer_card: Path | None = None,
    reviewers: list[dict] | None = None,
    g1_output: str = "",
    timeout: int = 300,
) -> dict:
    """Run standalone blind review against `git diff <base_ref>...HEAD` on any repo."""
    diff_res = run_cmd(["git", "diff", f"{base_ref}...HEAD"], cwd=repo)
    if diff_res.returncode != 0:
        diff_res = run_cmd(["git", "diff", base_ref], cwd=repo)
    diff_text = diff_res.stdout
    if not diff_text.strip():
        return {"state": "blocked", "reason": "empty_diff"}

    run_dir = state_dir / "reviews" / f"{int(time.time())}"
    run_dir.mkdir(parents=True, exist_ok=True)
    body_file = run_dir / "body.md"
    body_file.write_text(body, encoding="utf-8")
    diff_file = run_dir / "diff.patch"
    diff_file.write_text(diff_text, encoding="utf-8")
    g1_file = run_dir / "g1.txt"
    g1_file.write_text(g1_output, encoding="utf-8")

    card = reviewer_card.resolve() if reviewer_card else (repo / "pipeline" / "cards" / "reviewer.md")
    verdict, reviewer_used, feedback = run_cross_review(
        reviewers or [],
        author_model=author_model,
        cwd=repo,
        issue_key="diff-review",
        title=title,
        body=body,
        body_file=body_file,
        reviewer_card=card,
        diff_text=diff_text,
        diff_file=diff_file,
        g1_output=g1_output,
        g1_file=g1_file,
        round_num=1,
        timeout=timeout,
    )
    if verdict is None:
        return {"state": "blocked", "reason": "no_available_cross_reviewer"}
    return {
        "state": "reviewed",
        "verdict": verdict,
        "reviewer": reviewer_used,
        "reviewer_card": str(card) if card.is_file() else "",
        "feedback": feedback,
        "diff_bytes": len(diff_text.encode("utf-8")),
    }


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
    worker_card_path: Path | None = None,
    reviewer_card_path: Path | None = None,
    reviewers: list[dict] | None = None,
    g1_cmd: list[str] | None = None,
    g2_cmd: list[str] | None = None,
    open_draft_pr: bool = False,
    gh_bin: str = "gh",
    gh_repo: str | None = None,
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
    usage_acc = new_usage_acc()
    total_wall_ms = int(row["wall_ms"] or 0)
    last_gap = str(row["gap"] or "")
    last_owner = str(row["owner"] or "unclear")

    while True:
        current_round += 1
        set_state(db, issue_key, "patching", events_jsonl=events_jsonl, round=current_round, detail=f"round={current_round}")
        if not worker_cmd:
            set_state(db, issue_key, "blocked", events_jsonl=events_jsonl, block_reason="worker_cmd_not_configured")
            return {"issue_key": issue_key, "state": "blocked", "reason": "worker_cmd_not_configured"}

        worker_card = worker_card_path.resolve() if worker_card_path else (repo / "pipeline" / "cards" / "worker.md")
        run_dir = state_dir / "runs" / issue_key / f"r{current_round}"
        run_dir.mkdir(parents=True, exist_ok=True)
        body_file = run_dir / "issue-body.md"
        body_file.write_text(row["body"], encoding="utf-8")
        feedback_file = run_dir / "review-feedback.md"
        feedback_file.write_text(review_feedback, encoding="utf-8")
        worker_usage_file = run_dir / "worker-usage.json"
        worker_usage_file.unlink(missing_ok=True)
        worker_env = {
            "JACOBIN_ISSUE_KEY": issue_key,
            "JACOBIN_ISSUE_TITLE": row["title"],
            "JACOBIN_ISSUE_BODY_FILE": str(body_file),
            "JACOBIN_WORKTREE": str(wt),
            "JACOBIN_ROUND": str(current_round),
            "JACOBIN_ROLE_CARD": str(worker_card) if worker_card.is_file() else "",
            "JACOBIN_REVIEW_FEEDBACK_FILE": str(feedback_file),
            "JACOBIN_USAGE_FILE": str(worker_usage_file),
        }
        if len(row["body"].encode("utf-8")) <= 32_768:
            worker_env["JACOBIN_ISSUE_BODY"] = row["body"]
        if len(review_feedback.encode("utf-8")) <= 32_768:
            worker_env["JACOBIN_REVIEW_FEEDBACK"] = review_feedback
        t0 = time.monotonic()
        w_res = run_cmd(
            worker_cmd,
            cwd=wt,
            env_extra=worker_env,
            timeout=timeout,
        )
        total_wall_ms += int((time.monotonic() - t0) * 1000)
        w_tin, w_tout, w_src = read_usage_file(worker_usage_file)
        accumulate_usage(usage_acc, w_tin, w_tout, w_src)
        f_tin, f_tout, f_src = finalize_usage(usage_acc)
        if w_res.returncode != 0:
            set_state(
                db, issue_key, "blocked", events_jsonl=events_jsonl,
                block_reason=f"worker_failed:{w_res.returncode}",
                gap=last_gap, owner=last_owner,
                wall_ms=total_wall_ms, tokens_in=f_tin, tokens_out=f_tout, token_source=f_src,
            )
            return {"issue_key": issue_key, "state": "blocked", "reason": "worker_failed", "gap": last_gap, "owner": last_owner}

        # 2. Cheap deterministic gate G1 BEFORE expensive cross-model review
        set_state(db, issue_key, "gate_g1", events_jsonl=events_jsonl, detail="running G1 static/budget/guardrail gate")
        g1_res = run_cmd(g1_argv, cwd=wt, timeout=timeout)
        if g1_res.returncode != 0:
            set_state(
                db, issue_key, "blocked", events_jsonl=events_jsonl,
                block_reason="gate_g1_failed", detail=g1_res.stderr[:180] or g1_res.stdout[:180],
                gap=last_gap, owner=last_owner,
                wall_ms=total_wall_ms, tokens_in=f_tin, tokens_out=f_tout, token_source=f_src,
            )
            return {"issue_key": issue_key, "state": "blocked", "reason": "gate_g1_failed", "gap": last_gap, "owner": last_owner}

        g1_output = (g1_res.stdout + ("\n" + g1_res.stderr if g1_res.stderr else "")).strip()[-4000:]
        diff_text = capture_worktree_diff(wt, base_ref)
        if not diff_text.strip():
            set_state(
                db, issue_key, "blocked", events_jsonl=events_jsonl,
                block_reason="empty_diff",
                gap=last_gap, owner=last_owner,
                wall_ms=total_wall_ms, tokens_in=f_tin, tokens_out=f_tout, token_source=f_src,
            )
            return {"issue_key": issue_key, "state": "blocked", "reason": "empty_diff", "gap": last_gap, "owner": last_owner}

        diff_file = run_dir / "diff.patch"
        diff_file.write_text(diff_text, encoding="utf-8")
        g1_file = run_dir / "g1.txt"
        g1_file.write_text(g1_output, encoding="utf-8")

        # 3. Cross-model blind review with fallback chain (skip same model as worker)
        set_state(db, issue_key, "cross_review", events_jsonl=events_jsonl, detail=f"round={current_round}")
        reviewer_card = reviewer_card_path.resolve() if reviewer_card_path else (repo / "pipeline" / "cards" / "reviewer.md")
        rv_meta: dict = {}
        verdict, reviewer_used, last_feedback = run_cross_review(
            reviewer_list,
            author_model=worker_model,
            cwd=wt,
            issue_key=issue_key,
            title=row["title"],
            body=row["body"],
            body_file=body_file,
            reviewer_card=reviewer_card,
            diff_text=diff_text,
            diff_file=diff_file,
            g1_output=g1_output,
            g1_file=g1_file,
            round_num=current_round,
            timeout=timeout,
            usage_file=run_dir / "reviewer-usage.json",
            meta_out=rv_meta,
        )
        total_wall_ms += int(rv_meta.get("wall_ms", 0))
        if "usage_acc" in rv_meta:
            merge_usage_acc(usage_acc, rv_meta["usage_acc"])
        else:
            accumulate_usage(usage_acc, rv_meta.get("tokens_in"), rv_meta.get("tokens_out"), str(rv_meta.get("token_source", "unknown")))
        f_tin, f_tout, f_src = finalize_usage(usage_acc)
        if rv_meta.get("gap"):
            last_gap = str(rv_meta["gap"])
            last_owner = str(rv_meta.get("owner", "unclear"))

        if verdict is None:
            set_state(
                db, issue_key, "blocked", events_jsonl=events_jsonl,
                block_reason="no_available_cross_reviewer",
                gap=last_gap, owner=last_owner,
                wall_ms=total_wall_ms, tokens_in=f_tin, tokens_out=f_tout, token_source=f_src,
            )
            return {"issue_key": issue_key, "state": "blocked", "reason": "no_available_cross_reviewer"}

        if verdict == "REQUEST_CHANGES":
            if current_round >= MAX_REVIEW_ROUNDS + 1:
                set_state(
                    db,
                    issue_key,
                    "blocked",
                    events_jsonl=events_jsonl,
                    reviewer_used=reviewer_used,
                    gap=last_gap,
                    owner=last_owner,
                    wall_ms=total_wall_ms,
                    tokens_in=f_tin,
                    tokens_out=f_tout,
                    token_source=f_src,
                    block_reason=f"review_rounds_exceeded:{current_round}",
                )
                return {"issue_key": issue_key, "state": "blocked", "reason": "review_rounds_exceeded", "rounds": current_round, "gap": last_gap, "owner": last_owner}
            review_feedback = last_feedback
            continue

        # 4. Gate G2 (golden behavioral eval when configured; otherwise honest needs_measurement)
        set_state(db, issue_key, "gate_g2", events_jsonl=events_jsonl, reviewer_used=reviewer_used, detail="evaluating G2")
        g2_status = "needs_measurement"
        if g2_cmd:
            g2_res = run_cmd(g2_cmd, cwd=wt, timeout=timeout)
            if g2_res.returncode != 0:
                set_state(
                    db, issue_key, "blocked", events_jsonl=events_jsonl,
                    g2_status="failed", block_reason="gate_g2_failed",
                    gap=last_gap, owner=last_owner,
                    wall_ms=total_wall_ms, tokens_in=f_tin, tokens_out=f_tout, token_source=f_src,
                )
                return {"issue_key": issue_key, "state": "blocked", "reason": "gate_g2_failed"}
            g2_status = "passed"

        # 5. Draft PR artifact (local outbox by default; optional Draft PR push when --open-draft-pr is explicit; NEVER auto-merge)
        outbox = state_dir / "outbox" / issue_key
        outbox.mkdir(parents=True, exist_ok=True)
        patch_file = outbox / f"{issue_key}.patch"
        patch_file.write_text(diff_text, encoding="utf-8")
        pr_body = outbox / "pr-body.md"
        publication = "local_outbox_only (human merge required)"
        draft_pr_url = ""
        pr_state = ""
        pr_body.write_text(
            f"# Draft PR: {row['title']}\n\n"
            f"- Issue: `{issue_key}`\n"
            f"- Branch: `{branch}`\n"
            f"- Rounds: `{current_round}`\n"
            f"- Reviewer: `{reviewer_used}`\n"
            f"- G1 gate: `passed`\n"
            f"- G2 behavioral eval: `{g2_status}`\n"
            f"- Publication: `{publication}`\n",
            encoding="utf-8",
        )
        if open_draft_pr:
            ok, pr_info = open_github_draft_pr(
                wt, branch, base_ref, issue_key, row["title"], pr_body, gh_bin=gh_bin, gh_repo=gh_repo, timeout=min(timeout, 120)
            )
            if not ok:
                set_state(
                    db, issue_key, "blocked", events_jsonl=events_jsonl,
                    reviewer_used=reviewer_used, g2_status=g2_status, patch_path=str(patch_file),
                    gap=last_gap, owner=last_owner,
                    wall_ms=total_wall_ms, tokens_in=f_tin, tokens_out=f_tout, token_source=f_src,
                    block_reason=pr_info,
                )
                return {"issue_key": issue_key, "state": "blocked", "reason": pr_info, "patch_path": str(patch_file)}
            draft_pr_url = pr_info
            pr_state = "open"
            publication = f"draft_pr_opened ({draft_pr_url}; human merge required)"
        set_state(
            db,
            issue_key,
            "draft_pr",
            events_jsonl=events_jsonl,
            reviewer_used=reviewer_used,
            g2_status=g2_status,
            patch_path=str(patch_file),
            gap=last_gap,
            owner=last_owner,
            pr_url=draft_pr_url,
            pr_state=pr_state,
            wall_ms=total_wall_ms,
            tokens_in=f_tin,
            tokens_out=f_tout,
            token_source=f_src,
            detail=f"draft_pr ready ({publication})",
        )
        result = {
            "issue_key": issue_key,
            "state": "draft_pr",
            "branch": branch,
            "rounds": current_round,
            "reviewer": reviewer_used,
            "g2_status": g2_status,
            "patch_path": str(patch_file),
            "gap": last_gap,
            "owner": last_owner,
            "wall_ms": total_wall_ms,
            "tokens_in": f_tin,
            "tokens_out": f_tout,
            "token_source": f_src,
        }
        if draft_pr_url:
            result["draft_pr_url"] = draft_pr_url
            result["pr_state"] = pr_state
        return result


def sync_pr_states(
    db: sqlite3.Connection,
    *,
    gh_bin: str = "gh",
    gh_repo: str | None = None,
    timeout: int = 30,
) -> dict:
    """Read-only poll of non-merged Draft PRs: merged=positive, closed=negative, open=ignored."""
    rows = db.execute(
        "SELECT issue_key, pr_url, pr_state FROM tasks WHERE pr_url != '' AND pr_state IN ('', 'open', 'closed')"
    ).fetchall()
    merged: list[str] = []
    closed: list[str] = []
    still_open: list[str] = []
    errors: list[str] = []
    for row in rows:
        argv = [gh_bin, "pr", "view", row["pr_url"], "--json", "state,mergedAt"]
        if gh_repo:
            argv.extend(["--repo", gh_repo])
        try:
            res = subprocess.run(argv, text=True, capture_output=True, timeout=timeout)
            if res.returncode != 0:
                errors.append(f"{row['issue_key']}: {REDACT((res.stderr or res.stdout).strip())[:120]}")
                continue
            data = json.loads(res.stdout or "{}")
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            errors.append(f"{row['issue_key']}: {REDACT(str(exc))[:120]}")
            continue
        raw_state = str(data.get("state", "")).upper()
        old_state = str(row["pr_state"] or "")
        if data.get("mergedAt") or raw_state == "MERGED":
            new_state = "merged"
            merged.append(row["issue_key"])
        elif raw_state == "CLOSED":
            new_state = "closed"
            closed.append(row["issue_key"])
        else:
            new_state = "open"
            still_open.append(row["issue_key"])
        if new_state != old_state:
            if new_state in ("merged", "closed"):
                db.execute(
                    "UPDATE tasks SET pr_state=?, updated_at=? WHERE issue_key=?",
                    (new_state, time.time(), row["issue_key"]),
                )
            else:
                db.execute(
                    "UPDATE tasks SET pr_state=? WHERE issue_key=?",
                    (new_state, row["issue_key"]),
                )
    db.commit()
    return {"checked": len(rows), "merged": merged, "closed": closed, "open": still_open, "errors": errors}


def ack_retro_snapshot(db: sqlite3.Connection, snapshot_path: Path) -> dict:
    """Acknowledge strictly the exact (issue_key, updated_at) task versions stored in a snapshot."""
    data = json.loads(snapshot_path.read_text(encoding="utf-8"))
    acks = data.get("acks")
    if not isinstance(acks, dict):
        raise ValueError("snapshot missing valid 'acks' mapping")
    pairs: list[tuple[str, float]] = []
    for key, ts in acks.items():
        if not isinstance(key, str) or isinstance(ts, bool) or not isinstance(ts, (int, float)):
            raise ValueError(f"invalid ack entry: {key!r}")
        validate_issue_key(key)
        pairs.append((key, float(ts)))
    db.executemany(
        "INSERT INTO retro_acks(issue_key, ack_updated_at) VALUES(?, ?) "
        "ON CONFLICT(issue_key) DO UPDATE SET ack_updated_at = MAX(retro_acks.ack_updated_at, excluded.ack_updated_at)",
        pairs,
    )
    db.execute(
        "INSERT INTO retro_runs(ts, finalized_count, summary_json) VALUES(?,?,?)",
        (time.time(), len(pairs), json.dumps({"acked_snapshot": snapshot_path.name, "count": len(pairs)})),
    )
    db.commit()
    return {"acked": len(pairs), "snapshot_path": str(snapshot_path)}


def retro_check(
    db: sqlite3.Connection,
    state_dir: Path,
    *,
    min_gap_count: int = 3,
    min_batch_size: int = 5,
    sync_pr: bool = False,
    gh_bin: str = "gh",
    gh_repo: str | None = None,
    mark_reviewed: bool = False,
) -> dict:
    """Deterministic threshold gate for waking jacobin-methodology (zero AI cost below threshold).

    Evidence policy:
    - `pr_state = 'merged'` -> positive sample
    - `pr_state = 'closed'` (unmerged) -> negative sample
    - `state = 'blocked'` -> blocked sample
    - `pr_state = 'open'` or unpushed local draft_pr -> ignored
    """
    pr_sync = sync_pr_states(db, gh_bin=gh_bin, gh_repo=gh_repo) if sync_pr else None
    acks = {r["issue_key"]: float(r["ack_updated_at"]) for r in db.execute("SELECT issue_key, ack_updated_at FROM retro_acks").fetchall()}
    ignored_open = int(db.execute("SELECT count(*) FROM tasks WHERE pr_state='open'").fetchone()[0])
    rows = db.execute(
        """SELECT issue_key, title, state, round, reviewer_used, g2_status, block_reason,
                  gap, owner, pr_state, wall_ms, tokens_in, tokens_out, token_source, updated_at
             FROM tasks
            WHERE pr_state IN ('merged', 'closed') OR state = 'blocked'
            ORDER BY updated_at ASC"""
    ).fetchall()

    def _entry(r: sqlite3.Row) -> dict:
        sample = "positive" if r["pr_state"] == "merged" else ("negative" if r["pr_state"] == "closed" else "blocked")
        raw_gap = str(r["gap"] or "")
        safe_gap = raw_gap if (raw_gap and REDACT(raw_gap) == raw_gap) else ""
        safe_owner = str(r["owner"] or "unclear") if safe_gap else "unclear"
        return {
            "issue_key": r["issue_key"],
            "title": REDACT(str(r["title"] or ""))[:200],
            "sample": sample,
            "state": r["state"],
            "round": int(r["round"] or 0),
            "reviewer_used": REDACT(str(r["reviewer_used"] or ""))[:120],
            "g2_status": r["g2_status"] or "needs_measurement",
            "block_reason": REDACT(str(r["block_reason"] or ""))[:240],
            "gap": safe_gap,
            "owner": safe_owner,
            "pr_state": r["pr_state"] or "",
            "wall_ms": int(r["wall_ms"] or 0),
            "tokens_in": r["tokens_in"],
            "tokens_out": r["tokens_out"],
            "token_source": r["token_source"] or "unknown",
            "updated_at": float(r["updated_at"]),
        }

    def _is_new(entry: dict) -> bool:
        prev = acks.get(entry["issue_key"])
        return prev is None or entry["updated_at"] > prev

    finalized = [_entry(r) for r in rows]
    new_finalized = [e for e in finalized if _is_new(e)]

    # Cluster strictly by semantic (gap, owner); never cluster empty gaps or mix owners.
    clusters_map: dict[tuple[str, str], list[dict]] = {}
    for e in finalized:
        if e["gap"]:
            clusters_map.setdefault((e["gap"], e["owner"]), []).append(e)
    gap_clusters = [
        {
            "gap": gap,
            "owner": owner,
            "count": len(items),
            "samples": [i["issue_key"] for i in items],
            "positive": sum(1 for i in items if i["sample"] == "positive"),
            "negative": sum(1 for i in items if i["sample"] == "negative"),
            "blocked": sum(1 for i in items if i["sample"] == "blocked"),
        }
        for (gap, owner), items in sorted(clusters_map.items())
        if len(items) >= min_gap_count and any(_is_new(i) for i in items)
    ]

    has_friction = any(e["sample"] in ("negative", "blocked") or e["round"] > 1 for e in new_finalized)
    batch_trigger = len(new_finalized) >= min_batch_size and has_friction
    full_tokens = [e for e in finalized if e["tokens_in"] is not None and e["tokens_out"] is not None and e["token_source"] not in ("partial", "unknown")]
    partial_tokens = [e for e in finalized if e["tokens_in"] is not None and e["tokens_out"] is not None and e["token_source"] == "partial"]
    counted_tokens = full_tokens + partial_tokens
    unknown_count = len(finalized) - len(counted_tokens)
    cost_summary = {
        "total_wall_ms": sum(e["wall_ms"] for e in finalized),
        "known_token_tasks": len(full_tokens),
        "partial_token_tasks": len(partial_tokens),
        "unknown_token_tasks": unknown_count,
        "tokens_in": sum(e["tokens_in"] for e in counted_tokens) if counted_tokens else None,
        "tokens_out": sum(e["tokens_out"] for e in counted_tokens) if counted_tokens else None,
        "tokens_are_lower_bound": bool(partial_tokens or (counted_tokens and unknown_count > 0)),
    }

    trigger = bool(gap_clusters or batch_trigger)
    out: dict = {
        "trigger": trigger,
        "reason": "threshold_met" if trigger else "below_threshold",
        "ignored_open_prs": ignored_open,
        "finalized_total": len(finalized),
        "new_finalized": len(new_finalized),
        "gap_clusters": gap_clusters,
        "batch_trigger": batch_trigger,
        "cost_summary": cost_summary,
    }
    if pr_sync is not None:
        out["pr_sync"] = pr_sync
    if not trigger:
        return out

    retro_dir = state_dir / "retro"
    retro_dir.mkdir(parents=True, exist_ok=True)
    snap_path = retro_dir / f"retro-{int(time.time() * 1000)}.json"
    snapshot = {
        "generated_at": time.time(),
        "gap_clusters": gap_clusters,
        "batch_trigger": batch_trigger,
        "cost_summary": cost_summary,
        "new_finalized_tasks": new_finalized,
        "acks": {e["issue_key"]: e["updated_at"] for e in finalized},
    }
    snap_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    out["snapshot_path"] = str(snap_path)
    if mark_reviewed:
        ack_retro_snapshot(db, snap_path)
    return out


def run_batch(
    state_dir: Path,
    repo: Path,
    worktree_root: Path,
    issue_keys: list[str],
    *,
    max_workers: int = 1,
    base_ref: str = "HEAD",
    worker_cmd: list[str] | None = None,
    worker_model: str = "unspecified",
    worker_card_path: Path | None = None,
    reviewer_card_path: Path | None = None,
    reviewers: list[dict] | None = None,
    g1_cmd: list[str] | None = None,
    g2_cmd: list[str] | None = None,
    open_draft_pr: bool = False,
    gh_bin: str = "gh",
    gh_repo: str | None = None,
    events_jsonl: Path | None = None,
    timeout: int = 300,
) -> dict:
    """Run multiple queued tasks in isolated git worktrees (defaults to serial max_workers=1)."""
    if max_workers < 1:
        raise ValueError("max_workers must be >= 1")
    dedup_keys: list[str] = []
    seen: set[str] = set()
    for raw in issue_keys:
        key = validate_issue_key(raw)
        if key not in seen:
            seen.add(key)
            dedup_keys.append(key)

    if not dedup_keys:
        return {"state": "idle", "max_workers": max_workers, "results": []}

    def _run_one(key: str) -> dict:
        tdb = open_db(state_dir)
        try:
            return process_task(
                tdb,
                repo,
                state_dir,
                worktree_root,
                key,
                base_ref=base_ref,
                worker_cmd=worker_cmd,
                worker_model=worker_model,
                worker_card_path=worker_card_path,
                reviewer_card_path=reviewer_card_path,
                reviewers=reviewers,
                g1_cmd=g1_cmd,
                g2_cmd=g2_cmd,
                open_draft_pr=open_draft_pr,
                gh_bin=gh_bin,
                gh_repo=gh_repo,
                events_jsonl=events_jsonl,
                timeout=timeout,
            )
        finally:
            tdb.close()

    if max_workers == 1 or len(dedup_keys) == 1:
        results = [_run_one(k) for k in dedup_keys]
    else:
        workers = min(max_workers, len(dedup_keys))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(_run_one, k) for k in dedup_keys]
            results = [f.result() for f in as_completed(futs)]
        results.sort(key=lambda r: r.get("issue_key", ""))
    return {"state": "completed", "max_workers": max_workers, "results": results}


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
    p_run.add_argument("--worker-card", type=Path, default=None, help="Optional custom worker prompt/skill card path")
    p_run.add_argument("--reviewer-card", type=Path, default=None, help="Optional custom reviewer skill/pack card path")
    p_run.add_argument("--reviewers-json", default=None)
    p_run.add_argument("--g1-cmd-json", default=None)
    p_run.add_argument("--g2-cmd-json", default=None)
    p_run.add_argument("--open-draft-pr", action="store_true", help="Opt-in: push branch and open Draft PR (never merges)")
    p_run.add_argument("--gh-bin", default="gh")
    p_run.add_argument("--gh-repo", default=None)

    p_batch = sub.add_parser("run-batch", help="Run multiple queued tasks across isolated worktrees (opt-in parallel)")
    p_batch.add_argument("issue_keys", nargs="+")
    p_batch.add_argument("--repo", type=Path, required=True)
    p_batch.add_argument("--worktree-root", type=Path, required=True)
    p_batch.add_argument("--max-workers", type=int, default=1, help="Parallel worker count (default: 1, opt-in)")
    p_batch.add_argument("--base-ref", default="HEAD")
    p_batch.add_argument("--worker-model", default="unspecified")
    p_batch.add_argument("--worker-cmd-json", default=None)
    p_batch.add_argument("--worker-card", type=Path, default=None)
    p_batch.add_argument("--reviewer-card", type=Path, default=None)
    p_batch.add_argument("--reviewers-json", default=None)
    p_batch.add_argument("--g1-cmd-json", default=None)
    p_batch.add_argument("--g2-cmd-json", default=None)
    p_batch.add_argument("--open-draft-pr", action="store_true")
    p_batch.add_argument("--gh-bin", default="gh")
    p_batch.add_argument("--gh-repo", default=None)

    p_poll = sub.add_parser("poll-gh", help="Poll labeled open GitHub Issues (dry-run by default; never auto-merges)")
    p_poll.add_argument("--repo", type=Path, required=True)
    p_poll.add_argument("--worktree-root", type=Path, required=True)
    p_poll.add_argument("--label", default="auto")
    p_poll.add_argument("--limit", type=int, default=10)
    p_poll.add_argument("--max-wip", type=int, default=2)
    p_poll.add_argument("--max-workers", type=int, default=1)
    p_poll.add_argument("--base-ref", default="origin/main")
    p_poll.add_argument("--execute", action="store_true", help="Actually enqueue and run workers (default: dry-run)")
    p_poll.add_argument("--open-draft-pr", action="store_true", help="Push branch and open Draft PR (human merge required)")
    p_poll.add_argument("--gh-bin", default="gh")
    p_poll.add_argument("--gh-repo", default=None)
    p_poll.add_argument("--worker-model", default="unspecified")
    p_poll.add_argument("--worker-cmd-json", default=None)
    p_poll.add_argument("--worker-card", type=Path, default=None)
    p_poll.add_argument("--reviewer-card", type=Path, default=None)
    p_poll.add_argument("--reviewers-json", default=None)
    p_poll.add_argument("--g1-cmd-json", default=None)
    p_poll.add_argument("--g2-cmd-json", default=None)

    p_rev = sub.add_parser("review-diff", help="Standalone blind review of git diff on any repository")
    p_rev.add_argument("--repo", type=Path, required=True)
    p_rev.add_argument("--base-ref", default="origin/main")
    p_rev.add_argument("--title", required=True)
    p_rev.add_argument("--body", default="")
    p_rev.add_argument("--author-model", default="unspecified")
    p_rev.add_argument("--reviewer-card", type=Path, default=None)
    p_rev.add_argument("--reviewers-json", required=True)
    p_rev.add_argument("--g1-output-file", type=Path, default=None)
    p_rev.add_argument("--timeout", type=int, default=300)

    p_retro = sub.add_parser("retro-check", help="Deterministic threshold check for waking jacobin-methodology")
    p_retro.add_argument("--min-gap-count", type=int, default=3)
    p_retro.add_argument("--min-batch-size", type=int, default=5)
    p_retro.add_argument("--sync-pr-states", action="store_true", help="Read-only gh pr view check (merged=+, closed=-, open=ignored)")
    p_retro.add_argument("--gh-bin", default="gh")
    p_retro.add_argument("--gh-repo", default=None)
    p_retro.add_argument("--mark-reviewed", action="store_true", help="Acknowledge this run's snapshot immediately")
    p_retro.add_argument("--ack-snapshot", type=Path, default=None, help="Acknowledge strictly the exact tasks inside an existing retro snapshot JSON")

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
                worker_card_path=args.worker_card,
                reviewer_card_path=args.reviewer_card,
                reviewers=parse_reviewers(args.reviewers_json),
                g1_cmd=json.loads(args.g1_cmd_json) if args.g1_cmd_json else None,
                g2_cmd=json.loads(args.g2_cmd_json) if args.g2_cmd_json else None,
                open_draft_pr=args.open_draft_pr,
                gh_bin=args.gh_bin,
                gh_repo=args.gh_repo,
                events_jsonl=args.events_jsonl,
            )
        elif args.cmd == "run-batch":
            out = run_batch(
                args.state_dir.resolve(),
                args.repo.resolve(),
                args.worktree_root.resolve(),
                args.issue_keys,
                max_workers=args.max_workers,
                base_ref=args.base_ref,
                worker_cmd=json.loads(args.worker_cmd_json) if args.worker_cmd_json else None,
                worker_model=args.worker_model,
                worker_card_path=args.worker_card,
                reviewer_card_path=args.reviewer_card,
                reviewers=parse_reviewers(args.reviewers_json),
                g1_cmd=json.loads(args.g1_cmd_json) if args.g1_cmd_json else None,
                g2_cmd=json.loads(args.g2_cmd_json) if args.g2_cmd_json else None,
                open_draft_pr=args.open_draft_pr,
                gh_bin=args.gh_bin,
                gh_repo=args.gh_repo,
                events_jsonl=args.events_jsonl,
            )
        elif args.cmd == "poll-gh":
            out = poll_gh_issues(
                db,
                args.state_dir.resolve(),
                args.repo.resolve(),
                args.worktree_root.resolve(),
                label=args.label,
                limit=args.limit,
                max_wip=args.max_wip,
                execute=args.execute,
                open_draft_pr=args.open_draft_pr,
                gh_bin=args.gh_bin,
                gh_repo=args.gh_repo,
                max_workers=args.max_workers,
                base_ref=args.base_ref,
                worker_cmd=json.loads(args.worker_cmd_json) if args.worker_cmd_json else None,
                worker_model=args.worker_model,
                worker_card_path=args.worker_card,
                reviewer_card_path=args.reviewer_card,
                reviewers=parse_reviewers(args.reviewers_json),
                g1_cmd=json.loads(args.g1_cmd_json) if args.g1_cmd_json else None,
                g2_cmd=json.loads(args.g2_cmd_json) if args.g2_cmd_json else None,
                events_jsonl=args.events_jsonl,
            )
        elif args.cmd == "review-diff":
            g1_out = args.g1_output_file.read_text(encoding="utf-8") if (args.g1_output_file and args.g1_output_file.is_file()) else ""
            out = review_diff(
                args.state_dir.resolve(),
                args.repo.resolve(),
                base_ref=args.base_ref,
                title=args.title,
                body=args.body,
                author_model=args.author_model,
                reviewer_card=args.reviewer_card,
                reviewers=parse_reviewers(args.reviewers_json),
                g1_output=g1_out,
                timeout=args.timeout,
            )
        elif args.cmd == "retro-check":
            if args.ack_snapshot is not None:
                out = ack_retro_snapshot(db, args.ack_snapshot.resolve())
            else:
                out = retro_check(
                    db,
                    args.state_dir.resolve(),
                    min_gap_count=args.min_gap_count,
                    min_batch_size=args.min_batch_size,
                    sync_pr=args.sync_pr_states,
                    gh_bin=args.gh_bin,
                    gh_repo=args.gh_repo,
                    mark_reviewed=args.mark_reviewed,
                )
        else:
            q = (
                "SELECT issue_key, state, round, reviewer_used, g2_status, block_reason, "
                "gap, owner, pr_url, pr_state, wall_ms, tokens_in, tokens_out, token_source, patch_path FROM tasks"
            )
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
