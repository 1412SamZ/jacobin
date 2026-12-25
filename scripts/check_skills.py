#!/usr/bin/env python3
"""Deterministic G1 hard gate for Jacobin skills, links, budgets, and guardrails."""

import argparse
import json
from pathlib import Path
import re
import sys

GUARDRAILS = {
    "skills/jacobin/SKILL.md": ["not_applicable", "attribution_unclear"],
    "skills/jacobin-scope/SKILL.md": ["可行性前置检查", "方法偏差记录"],
    "skills/jacobin-acceptance/SKILL.md": [
        "artifact_verified",
        "runtime_verified",
        "user_verified",
        "proxy",
    ],
    "skills/jacobin-defect/SKILL.md": ["not_reproduced", "复现率"],
}

CORE_MD_SKILLS = ("jacobin", "jacobin-scope", "jacobin-acceptance")
DEFAULT_MAX_CORE_MD_BYTES = 35000  # ~25% headroom above v0.6.0 slimmed baseline (27,993 B)
DEFAULT_MAX_CARD_LINES = 30


def estimate_tokens(byte_count: int) -> list[int]:
    """Coarse byte-ratio estimate (NOT a real tokenizer measurement)."""
    return [round(byte_count / 4), round(byte_count / 2.6)]


def check_repo(
    root: Path,
    *,
    max_core_md_bytes: int = DEFAULT_MAX_CORE_MD_BYTES,
    max_card_lines: int = DEFAULT_MAX_CARD_LINES,
) -> dict:
    errors: list[str] = []
    skill_dirs = sorted(p for p in (root / "skills").iterdir() if p.is_dir()) if (root / "skills").is_dir() else []
    pack_dirs = sorted(p for p in (root / "packs").glob("*/*") if p.is_dir()) if (root / "packs").is_dir() else []
    all_dirs = skill_dirs + pack_dirs
    if not all_dirs:
        errors.append("no skill directories found under skills/ or packs/")

    # 1. Frontmatter + openai.yaml
    for d in all_dirs:
        sm = d / "SKILL.md"
        if not sm.is_file():
            errors.append(f"missing SKILL.md: {d.relative_to(root)}")
            continue
        txt = sm.read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n", txt, re.S)
        if not m:
            errors.append(f"invalid frontmatter: {sm.relative_to(root)}")
            continue
        fm = m.group(1)
        nm = re.search(r"^name:\s*['\"]?([^'\"\n]+)['\"]?\s*$", fm, re.M)
        if not nm or nm.group(1).strip() != d.name:
            errors.append(f"frontmatter name mismatch: {sm.relative_to(root)}")
        if not re.search(r"^description:\s*.+", fm, re.M):
            errors.append(f"missing description: {sm.relative_to(root)}")
        if not (d / "agents" / "openai.yaml").is_file():
            errors.append(f"missing agents/openai.yaml: {d.relative_to(root)}")

    # 2. Manifest paths (regex fallback; zero external dependency)
    mf = root / "skills" / "jacobin" / "references" / "bundle-manifest.yaml"
    manifest_paths = 0
    if not mf.is_file():
        errors.append("missing skills/jacobin/references/bundle-manifest.yaml")
    else:
        for rel in re.findall(r"^\s*path:\s*(.+)$", mf.read_text(encoding="utf-8"), re.M):
            manifest_paths += 1
            if not (mf.parent / rel.strip()).resolve().exists():
                errors.append(f"broken manifest path: {rel.strip()}")

    # 3. Relative Markdown links (ignore fenced code blocks)
    md_files = []
    for base in (root / "README.md",):
        if base.is_file():
            md_files.append(base)
    for folder in ("skills", "packs", "tests", "pipeline"):
        p = root / folder
        if p.is_dir():
            md_files.extend(p.rglob("*.md"))
    md_files = sorted(set(md_files))
    link_count = 0
    for md in md_files:
        txt = re.sub(r"```.*?```", "", md.read_text(encoding="utf-8"), flags=re.S)
        for target in re.findall(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)", txt):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            link_count += 1
            if not (md.parent / target).resolve().exists():
                errors.append(f"broken link in {md.relative_to(root)}: {target}")

    # 4. In-memory Python compile (no __pycache__ pollution)
    py_files = []
    for folder in ("skills", "packs", "scripts", "pipeline", "tests"):
        p = root / folder
        if p.is_dir():
            py_files.extend(p.rglob("*.py"))
    py_files = sorted(set(py_files))
    for py in py_files:
        try:
            compile(py.read_text(encoding="utf-8"), str(py), "exec")
        except SyntaxError as exc:
            errors.append(f"syntax error in {py.relative_to(root)}: {exc}")

    # 5. Protected guardrails
    for rel, tokens in GUARDRAILS.items():
        fp = root / rel
        if not fp.is_file():
            errors.append(f"missing guarded file: {rel}")
            continue
        txt = fp.read_text(encoding="utf-8")
        for tok in tokens:
            if tok not in txt:
                errors.append(f"missing guardrail '{tok}' in {rel}")

    # 6. Core Markdown byte budget
    core_bytes = 0
    core_lines = 0
    core_files = 0
    for name in CORE_MD_SKILLS:
        d = root / "skills" / name
        if d.is_dir():
            for md in sorted(d.rglob("*.md")):
                raw = md.read_bytes()
                core_files += 1
                core_bytes += len(raw)
                core_lines += len(raw.decode("utf-8").splitlines())
    if core_bytes > max_core_md_bytes:
        errors.append(
            f"core markdown budget exceeded: {core_bytes} > {max_core_md_bytes} bytes"
        )

    # 7. Thin role-card line limit
    cards_dir = root / "pipeline" / "cards"
    card_count = 0
    if cards_dir.is_dir():
        for card in sorted(cards_dir.glob("*.md")):
            card_count += 1
            lines = len(card.read_text(encoding="utf-8").splitlines())
            if lines > max_card_lines:
                errors.append(
                    f"role card too long: {card.relative_to(root)} ({lines} > {max_card_lines} lines)"
                )

    # 8. Golden adversarial case schema check (missing file is a hard failure)
    golden_path = root / "tests" / "golden-cases.json"
    golden_count = 0
    if not golden_path.is_file():
        errors.append("missing tests/golden-cases.json")
    else:
        try:
            data = json.loads(golden_path.read_text(encoding="utf-8"))
            cases = data.get("cases", [])
            ids = set()
            req = {"id", "category", "prompt", "expected", "forbidden", "critical"}
            for c in cases:
                if not req.issubset(c):
                    errors.append(f"golden case missing fields: {c.get('id', '?')}")
                elif c["id"] in ids:
                    errors.append(f"duplicate golden case id: {c['id']}")
                else:
                    ids.add(c["id"])
            golden_count = len(cases)
            critical_count = sum(1 for c in cases if c.get("critical"))
            if golden_count < 8:
                errors.append(f"golden cases below minimum: {golden_count} < 8")
            if critical_count < 3:
                errors.append(f"critical golden cases below minimum: {critical_count} < 3")
        except Exception as exc:
            errors.append(f"invalid golden-cases.json: {exc}")

    return {
        "ok": not errors,
        "core_skills": len(skill_dirs),
        "optional_packs": len(pack_dirs),
        "manifest_paths": manifest_paths,
        "links_checked": link_count,
        "py_compiled": len(py_files),
        "core_md_files": core_files,
        "core_md_lines": core_lines,
        "core_md_bytes": core_bytes,
        "core_md_budget_bytes": max_core_md_bytes,
        "core_md_tok_est_range": estimate_tokens(core_bytes),
        "role_cards": card_count,
        "golden_cases": golden_count,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--max-core-md-bytes", type=int, default=DEFAULT_MAX_CORE_MD_BYTES)
    parser.add_argument("--max-card-lines", type=int, default=DEFAULT_MAX_CARD_LINES)
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    result = check_repo(
        args.root.resolve(),
        max_core_md_bytes=args.max_core_md_bytes,
        max_card_lines=args.max_card_lines,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if result["ok"] else "FAIL"
        lo, hi = result["core_md_tok_est_range"]
        print(
            f"G1={status} core_skills={result['core_skills']} packs={result['optional_packs']} "
            f"links={result['links_checked']} py={result['py_compiled']} "
            f"core_md={result['core_md_lines']}L/{result['core_md_bytes']}B "
            f"(budget {result['core_md_budget_bytes']}B, est~{lo}..{hi} tok) "
            f"cards={result['role_cards']} golden={result['golden_cases']}"
        )
        for err in result["errors"]:
            print(f"ERROR: {err}", file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
