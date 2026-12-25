#!/usr/bin/env python3
"""Read-only diff prescreen for Android display code review.

It deliberately reports candidates only. It never assigns severity and never
scans the whole repository, so the review agent still has to verify reachability,
ownership, lifetime, synchronization, and runtime impact.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path


PATTERNS = (
    ("display_lifecycle", re.compile(r"Surface|ANativeWindow|BufferQueue|GraphicBuffer|SurfaceFlinger|hotplug|display", re.I)),
    ("buffer_sync", re.compile(r"fence|acquire|release|present|swap|wait|condition_variable", re.I)),
    ("gpu", re.compile(r"EGL|Vulkan|Vk[A-Z]|Skia|GLsync|GPU", re.I)),
    ("ipc_jni", re.compile(r"JNIEnv|jobject|AIDL|HIDL|Binder|transact|death.?recipient", re.I)),
    ("ownership_lifetime", re.compile(r"delete\s+|free\s*\(|shared_ptr|unique_ptr|weak_ptr|raw_ptr|callback|listener|thread", re.I)),
    ("copy_allocation", re.compile(r"memcpy|memmove|malloc|calloc|realloc|new\s+|resize\s*\(|push_back|emplace_back|clone|convert", re.I)),
    ("locking_wait", re.compile(r"mutex|lock_guard|unique_lock|\.lock\s*\(|\.wait\s*\(|sleep_for|join\s*\(", re.I)),
    ("bounds_cast", re.compile(r"reinterpret_cast|static_cast|operator\[|at\s*\(|size\s*\(\)|length|overflow|checked", re.I)),
)


def run_git(repo: Path, args: list[str]) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "git command failed")
    return result.stdout


def read_diff(repo: Path, base: str | None, diff_file: Path | None) -> str:
    if diff_file:
        return diff_file.read_text(encoding="utf-8", errors="replace")
    if base:
        return run_git(repo, ["diff", "--no-ext-diff", "--unified=0", base, "--", "."])
    return run_git(repo, ["diff", "--no-ext-diff", "--unified=0", "HEAD", "--", "."])


def prescreen(diff: str) -> dict:
    files: set[str] = set()
    added_lines = 0
    candidates: dict[str, dict[str, object]] = defaultdict(
        lambda: {"count": 0, "files": set()}
    )

    current_file = None
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
            files.add(current_file)
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        added_lines += 1
        for category, pattern in PATTERNS:
            if pattern.search(line[1:]):
                candidates[category]["count"] = int(candidates[category]["count"]) + 1
                if current_file:
                    candidates[category]["files"].add(current_file)  # type: ignore[union-attr]

    candidate_list = []
    for category in sorted(candidates):
        item = candidates[category]
        candidate_list.append(
            {
                "category": category,
                "count": item["count"],
                "files": sorted(item["files"]),  # type: ignore[arg-type]
            }
        )
    return {
        "changed_files": sorted(files),
        "changed_file_count": len(files),
        "added_line_count": added_lines,
        "candidates": candidate_list,
        "warning": "Candidates only; verify reachability, ownership, lifetime, synchronization, and runtime impact manually.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Git repository (default: current directory)")
    parser.add_argument("--base", help="Git diff base; default is working tree against HEAD")
    parser.add_argument("--diff-file", type=Path, help="Read a saved unified diff instead of invoking git")
    args = parser.parse_args()

    try:
        diff = read_diff(args.repo.resolve(), args.base, args.diff_file)
        result = prescreen(diff)
    except (OSError, RuntimeError) as exc:
        print(f"fast_prescreen: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
