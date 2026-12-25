#!/usr/bin/env python3
"""
Optional, redaction-first helper to draft a GitHub Issue for a Jacobin gap.

Default mode is --dry-run (prints the redacted draft and never calls GitHub).
Only passing --submit explicitly invokes `gh issue create`.
Owner-filed Issues remain the default workflow; do not run --submit silently
from unattended hooks against public repositories.
"""

import argparse
import re
import subprocess
import sys

REDACTION_RULES = [
    (re.compile(r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{16,}"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"sk-[A-Za-z0-9_-]{16,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{12,}"), "Bearer [REDACTED]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
    (re.compile(r"/(?:Users|home)/[^\s\"'`:;,)]+"), "[REDACTED_PATH]"),
]


def redact(text: str) -> str:
    out = text
    for pattern, replacement in REDACTION_RULES:
        out = pattern.sub(replacement, out)
    return out


def build_issue_body(
    *,
    skill: str,
    gap: str,
    evidence: str,
    counterexample: str,
    sample_count: str,
    scope_note: str,
) -> str:
    body = f"""## Observed Skill Gap

- **Target Skill**: `{skill}`
- **Sample count / boundary**: {sample_count} (treat `n=1` as `candidate`, not a universal rule)
- **Context**: {scope_note}

### Fact / Evidence (redacted)
{evidence}

### Concrete Failure / Counterexample
{counterexample}

### Summary
{gap}

### Non-goals / Guardrails to Preserve
- Keep feasibility preflight, method-deviation records, `artifact_verified` / `runtime_verified` / `user_verified` separation, proxy honesty, and Bug reproduction budgets intact.
- Do not add unrequested dependencies or auto-merge behavior.
"""
    return redact(body).strip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Draft (or explicitly submit) a redacted Jacobin Issue.")
    parser.add_argument("--title", required=True)
    parser.add_argument("--skill", default="jacobin")
    parser.add_argument("--gap", required=True)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--counterexample", required=True)
    parser.add_argument("--sample-count", default="n=1 (candidate)")
    parser.add_argument("--scope-note", default="general engineering task")
    parser.add_argument("--repo", help="Optional owner/repo passed to gh issue create")
    parser.add_argument("--label", default="needs-triage")
    parser.add_argument("--gh-bin", default="gh")
    parser.add_argument(
        "--submit",
        action="store_true",
        help="Explicitly call `gh issue create`. Without this flag, runs in --dry-run mode.",
    )
    args = parser.parse_args(argv)

    title = redact(args.title)
    body = build_issue_body(
        skill=redact(args.skill),
        gap=args.gap,
        evidence=args.evidence,
        counterexample=args.counterexample,
        sample_count=redact(args.sample_count),
        scope_note=redact(args.scope_note),
    )

    if not args.submit:
        print("# DRY-RUN (not submitted; pass --submit explicitly to call gh issue create)")
        print(f"Title: {title}")
        print(f"Label: {args.label}")
        print()
        print(body, end="")
        return 0

    cmd = [args.gh_bin, "issue", "create", "--title", title, "--body", body, "--label", args.label]
    if args.repo:
        cmd.extend(["--repo", args.repo])
    result = subprocess.run(cmd, check=False)
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
