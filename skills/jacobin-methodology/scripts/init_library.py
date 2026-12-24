#!/usr/bin/env python3
"""Create an empty methodology library after the user has authorized a path."""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="parent directory in which .methodology is created")
    args = parser.parse_args()

    root = Path(args.path).expanduser().resolve() / ".methodology"
    if root.exists():
        raise SystemExit(f"refusing to overwrite existing library: {root}")

    for relative in ("methods", "changes", "experiments", "retired"):
        (root / relative).mkdir(parents=True, exist_ok=False)
    (root / "index.yaml").write_text(
        "version: 1\nmethods: []\nlast_updated: unknown\n", encoding="utf-8"
    )
    print(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
