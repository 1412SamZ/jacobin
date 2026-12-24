#!/usr/bin/env python3
"""Validate the structure and identity fields of a methodology library."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import yaml

ID_RE = re.compile(r"^(M|I|E)-[0-9]+$")
ALLOWED = {
    "methods": ("M-", {"observed", "candidate", "needs_measurement", "validated", "retired"}),
    "changes": ("I-", {"proposed", "accepted", "rejected", "needs_measurement"}),
    "experiments": ("E-", {"proposed", "running", "returned", "accepted", "rejected"}),
}


def load_yaml(path: Path):
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"expected mapping: {path}")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", help="path to .methodology")
    args = parser.parse_args()
    root = Path(args.library).expanduser().resolve()
    if not root.is_dir():
        raise SystemExit(f"library directory not found: {root}")

    index = root / "index.yaml"
    if not index.exists():
        raise SystemExit(f"missing index.yaml: {root}")
    load_yaml(index)

    seen: set[str] = set()
    checked = 0
    for folder, (prefix, statuses) in ALLOWED.items():
        directory = root / folder
        if not directory.is_dir():
            raise SystemExit(f"missing directory: {directory}")
        for path in sorted(directory.glob("*.yaml")):
            data = load_yaml(path)
            record_id = data.get("id")
            status = data.get("status")
            if not isinstance(record_id, str) or not ID_RE.fullmatch(record_id):
                raise SystemExit(f"invalid id in {path}")
            if not record_id.startswith(prefix):
                raise SystemExit(f"{path} must use {prefix} ids")
            if record_id in seen:
                raise SystemExit(f"duplicate id: {record_id}")
            if status not in statuses:
                raise SystemExit(f"invalid status for {record_id}: {status}")
            seen.add(record_id)
            checked += 1
    print(f"valid methodology library: {root} ({checked} records)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
