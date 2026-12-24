#!/usr/bin/env python3
"""Validate and append one coordination event to a JSONL run log."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REQUIRED = {"schema", "event_id", "run_id", "task_id", "sender", "receiver", "event_type", "status"}
STATUSES = {"ready", "accepted", "rejected", "blocked", "failed", "superseded", "not_applicable"}


def validate(event: dict[str, Any]) -> None:
    missing = sorted(REQUIRED - event.keys())
    if missing:
        raise ValueError("missing required fields: " + ", ".join(missing))
    if event["schema"] != "agent-event/v1":
        raise ValueError("schema must be agent-event/v1")
    if event["status"] not in STATUSES:
        raise ValueError("invalid status: " + str(event["status"]))
    if not all(isinstance(event[field], str) and event[field] for field in REQUIRED):
        raise ValueError("required fields must be non-empty strings")
    if not isinstance(event.get("facts", []), list):
        raise ValueError("facts must be a list")
    if not isinstance(event.get("artifacts", []), list):
        raise ValueError("artifacts must be a list")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event", type=Path, help="JSON file containing one event object")
    parser.add_argument("--log", type=Path, required=True, help="JSONL output path")
    args = parser.parse_args()
    event = json.loads(args.event.read_text(encoding="utf-8"))
    if not isinstance(event, dict):
        raise ValueError("event JSON must be an object")
    validate(event)
    event.setdefault("created_at", datetime.now(timezone.utc).isoformat())
    args.log.parent.mkdir(parents=True, exist_ok=True)
    with args.log.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
    print(json.dumps({"recorded": event["event_id"], "log": str(args.log)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
