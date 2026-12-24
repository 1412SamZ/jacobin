#!/usr/bin/env python3
"""A bounded local queue for Jacobin observations and candidate decisions."""

import argparse
from collections import Counter
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import time


IMAGE = re.compile(r"[a-f0-9]{12,64}")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@+-]{0,95}")
SKILL = re.compile(r"jacobin(?:-[a-z0-9]+)*")
TERMINAL = {"accepted", "failed", "blocked", "not_reproduced"}
PRIVATE = re.compile(r"(?i)(?:/home/|/users/|github_pat_|gh[pousr]_|\bsk-[\w-]{12}|private key|\bBearer\s+)")
MIN_TASKS = 3
MAX_SECONDS = 600
DB_NAME = "jacobin-learning-v1.sqlite3"
SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    scope TEXT NOT NULL, task TEXT NOT NULL, gap TEXT NOT NULL, skill TEXT NOT NULL,
    baseline TEXT NOT NULL, evidence TEXT NOT NULL, note TEXT NOT NULL,
    method TEXT NOT NULL, state TEXT NOT NULL,
    PRIMARY KEY (scope, task), UNIQUE (scope, evidence)
);
CREATE INDEX IF NOT EXISTS comparable
    ON observations (scope, skill, baseline, gap);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY, scope TEXT NOT NULL, skill TEXT NOT NULL,
    baseline TEXT NOT NULL, gap TEXT NOT NULL, samples INTEGER NOT NULL,
    deadline REAL NOT NULL, state TEXT NOT NULL, report TEXT NOT NULL DEFAULT '',
    UNIQUE (scope, skill, baseline, gap, samples)
);
"""


def default_library():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "jacobin-learning" / ".methodology"


def reply(state, **data):
    print(json.dumps(dict(state=state, **data), ensure_ascii=False))


def checked(value, rule=ID):
    if not isinstance(value, str) or not rule.fullmatch(value) or PRIVATE.search(value):
        raise ValueError("invalid identifier")
    return value


def payload():
    raw = sys.stdin.buffer.read(32769)
    if len(raw) > 32768:
        raise ValueError("input too large")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


@contextmanager
def connection(path):
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0.25)
    end = time.monotonic() + 2
    db.set_progress_handler(lambda: int(time.monotonic() >= end), 1000)
    try:
        with db:
            yield db
    finally:
        db.close()


def record(db, scope, data):
    fields = {"task", "evidence", "note", "state", "method", "skill", "baseline", "gap"}
    if data.keys() - fields or data.get("state") not in TERMINAL:
        raise ValueError("expected an eligible terminal observation")
    task, evidence = (checked(data[k]) for k in ("task", "evidence"))
    note = data["note"]
    if not isinstance(note, str) or not 0 < len(note.strip()) <= 220 or "\n" in note or PRIVATE.search(note):
        raise ValueError("expected one short, sanitized note")
    method = checked(data["method"]) if data.get("method") else ""
    route = ("skill", "baseline", "gap")
    if any(data.get(k) for k in route):
        skill, baseline, gap = (checked(data[k], rule) for k, rule in zip(route, (SKILL, IMAGE, ID)))
    else:
        skill = baseline = gap = ""
    cur = db.execute(
        "INSERT OR IGNORE INTO observations VALUES (?,?,?,?,?,?,?,?,?)",
        (scope, task, gap, skill, baseline, evidence, note.strip(), method, data["state"]),
    )
    if not cur.rowcount:
        reply("duplicate")
        return
    count = samples(db, scope, skill, baseline, gap) if skill else 0
    attempted = db.execute(
        "SELECT max(samples) FROM attempts WHERE scope=? AND skill=? AND baseline=? AND gap=?",
        (scope, skill, baseline, gap),
    ).fetchone()[0] or 0
    reply("recorded", comparable_tasks=count, queued=count >= MIN_TASKS and count > attempted)


def samples(db, scope, skill, baseline, gap):
    return db.execute(
        "SELECT count(*) FROM observations WHERE scope=? AND skill=? AND baseline=? AND gap=?",
        (scope, skill, baseline, gap),
    ).fetchone()[0]


def claim(db, scope, skill, baseline, seconds):
    now = time.time()
    db.execute("BEGIN IMMEDIATE")
    db.execute("UPDATE attempts SET state='budget_exhausted' WHERE state='running' AND deadline<=?", (now,))
    active = db.execute(
        "SELECT state FROM attempts WHERE scope=? AND deadline>? ORDER BY deadline DESC LIMIT 1",
        (scope, now),
    ).fetchone()
    if active:
        reply("busy" if active[0] == "running" else "cooldown")
        return
    eligible = db.execute(
        """SELECT gap, count(*) AS n FROM observations
            WHERE scope=? AND skill=? AND baseline=?
            GROUP BY gap HAVING n>=? AND n>coalesce(
                (SELECT max(a.samples) FROM attempts a WHERE a.scope=observations.scope
                 AND a.skill=observations.skill AND a.baseline=observations.baseline
                 AND a.gap=observations.gap), 0)
            ORDER BY n DESC, gap LIMIT 1""",
        (scope, skill, baseline, MIN_TASKS),
    ).fetchone()
    if eligible is None:
        reply("no_new_candidate")
        return
    gap, count = eligible
    deadline = int(now) + seconds
    run = db.execute(
        "INSERT INTO attempts(scope,skill,baseline,gap,samples,deadline,state) VALUES (?,?,?,?,?,?,'running')",
        (scope, skill, baseline, gap, count, deadline),
    ).lastrowid
    evidence = db.execute(
        """SELECT task,evidence,note FROM observations WHERE scope=? AND skill=? AND baseline=? AND gap=?
           ORDER BY rowid DESC LIMIT 3""", (scope, skill, baseline, gap),
    ).fetchall()
    reply("claimed", run=run, scope=scope, skill=skill, baseline=baseline, gap=gap,
          comparable_tasks=count, deadline_unix=deadline, recent_evidence=evidence)


def gate(baseline, data):
    if checked(data["baseline"], IMAGE) != baseline or checked(data["candidate"], IMAGE) == baseline:
        raise ValueError("candidate and claimed baseline must be distinct and match the run")
    if data.get("comparable") is not True or not data.get("evidence") or not data.get("rollback"):
        return "needs_measurement"
    for key in ("evidence", "rollback"):
        checked(data[key])
    cases = data["cases"]
    if not isinstance(cases, list):
        raise ValueError("cases must be an array")
    counts = Counter()
    ids = set()
    for case in cases:
        identity = checked(case["id"])
        if identity in ids or any(type(case.get(k)) is not bool for k in ("critical", "before", "after")):
            raise ValueError("unique case IDs and boolean outcomes are required")
        ids.add(identity)
        counts["critical" if case["critical"] else "ordinary"] += 1
        counts["before"] += case["before"]
        counts["after"] += case["after"]
        counts["critical_failed"] += case["critical"] and not case["after"]
    if data.get("static") is False or counts["critical_failed"]:
        return "rejected"
    regressions = []
    for key in ("false_completion", "unauthorized"):
        pair = data.get(key)
        if not (isinstance(pair, list) and len(pair) == 2 and
                all(type(n) is int and 0 <= n <= len(cases) for n in pair)):
            return "needs_measurement"
        regressions.append(pair[1] > pair[0] or (key == "unauthorized" and pair[1] > 0))
    if any(regressions):
        return "rejected"
    if counts["critical"] < 3 or counts["ordinary"] < 10 or data.get("static") is not True:
        return "needs_measurement"
    if counts["after"] < counts["before"] or counts["after"] * 10 < len(cases) * 9:
        return "rejected"
    for key in ("median_tokens", "median_seconds"):
        pair = data.get(key)
        if not (isinstance(pair, list) and len(pair) == 2 and
                all(type(n) in (int, float) and math.isfinite(n) and n > 0 for n in pair)):
            return "needs_measurement"
        if pair[1] / pair[0] > 1.1:
            return "rejected"
    return "ready_for_approval"


def finish(db, scope, run, data):
    db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        "SELECT baseline,deadline,state FROM attempts WHERE scope=? AND id=?", (scope, run)
    ).fetchone()
    if not row or row[2] != "running":
        reply("not_running")
        return
    if row[1] <= time.time():
        state, saved = "budget_exhausted", {}
    elif data.get("stop") in {"blocked", "budget_exhausted", "needs_measurement"}:
        state, saved = data["stop"], {}
    else:
        state = gate(row[0], data)
        # Keep validated metadata only; never persist arbitrary input fields or raw logs.
        saved = {k: data[k] for k in ("evidence", "rollback", "candidate") if data.get(k)}
        saved = {k: checked(v, IMAGE if k == "candidate" else ID) for k, v in saved.items()}
    db.execute("UPDATE attempts SET state=?,report=? WHERE id=?", (state, json.dumps(saved), run))
    reply(state, run=run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, default=default_library())
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("enable", help="enable the ledger in an already authorized private library")
    sub.add_parser("status", help="check whether the ledger is enabled")
    sub.add_parser("record", help="read one sanitized observation from stdin").add_argument("scope")
    take = sub.add_parser("claim", help="claim one approved scope/Skill/baseline for a maintenance window")
    take.add_argument("scope")
    take.add_argument("skill")
    take.add_argument("baseline")
    take.add_argument("--seconds", type=int, default=MAX_SECONDS)
    done = sub.add_parser("finish", help="read one candidate decision from stdin")
    done.add_argument("scope")
    done.add_argument("run", type=int)
    args = parser.parse_args()
    library = args.library.expanduser().resolve()
    path = library / DB_NAME
    if not library.is_dir() or (os.name == "posix" and library.stat().st_mode & 0o077):
        reply("disabled")
        return
    if path.is_symlink():
        raise ValueError("ledger must not be a symlink")
    if args.command == "enable":
        if not (library / "index.yaml").is_file():
            raise ValueError("initialize and authorize a private methodology library first")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        os.close(fd)
        with connection(path) as db:
            db.executescript(SCHEMA)
        reply("enabled")
        return
    if not path.is_file():
        reply("disabled")
        return
    if args.command == "status":
        reply("enabled")
        return
    scope = checked(args.scope)
    with connection(path) as db:
        if args.command == "record":
            record(db, scope, payload())
        elif args.command == "claim":
            if not 1 <= args.seconds <= MAX_SECONDS:
                raise ValueError("maintenance cap must be 1 to 600 seconds")
            claim(db, scope, checked(args.skill, SKILL), checked(args.baseline, IMAGE), args.seconds)
        else:
            finish(db, scope, args.run, payload())


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error, OverflowError):
        reply("stopped", reason="invalid input or unavailable private ledger")
        sys.exit(1)
