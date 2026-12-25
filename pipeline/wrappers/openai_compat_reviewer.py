#!/usr/bin/env python3
"""Optional stdlib-only OpenAI-compatible blind reviewer (Kimi / GLM / DeepSeek).

Exits non-zero cleanly when the provider API key is absent so orchestrator.py
automatically skips to the next reviewer in the fallback chain.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.request

PROVIDERS = {
    "kimi": {
        "keys": ("KIMI_API_KEY", "MOONSHOT_API_KEY"),
        "base_url": "https://api.moonshot.cn/v1",
        "model": "moonshot-v1-32k",
    },
    "glm": {
        "keys": ("GLM_API_KEY", "ZHIPU_API_KEY"),
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "model": "glm-4-plus",
    },
    "deepseek": {
        "keys": ("DEEPSEEK_API_KEY",),
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
    },
}


def read_env_or_file(val_env: str, file_env: str, default: str = "") -> str:
    fpath = os.environ.get(file_env, "")
    if fpath and Path(fpath).is_file():
        return Path(fpath).read_text(encoding="utf-8")
    return os.environ.get(val_env, default)


def build_prompt() -> str:
    card_path = os.environ.get("JACOBIN_ROLE_CARD", "")
    card = Path(card_path).read_text(encoding="utf-8") if (card_path and Path(card_path).is_file()) else ""
    title = os.environ.get("JACOBIN_ISSUE_TITLE", "")
    body = read_env_or_file("JACOBIN_ISSUE_BODY", "JACOBIN_ISSUE_BODY_FILE")
    g1 = read_env_or_file("JACOBIN_G1_OUTPUT", "JACOBIN_G1_FILE", "none")
    diff = read_env_or_file("JACOBIN_DIFF", "JACOBIN_DIFF_FILE")
    return (
        f"{card}\n\n"
        "## Blind Review Verdict Contract\n"
        "- First non-empty line MUST be strictly APPROVE or REQUEST_CHANGES.\n"
        "- Follow with at most 5 bullets: severity | file:line | issue | counterexample | minimal fix.\n"
        "- Optionally append one final line when a clear defect pattern exists: gap=<short-kebab-slug> | owner=business|skill|unclear.\n\n"
        f"## Change / Issue\nTitle: {title}\nBody:\n{body}\n\n"
        f"## G1 Gate Output\n{g1}\n\n"
        f"## Git Diff\n{diff}\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=sorted(PROVIDERS), required=True)
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args(argv)

    cfg = PROVIDERS[args.provider]
    api_key = next((os.environ[k] for k in cfg["keys"] if os.environ.get(k)), "")
    if not api_key:
        print(f"SKIP: missing API key for {args.provider} ({'/'.join(cfg['keys'])})", file=sys.stderr)
        return 1

    base_url = (args.base_url or os.environ.get(f"{args.provider.upper()}_BASE_URL") or cfg["base_url"]).rstrip("/")
    model = args.model or os.environ.get(f"{args.provider.upper()}_MODEL") or cfg["model"]

    payload = {
        "model": model,
        "temperature": 0,
        "messages": [{"role": "user", "content": build_prompt()}],
    }
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=args.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        usage_file = os.environ.get("JACOBIN_USAGE_FILE", "")
        usage = data.get("usage") if isinstance(data, dict) else None
        if usage_file and isinstance(usage, dict):
            tin = usage.get("prompt_tokens")
            tout = usage.get("completion_tokens")
            if (
                isinstance(tin, int) and not isinstance(tin, bool) and tin >= 0
                and isinstance(tout, int) and not isinstance(tout, bool) and tout >= 0
            ):
                try:
                    Path(usage_file).write_text(
                        json.dumps({"tokens_in": tin, "tokens_out": tout, "source": "api_usage"}),
                        encoding="utf-8",
                    )
                except OSError:
                    pass
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("empty or non-string review content")
    except (urllib.error.URLError, TimeoutError, OSError, KeyError, IndexError, TypeError, ValueError) as exc:
        print(f"ERROR: {args.provider} review request failed: {exc}", file=sys.stderr)
        return 1

    print(content.strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
