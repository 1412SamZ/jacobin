import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHECK_SCRIPT = ROOT / "scripts" / "check_skills.py"
ORCH_SCRIPT = ROOT / "pipeline" / "orchestrator.py"


def make_temp_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    for item in ("skills", "packs", "scripts", "pipeline", "tests"):
        shutil.copytree(ROOT / item, repo / item, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT / "README.md", repo / "README.md")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "baseline"], cwd=repo, check=True, capture_output=True)
    return repo


class GateAndPipelineTest(unittest.TestCase):
    def test_check_skills_passes_on_repo(self):
        res = subprocess.run([sys.executable, "-B", str(CHECK_SCRIPT), "--json"], text=True, capture_output=True)
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        data = json.loads(res.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["golden_cases"], 8)
        self.assertEqual(data["role_cards"], 2)

    def test_check_skills_rejects_deleted_guardrail_and_budget_bloat(self):
        with tempfile.TemporaryDirectory() as td:
            repo = make_temp_repo(Path(td))
            acc = repo / "skills" / "jacobin-acceptance" / "SKILL.md"
            acc.write_text(acc.read_text(encoding="utf-8").replace("user_verified", "removed"), encoding="utf-8")
            res = subprocess.run([sys.executable, "-B", str(CHECK_SCRIPT), "--root", str(repo)], text=True, capture_output=True)
            self.assertEqual(res.returncode, 1)
            self.assertIn("user_verified", res.stderr)

            # Budget check
            res2 = subprocess.run(
                [sys.executable, "-B", str(CHECK_SCRIPT), "--root", str(repo), "--max-core-md-bytes", "1000"],
                text=True,
                capture_output=True,
            )
            self.assertEqual(res2.returncode, 1)
            self.assertIn("budget exceeded", res2.stderr)

            # Deleting golden-cases.json must fail G1 (no silent skip)
            (repo / "tests" / "golden-cases.json").unlink()
            res3 = subprocess.run(
                [sys.executable, "-B", str(CHECK_SCRIPT), "--root", str(repo)],
                text=True,
                capture_output=True,
            )
            self.assertEqual(res3.returncode, 1)
            self.assertIn("missing tests/golden-cases.json", res3.stderr)

    def test_enqueue_dedup_and_wip_limit(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "state"
            def enq(key):
                return json.loads(subprocess.check_output(
                    [sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "enqueue", key, "--title", key, "--max-wip", "2"],
                    text=True,
                ))
            self.assertEqual(enq("iss-1")["status"], "queued")
            self.assertEqual(enq("iss-1")["status"], "duplicate")
            self.assertEqual(enq("iss-2")["status"], "queued")
            self.assertEqual(enq("iss-3")["status"], "wip_limit")

    def test_enqueue_gh_read_only_and_dedup(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            state = tmp / "state"
            fake_gh = tmp / "fake_gh.py"
            fake_gh.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "assert sys.argv[1:3] == ['issue', 'view'], sys.argv\n"
                "print(json.dumps({'number': 42, 'title': 'Owner issue', 'body': 'Fix wording'}))\n",
                encoding="utf-8",
            )
            fake_gh.chmod(0o755)
            out1 = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "enqueue-gh", "42", "--gh-bin", str(fake_gh),
            ], text=True))
            out2 = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "enqueue-gh", "42", "--gh-bin", str(fake_gh),
            ], text=True))
            self.assertEqual(out1, {"status": "queued", "issue_key": "gh-42"})
            self.assertEqual(out2["status"], "duplicate")

    def test_g1_failure_short_circuits_before_reviewer(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = make_temp_repo(tmp)
            state = tmp / "state"
            wt_root = tmp / "worktrees"
            marker = tmp / "reviewer_called"
            worker = [sys.executable, "-c", (
                "from pathlib import Path; import os; "
                "p=Path(os.environ['JACOBIN_WORKTREE'])/'skills/jacobin-acceptance/SKILL.md'; "
                "p.write_text(p.read_text(encoding='utf-8').replace('user_verified','deleted'), encoding='utf-8')"
            )]
            reviewers = [{
                "name": "rv", "model": "other-model",
                "cmd": [sys.executable, "-c", f"from pathlib import Path; Path({str(marker)!r}).write_text('called'); print('APPROVE')"],
            }]
            subprocess.check_call([sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "enqueue", "iss-g1", "--title", "break guardrail"], stdout=subprocess.DEVNULL)
            out = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "run", "iss-g1",
                "--repo", str(repo), "--worktree-root", str(wt_root),
                "--worker-model", "worker-model", "--worker-cmd-json", json.dumps(worker),
                "--reviewers-json", json.dumps(reviewers),
            ], text=True))
            self.assertEqual(out["state"], "blocked")
            self.assertEqual(out["reason"], "gate_g1_failed")
            self.assertFalse(marker.exists(), "Reviewer must not run when G1 fails")

    def test_fallback_reviewer_retry_then_draft_pr_and_watch_events(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = make_temp_repo(tmp)
            state = tmp / "state"
            wt_root = tmp / "worktrees"
            events = tmp / "events.jsonl"
            worker = [sys.executable, "-c", (
                "from pathlib import Path; import os; "
                "p=Path(os.environ['JACOBIN_WORKTREE'])/'README.md'; "
                "p.write_text(p.read_text(encoding='utf-8')+'\\nNote round '+os.environ['JACOBIN_ROUND']+'\\n', encoding='utf-8')"
            )]
            reviewers = [
                {"name": "same", "model": "model-w", "cmd": [sys.executable, "-c", "print('APPROVE')"]},
                {"name": "down", "model": "model-a", "cmd": [sys.executable, "-c", "raise SystemExit(2)"]},
                {"name": "fb", "model": "model-b", "cmd": [sys.executable, "-c", (
                    "import os; assert 'G1=PASS' in os.environ['JACOBIN_G1_OUTPUT']; "
                    "print('REQUEST_CHANGES' if os.environ['JACOBIN_ROUND']=='1' else 'APPROVE')"
                )]},
            ]
            subprocess.check_call([sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "--events-jsonl", str(events), "enqueue", "iss-ok", "--title", "small doc note"], stdout=subprocess.DEVNULL)
            out = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "--events-jsonl", str(events), "run", "iss-ok",
                "--repo", str(repo), "--worktree-root", str(wt_root),
                "--worker-model", "model-w", "--worker-cmd-json", json.dumps(worker),
                "--reviewers-json", json.dumps(reviewers),
            ], text=True))
            self.assertEqual(out["state"], "draft_pr")
            self.assertEqual(out["rounds"], 2)
            self.assertEqual(out["reviewer"], "fb:model-b")
            self.assertEqual(out["g2_status"], "needs_measurement")
            self.assertTrue(Path(out["patch_path"]).is_file())
            ev_lines = [json.loads(x) for x in events.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(ev_lines[-1]["v"], 1)
            self.assertEqual(ev_lines[-1]["issue_key"], "iss-ok")
            self.assertEqual(ev_lines[-1]["state"], "draft_pr")
            self.assertNotIn("activity", ev_lines[-1])
            self.assertIn("gate_g1", [e["state"] for e in ev_lines])
            # Main checkout stays untouched
            self.assertNotIn("Note round", (repo / "README.md").read_text(encoding="utf-8"))

    def test_report_issue_redacts_and_defaults_to_dry_run(self):
        script = ROOT / "pipeline" / "report_issue.py"
        fake_gh = Path(tempfile.mkdtemp()) / "should_not_run.py"
        fake_gh.write_text("#!/usr/bin/env python3\nimport sys\nsys.exit(99)\n", encoding="utf-8")
        fake_gh.chmod(0o755)
        try:
            out = subprocess.check_output([
                sys.executable, "-B", str(script),
                "--title", "Leak test for /Users/alice/secret/repo",
                "--skill", "jacobin-scope",
                "--gap", "Token sk-1234567890abcdefghijklmnop and mail alice@example.com",
                "--evidence", "Bearer abcdefghijklmnop123456 and ghp_1234567890abcdef123456",
                "--counterexample", "Solo prototype blocked at /home/bob/work",
                "--gh-bin", str(fake_gh),
            ], text=True)
            self.assertIn("DRY-RUN", out)
            for secret in [
                "/Users/alice/secret/repo",
                "/home/bob/work",
                "sk-1234567890abcdefghijklmnop",
                "alice@example.com",
                "abcdefghijklmnop123456",
                "ghp_1234567890abcdef123456",
            ]:
                self.assertNotIn(secret, out)
            self.assertIn("[REDACTED_PATH]", out)
            self.assertIn("[REDACTED_API_KEY]", out)
            self.assertIn("[REDACTED_GH_TOKEN]", out)
            self.assertIn("[REDACTED_EMAIL]", out)
        finally:
            fake_gh.unlink(missing_ok=True)
            fake_gh.parent.rmdir()

    def test_untracked_file_captured_and_case_insensitive_model_skip(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = make_temp_repo(tmp)
            state = tmp / "state"
            wts = tmp / "wts"
            worker = tmp / "worker_new_file.py"
            worker.write_text(
                "#!/usr/bin/env python3\n"
                "from pathlib import Path\n"
                "import os\n"
                "(Path(os.environ['JACOBIN_WORKTREE']) / 'docs_new.md').write_text('# Brand new doc\\n', encoding='utf-8')\n",
                encoding="utf-8",
            )
            worker.chmod(0o755)
            same_model_rev = tmp / "same_rev.py"
            same_model_rev.write_text("#!/usr/bin/env python3\nimport sys\nsys.exit(42)\n", encoding="utf-8")
            same_model_rev.chmod(0o755)
            cross_rev = tmp / "cross_rev.py"
            cross_rev.write_text(
                "#!/usr/bin/env python3\n"
                "import os\n"
                "from pathlib import Path\n"
                "diff_path = Path(os.environ['JACOBIN_DIFF_FILE'])\n"
                "assert 'docs_new.md' in diff_path.read_text(encoding='utf-8'), 'untracked file missing from diff file'\n"
                "print('APPROVE')\n",
                encoding="utf-8",
            )
            cross_rev.chmod(0o755)

            subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "enqueue", "iss-newfile", "--title", "Add new doc",
            ], text=True)
            out = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "run", "iss-newfile", "--repo", str(repo), "--worktree-root", str(wts),
                "--worker-model", "Codex",
                "--worker-cmd-json", json.dumps([str(worker)]),
                "--reviewers-json", json.dumps([
                    {"name": "skip-case", "model": "codex", "cmd": [str(same_model_rev)]},
                    {"name": "cross", "model": "gemini", "cmd": [str(cross_rev)]},
                ]),
            ], text=True))
            self.assertEqual(out["state"], "draft_pr")
            self.assertEqual(out["reviewer"], "cross:gemini")
            self.assertIn("docs_new.md", Path(out["patch_path"]).read_text(encoding="utf-8"))

    def test_review_exceeds_two_retry_rounds_blocks(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = make_temp_repo(tmp)
            state = tmp / "state"
            wt_root = tmp / "worktrees"
            worker = [sys.executable, "-c", (
                "from pathlib import Path; import os; "
                "p=Path(os.environ['JACOBIN_WORKTREE'])/'README.md'; "
                "p.write_text(p.read_text(encoding='utf-8')+'\\nTry '+os.environ['JACOBIN_ROUND']+'\\n', encoding='utf-8')"
            )]
            reviewers = [{"name": "strict", "model": "model-b", "cmd": [sys.executable, "-c", "print('REQUEST_CHANGES')"]}]
            subprocess.check_call([sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "enqueue", "iss-loop", "--title", "loop test"], stdout=subprocess.DEVNULL)
            out = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "run", "iss-loop",
                "--repo", str(repo), "--worktree-root", str(wt_root),
                "--worker-model", "model-w", "--worker-cmd-json", json.dumps(worker),
                "--reviewers-json", json.dumps(reviewers),
            ], text=True))
            self.assertEqual(out["state"], "blocked")
            self.assertEqual(out["reason"], "review_rounds_exceeded")
            self.assertEqual(out["rounds"], 3)

    def test_universal_cards_and_review_diff_on_business_repo(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            biz = tmp / "biz-app"
            biz.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=biz, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=biz, check=True)
            subprocess.run(["git", "config", "user.name", "Test User"], cwd=biz, check=True)
            (biz / "net.py").write_text("def connect():\n    return 'v1'\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=biz, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=biz, check=True, capture_output=True)

            # Custom external Skill reviewer card + worker card (not inside biz-app!)
            ext_worker_card = tmp / "ext-worker.md"
            ext_worker_card.write_text("# Custom Business Worker Card\n", encoding="utf-8")
            ext_rev_card = tmp / "ext-reviewer.md"
            ext_rev_card.write_text("# Custom Connectivity Skill Card\n", encoding="utf-8")
            g1_file = tmp / "g1.txt"
            g1_file.write_text("UNIT_TESTS=PASS\n", encoding="utf-8")

            worker = [sys.executable, "-c", (
                "from pathlib import Path; import os; "
                "assert Path(os.environ['JACOBIN_ROLE_CARD']).name == 'ext-worker.md'; "
                "p = Path(os.environ['JACOBIN_WORKTREE']) / 'net.py'; "
                "p.write_text('def connect():\\n    return \"v2\"\\n', encoding='utf-8')"
            )]
            rv_cmd = [sys.executable, "-c", (
                "from pathlib import Path; import os; "
                "assert Path(os.environ['JACOBIN_ROLE_CARD']).name == 'ext-reviewer.md'; "
                "assert 'v2' in Path(os.environ['JACOBIN_DIFF_FILE']).read_text(encoding='utf-8'); "
                "print('APPROVE\\n- P2 | net.py:2 | ok | none | none')"
            )]

            state = tmp / "state"
            wts = tmp / "wts"
            subprocess.check_call([sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "enqueue", "biz-1", "--title", "Speed up connect"], stdout=subprocess.DEVNULL)
            out_run = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "run", "biz-1",
                "--repo", str(biz), "--worktree-root", str(wts),
                "--worker-model", "gemini",
                "--worker-card", str(ext_worker_card),
                "--reviewer-card", str(ext_rev_card),
                "--g1-cmd-json", json.dumps([sys.executable, "-c", "print('G1=OK')"]),
                "--worker-cmd-json", json.dumps(worker),
                "--reviewers-json", json.dumps([{"name": "codex", "model": "codex", "cmd": rv_cmd}]),
            ], text=True))
            self.assertEqual(out_run["state"], "draft_pr")
            self.assertEqual(out_run["reviewer"], "codex:codex")

            # Standalone review-diff on a feature branch commit
            subprocess.run(["git", "checkout", "-b", "feat/net-v2"], cwd=biz, check=True, capture_output=True)
            (biz / "net.py").write_text("def connect():\n    return 'v2'\n", encoding="utf-8")
            subprocess.run(["git", "commit", "-am", "v2"], cwd=biz, check=True, capture_output=True)
            out_diff = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "review-diff",
                "--repo", str(biz), "--base-ref", "main", "--title", "Review net v2",
                "--author-model", "gemini",
                "--reviewer-card", str(ext_rev_card),
                "--g1-output-file", str(g1_file),
                "--reviewers-json", json.dumps([{"name": "codex", "model": "codex", "cmd": rv_cmd}]),
            ], text=True))
            self.assertEqual(out_diff["state"], "reviewed")
            self.assertEqual(out_diff["verdict"], "APPROVE")
            self.assertEqual(out_diff["reviewer"], "codex:codex")

    def test_run_batch_isolated_parallel_worktrees(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = make_temp_repo(tmp)
            state = tmp / "state"
            wts = tmp / "wts"
            worker = [sys.executable, "-c", (
                "from pathlib import Path; import os, time; "
                "k = os.environ['JACOBIN_ISSUE_KEY']; "
                "time.sleep(0.2); "
                "(Path(os.environ['JACOBIN_WORKTREE']) / f'note_{k}.md').write_text(f'# {k}\\n', encoding='utf-8')"
            )]
            reviewers = [{"name": "rv", "model": "other-model", "cmd": [sys.executable, "-c", "print('APPROVE')"]}]
            for k in ("par-1", "par-2"):
                subprocess.check_call([sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "enqueue", k, "--title", k, "--max-wip", "4"], stdout=subprocess.DEVNULL)
            out = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "run-batch", "par-1", "par-2",
                "--repo", str(repo), "--worktree-root", str(wts),
                "--max-workers", "2",
                "--worker-model", "gemini", "--worker-cmd-json", json.dumps(worker),
                "--g1-cmd-json", json.dumps([sys.executable, "-c", "print('G1=OK')"]),
                "--reviewers-json", json.dumps(reviewers),
            ], text=True))
            self.assertEqual(out["state"], "completed")
            self.assertEqual(out["max_workers"], 2)
            self.assertEqual([r["state"] for r in out["results"]], ["draft_pr", "draft_pr"])
            self.assertNotEqual(out["results"][0]["patch_path"], out["results"][1]["patch_path"])
            self.assertIn("note_par-1.md", Path(out["results"][0]["patch_path"]).read_text(encoding="utf-8"))
            self.assertIn("note_par-2.md", Path(out["results"][1]["patch_path"]).read_text(encoding="utf-8"))

    def test_poll_gh_dry_run_and_execute_with_opt_in_draft_pr(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            state = tmp / "state"
            wts = tmp / "wts"
            bare = tmp / "origin.git"
            subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
            repo = make_temp_repo(tmp)
            subprocess.run(["git", "remote", "add", "origin", str(bare)], cwd=repo, check=True)
            subprocess.run(["git", "push", "-u", "origin", "main"], cwd=repo, check=True, capture_output=True)

            fake_gh = tmp / "fake_gh.py"
            fake_gh.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "if sys.argv[1:3] == ['issue', 'list']:\n"
                "    print(json.dumps([{'number': 77, 'title': 'Auto PR test', 'body': 'Add note'}]))\n"
                "elif sys.argv[1:3] == ['pr', 'create']:\n"
                "    assert '--draft' in sys.argv\n"
                "    print('https://github.com/example/repo/pull/77')\n"
                "else:\n"
                "    sys.exit(2)\n",
                encoding="utf-8",
            )
            fake_gh.chmod(0o755)
            worker = [sys.executable, "-c", "from pathlib import Path; import os; (Path(os.environ['JACOBIN_WORKTREE'])/'auto77.md').write_text('# 77\\n', encoding='utf-8')"]
            reviewers = [{"name": "codex", "model": "codex", "cmd": [sys.executable, "-c", "print('APPROVE')"]}]

            # Default mode is dry-run (does not enqueue or push)
            dry = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "poll-gh", "--repo", str(repo), "--worktree-root", str(wts),
                "--label", "auto", "--gh-bin", str(fake_gh),
            ], text=True))
            self.assertEqual(dry["mode"], "dry_run")
            self.assertEqual(dry["would_enqueue"], ["gh-77"])

            # Explicit --execute --open-draft-pr runs worker, pushes branch, opens Draft PR
            exe = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "poll-gh", "--repo", str(repo), "--worktree-root", str(wts),
                "--label", "auto", "--gh-bin", str(fake_gh),
                "--execute", "--open-draft-pr",
                "--worker-model", "gemini", "--worker-cmd-json", json.dumps(worker),
                "--g1-cmd-json", json.dumps([sys.executable, "-c", "print('G1=OK')"]),
                "--reviewers-json", json.dumps(reviewers),
            ], text=True))
            self.assertEqual(exe["mode"], "execute")
            self.assertEqual(exe["batch"]["results"][0]["draft_pr_url"], "https://github.com/example/repo/pull/77")

            # Second poll deduplicates gh-77 cleanly
            second = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "poll-gh", "--repo", str(repo), "--worktree-root", str(wts),
                "--label", "auto", "--gh-bin", str(fake_gh), "--execute",
            ], text=True))
            self.assertEqual(second["enqueued"], [])
            self.assertEqual(second["skipped"], ["gh-77"])

    def test_optional_reviewers_skip_when_missing_and_openai_compat_works(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import os
        import threading

        # 1) default-reviewers.json keeps codex primary and lists optional fallbacks
        cfg = json.loads((ROOT / "pipeline" / "default-reviewers.json").read_text(encoding="utf-8"))
        self.assertEqual([r["model"] for r in cfg], ["codex", "claude", "kimi", "glm", "deepseek"])

        # 2) claude_reviewer.sh and antigravity_worker.sh cleanly skip when CLIs are absent
        res_claude = subprocess.run(
            ["bash", str(ROOT / "pipeline" / "wrappers" / "claude_reviewer.sh")],
            env={"PATH": "/usr/bin:/bin", "JACOBIN_ISSUE_TITLE": "t"},
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(res_claude.returncode, 0)
        self.assertIn("SKIP", res_claude.stderr)
        res_ag = subprocess.run(
            ["bash", str(ROOT / "pipeline" / "wrappers" / "antigravity_worker.sh")],
            env={
                "PATH": "/usr/bin:/bin",
                "JACOBIN_WORKTREE": str(ROOT),
                "JACOBIN_ROLE_CARD": str(ROOT / "pipeline" / "cards" / "worker.md"),
                "JACOBIN_ISSUE_TITLE": "t",
            },
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(res_ag.returncode, 0)
        self.assertIn("SKIP", res_ag.stderr)

        # 3) openai_compat_reviewer.py skips cleanly when API key is missing
        helper = ROOT / "pipeline" / "wrappers" / "openai_compat_reviewer.py"
        clean_env = {k: v for k, v in os.environ.items() if "API_KEY" not in k}
        clean_env["JACOBIN_ISSUE_TITLE"] = "t"
        res_miss = subprocess.run(
            [sys.executable, "-B", str(helper), "--provider", "deepseek"],
            env=clean_env,
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(res_miss.returncode, 0)
        self.assertIn("SKIP", res_miss.stderr)

        # 4) openai_compat_reviewer.py returns parsed APPROVE against a mock loopback server
        class _Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                body = json.dumps({"choices": [{"message": {"content": "APPROVE\n- P2 | a.py:1 | ok | none | none"}}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                pass

        srv = HTTPServer(("127.0.0.1", 0), _Handler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            env = {**clean_env, "KIMI_API_KEY": "test-dummy", "JACOBIN_ISSUE_TITLE": "Test", "JACOBIN_DIFF": "+x=1"}
            res_ok = subprocess.run(
                [sys.executable, "-B", str(helper), "--provider", "kimi", "--base-url", f"http://127.0.0.1:{port}/v1"],
                env=env,
                text=True,
                capture_output=True,
            )
            self.assertEqual(res_ok.returncode, 0, res_ok.stderr)
            self.assertTrue(res_ok.stdout.startswith("APPROVE"))
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
