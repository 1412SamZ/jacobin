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
                body = json.dumps({
                    "choices": [{"message": {"content": "APPROVE\n- P2 | a.py:1 | ok | none | none\ngap=style-nit | owner=business"}}],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 35},
                }).encode("utf-8")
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
            with tempfile.TemporaryDirectory() as td:
                usage_path = Path(td) / "usage.json"
                env = {
                    **clean_env,
                    "KIMI_API_KEY": "test-dummy",
                    "JACOBIN_ISSUE_TITLE": "Test",
                    "JACOBIN_DIFF": "+x=1",
                    "JACOBIN_USAGE_FILE": str(usage_path),
                }
                res_ok = subprocess.run(
                    [sys.executable, "-B", str(helper), "--provider", "kimi", "--base-url", f"http://127.0.0.1:{port}/v1"],
                    env=env,
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(res_ok.returncode, 0, res_ok.stderr)
                self.assertTrue(res_ok.stdout.startswith("APPROVE"))
                self.assertIn("gap=style-nit | owner=business", res_ok.stdout)
                usage = json.loads(usage_path.read_text(encoding="utf-8"))
                self.assertEqual(usage, {"tokens_in": 120, "tokens_out": 35, "source": "api_usage"})
        finally:
            srv.shutdown()
            srv.server_close()

    def test_usage_gap_recording_and_legacy_migration(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            # 1) Legacy DB without PR #7 columns upgrades cleanly
            legacy_state = tmp / "legacy"
            legacy_state.mkdir()
            db_path = legacy_state / "pipeline.sqlite3"
            old_db = sqlite3.connect(db_path)
            old_db.execute(
                "CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, issue_key TEXT NOT NULL UNIQUE, "
                "title TEXT NOT NULL, body TEXT NOT NULL, state TEXT NOT NULL, round INTEGER NOT NULL DEFAULT 0, "
                "worktree_path TEXT, branch TEXT, reviewer_used TEXT, g2_status TEXT NOT NULL DEFAULT 'needs_measurement', "
                "block_reason TEXT, patch_path TEXT, updated_at REAL NOT NULL)"
            )
            old_db.commit()
            old_db.close()

            st = json.loads(subprocess.check_output(
                [sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(legacy_state), "status"],
                text=True,
            ))
            self.assertEqual(st, [])

            # 2) Run with worker (no usage -> unknown) + reviewer (api_usage -> partial) + gap metadata
            repo = make_temp_repo(tmp)
            state = tmp / "state"
            wts = tmp / "wts"
            worker = tmp / "worker.py"
            worker.write_text(
                "#!/usr/bin/env python3\n"
                "import os; from pathlib import Path\n"
                "p = Path(os.environ['JACOBIN_WORKTREE']) / 'README.md'\n"
                "p.write_text(p.read_text(encoding='utf-8') + '\\nEdit\\n', encoding='utf-8')\n",
                encoding="utf-8",
            )
            worker.chmod(0o755)
            rev = tmp / "rev.py"
            rev.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os; from pathlib import Path\n"
                "Path(os.environ['JACOBIN_USAGE_FILE']).write_text(json.dumps({'tokens_in': 200, 'tokens_out': 50, 'source': 'api_usage'}), encoding='utf-8')\n"
                "print('APPROVE\\n- P2 | README.md:1 | ok | none | none\\ngap=missing-doc-note | owner=skill')\n",
                encoding="utf-8",
            )
            rev.chmod(0o755)
            subprocess.check_call(
                [sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "enqueue", "iss-meta", "--title", "Meta test"],
                stdout=subprocess.DEVNULL,
            )
            out = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "run", "iss-meta",
                "--repo", str(repo), "--worktree-root", str(wts),
                "--worker-model", "antigravity", "--worker-cmd-json", json.dumps([str(worker)]),
                "--reviewers-json", json.dumps([{"name": "codex-rv", "model": "codex", "cmd": [str(rev)]}]),
            ], text=True))
            self.assertEqual(out["state"], "draft_pr")
            self.assertEqual(out["gap"], "missing-doc-note")
            self.assertEqual(out["owner"], "skill")
            self.assertEqual(out["tokens_in"], 200)
            self.assertEqual(out["tokens_out"], 50)
            self.assertEqual(out["token_source"], "partial")
            self.assertGreaterEqual(out["wall_ms"], 0)

    def test_retro_check_pr_sync_gap_clusters_and_batch_threshold(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            state = tmp / "state"
            subprocess.check_call(
                [sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "status"],
                stdout=subprocess.DEVNULL,
            )
            db = sqlite3.connect(state / "pipeline.sqlite3")
            now = 1_700_000_000.0
            rows = [
                # open PR -> must be ignored!
                ("pr-open", "Open draft", "SECRET_BODY_DO_NOT_LEAK", "draft_pr", 1, "r", "needs_measurement", "", "", "wrong-pr-base", "skill", "https://example.test/pr/1", "open", 100, None, None, "unknown", now),
                # merged (positive) + closed (negative) with same gap+owner (2 total < 3)
                ("pr-merged", "Merged PR", "secret", "draft_pr", 1, "r", "needs_measurement", "", "", "wrong-pr-base", "skill", "https://example.test/pr/2", "open", 120, 100, 20, "api_usage", now),
                ("pr-closed", "Closed PR", "secret", "draft_pr", 2, "r", "needs_measurement", "", "", "wrong-pr-base", "skill", "https://example.test/pr/3", "open", 150, None, None, "unknown", now),
                # same gap but DIFFERENT owner (business) -> must NOT mix with skill!
                ("biz-1", "Biz bug", "secret", "blocked", 3, "r", "needs_measurement", "review_rounds_exceeded:3", "", "wrong-pr-base", "business", "", "", 80, None, None, "unknown", now),
                # coarse block_reason without semantic gap -> must NOT trigger gap cluster
                ("coarse-1", "Coarse A", "secret", "blocked", 3, "r", "needs_measurement", "review_rounds_exceeded:3", "", "", "unclear", "", "", 50, None, None, "unknown", now),
                ("coarse-2", "Coarse B", "secret", "blocked", 3, "r", "needs_measurement", "review_rounds_exceeded:3", "", "", "unclear", "", "", 50, None, None, "unknown", now),
            ]
            db.executemany(
                "INSERT INTO tasks(issue_key,title,body,state,round,reviewer_used,g2_status,block_reason,patch_path,"
                "gap,owner,pr_url,pr_state,wall_ms,tokens_in,tokens_out,token_source,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                rows,
            )
            db.commit()
            db.close()

            fake_gh = tmp / "fake_gh.py"
            fake_gh.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "url = sys.argv[3]\n"
                "if url.endswith('/2'): print(json.dumps({'state': 'MERGED', 'mergedAt': '2026-12-25T00:00:00Z'}))\n"
                "elif url.endswith('/3'): print(json.dumps({'state': 'CLOSED', 'mergedAt': None}))\n"
                "else: print(json.dumps({'state': 'OPEN', 'mergedAt': None}))\n",
                encoding="utf-8",
            )
            fake_gh.chmod(0o755)

            # 1) Only 2 skill occurrences of wrong-pr-base (open ignored, business separate) -> below_threshold
            r1 = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "retro-check", "--sync-pr-states", "--gh-bin", str(fake_gh),
                "--min-gap-count", "3", "--min-batch-size", "10",
            ], text=True))
            self.assertFalse(r1["trigger"])
            self.assertEqual(r1["ignored_open_prs"], 1)
            self.assertEqual(r1["pr_sync"]["merged"], ["pr-merged"])
            self.assertEqual(r1["pr_sync"]["closed"], ["pr-closed"])
            self.assertEqual(r1["pr_sync"]["open"], ["pr-open"])
            self.assertNotIn("snapshot_path", r1)

            # 2) Add 3rd finalized (blocked) sample with secrets in title/block_reason -> triggers & redacts snapshot
            db = sqlite3.connect(state / "pipeline.sqlite3")
            db.execute(
                "INSERT INTO tasks(issue_key,title,body,state,round,reviewer_used,g2_status,block_reason,patch_path,"
                "gap,owner,pr_url,pr_state,wall_ms,tokens_in,tokens_out,token_source,updated_at) "
                "VALUES('blk-3','Fix sk-1234567890abcdefghij leak','SECRET_BODY_DO_NOT_LEAK','blocked',3,'r','needs_measurement',"
                "'ghp_1234567890abcdefghij in /Users/alice/repo','','wrong-pr-base','skill','','',90,40,10,'api_usage',?)",
                (now + 1000.0,),
            )
            db.commit()
            db.close()

            r2 = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "retro-check", "--min-gap-count", "3", "--min-batch-size", "10",
            ], text=True))
            self.assertTrue(r2["trigger"])
            self.assertEqual(len(r2["gap_clusters"]), 1)
            cl = r2["gap_clusters"][0]
            self.assertEqual((cl["gap"], cl["owner"], cl["count"]), ("wrong-pr-base", "skill", 3))
            self.assertEqual((cl["positive"], cl["negative"], cl["blocked"]), (1, 1, 1))
            self.assertEqual(r2["cost_summary"]["tokens_in"], 140)
            self.assertEqual(r2["cost_summary"]["tokens_out"], 30)
            self.assertEqual(r2["cost_summary"]["known_token_tasks"], 2)
            self.assertEqual(r2["cost_summary"]["partial_token_tasks"], 0)
            self.assertTrue(r2["cost_summary"]["tokens_are_lower_bound"])
            snap_text = Path(r2["snapshot_path"]).read_text(encoding="utf-8")
            self.assertNotIn("SECRET_BODY_DO_NOT_LEAK", snap_text)
            self.assertNotIn("sk-1234567890abcdefghij", snap_text)
            self.assertNotIn("ghp_1234567890abcdefghij", snap_text)
            self.assertNotIn("/Users/alice/repo", snap_text)
            self.assertIn("[REDACTED_API_KEY]", snap_text)
            self.assertIn("[REDACTED_GH_TOKEN]", snap_text)
            self.assertIn("[REDACTED_PATH]", snap_text)

            # 3) Concurrent task finalized AFTER snapshot A is NOT acked when acking snapshot A
            db = sqlite3.connect(state / "pipeline.sqlite3")
            db.execute(
                "INSERT INTO tasks(issue_key,title,body,state,round,reviewer_used,g2_status,block_reason,patch_path,"
                "gap,owner,pr_url,pr_state,wall_ms,tokens_in,tokens_out,token_source,updated_at) "
                "VALUES('partial-late','Late partial','secret','blocked',1,'r','needs_measurement',"
                "'gate_g1_failed','','other-gap','business','','',10,12,3,'partial',?)",
                (now + 2000.0,),
            )
            db.commit()
            db.close()

            ack_out = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "retro-check", "--ack-snapshot", r2["snapshot_path"],
            ], text=True))
            self.assertEqual(ack_out["acked"], 6)
            r3 = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "retro-check", "--min-gap-count", "3", "--min-batch-size", "10",
            ], text=True))
            self.assertFalse(r3["trigger"])
            self.assertEqual(r3["new_finalized"], 1)
            self.assertEqual(r3["cost_summary"]["partial_token_tasks"], 1)
            self.assertEqual(r3["cost_summary"]["known_token_tasks"], 2)

            # 4) Closed PR reopened and merged -> re-synced as positive & re-triggers!
            # Also confirm gh stderr credentials are redacted in pr_sync.errors
            fake_gh_reopen = tmp / "fake_gh_reopen.py"
            fake_gh_reopen.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "url = sys.argv[3]\n"
                "if url.endswith('/3'): print(json.dumps({'state': 'MERGED', 'mergedAt': '2026-12-26T00:00:00Z'}))\n"
                "elif url.endswith('/1'):\n"
                "    sys.stderr.write('auth failed ghp_1234567890abcdefghij at /Users/alice/repo\\n')\n"
                "    sys.exit(1)\n"
                "else: print(json.dumps({'state': 'OPEN', 'mergedAt': None}))\n",
                encoding="utf-8",
            )
            fake_gh_reopen.chmod(0o755)
            r4 = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "retro-check", "--sync-pr-states", "--gh-bin", str(fake_gh_reopen),
                "--min-gap-count", "3", "--min-batch-size", "10",
            ], text=True))
            self.assertTrue(r4["trigger"])
            self.assertEqual(r4["pr_sync"]["merged"], ["pr-closed"])
            self.assertEqual(r4["gap_clusters"][0]["positive"], 2)
            self.assertEqual(r4["gap_clusters"][0]["negative"], 0)
            err_joined = " ".join(r4["pr_sync"]["errors"])
            self.assertNotIn("ghp_1234567890abcdefghij", err_joined)
            self.assertNotIn("/Users/alice/repo", err_joined)
            self.assertIn("[REDACTED_GH_TOKEN]", err_joined)

            # 5) Reverse snapshot ack order never regresses a newer ack; secret-like gap excluded
            subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "retro-check", "--ack-snapshot", r4["snapshot_path"],
            ], text=True)
            # Re-ack older r2 snapshot (where pr-closed had earlier updated_at)
            subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "retro-check", "--ack-snapshot", r2["snapshot_path"],
            ], text=True)
            r5 = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "retro-check", "--min-gap-count", "3", "--min-batch-size", "10",
            ], text=True))
            self.assertFalse(r5["trigger"])
            self.assertEqual(r5["new_finalized"], 0)

            db = sqlite3.connect(state / "pipeline.sqlite3")
            db.execute(
                "INSERT INTO tasks(issue_key,title,body,state,round,reviewer_used,g2_status,block_reason,patch_path,"
                "gap,owner,pr_url,pr_state,wall_ms,tokens_in,tokens_out,token_source,updated_at) "
                "VALUES('sec-gap','Sec','secret','blocked',1,'r','needs_measurement','fail','',"
                "'sk-1234567890abcdefghij','skill','','',10,None,None,'unknown',?)"
                .replace("None", "NULL"),
                (now + 3000.0,),
            )
            db.commit()
            db.close()
            r6 = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "retro-check", "--min-gap-count", "1", "--min-batch-size", "10",
            ], text=True))
            self.assertFalse(r6["trigger"])
            self.assertEqual(r6["new_finalized"], 1)
            self.assertEqual(r6["gap_clusters"], [])
            # Also verify with batch trigger enabled that the secret-like gap never leaks into snapshot
            r6b = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state),
                "retro-check", "--min-gap-count", "1", "--min-batch-size", "1",
            ], text=True))
            self.assertTrue(r6b["trigger"])
            snap6 = Path(r6b["snapshot_path"]).read_text(encoding="utf-8")
            self.assertNotIn("sk-1234567890abcdefghij", snap6)

    def test_mixed_reviewer_usage_preserved_and_early_block_keeps_gap(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = make_temp_repo(tmp)
            state = tmp / "state"
            wts = tmp / "wts"
            worker = tmp / "worker.py"
            worker.write_text(
                "#!/usr/bin/env python3\n"
                "import os; from pathlib import Path\n"
                "p = Path(os.environ['JACOBIN_WORKTREE']) / 'README.md'\n"
                "if os.environ['JACOBIN_ROUND'] == '1':\n"
                "    p.write_text(p.read_text(encoding='utf-8') + '\\nRound1\\n', encoding='utf-8')\n"
                "else:\n"
                "    (Path(os.environ['JACOBIN_WORKTREE']) / 'skills/jacobin-acceptance/SKILL.md').write_text('broken', encoding='utf-8')\n",
                encoding="utf-8",
            )
            worker.chmod(0o755)
            rv_fail = tmp / "rv_fail.py"
            rv_fail.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os, sys; from pathlib import Path\n"
                "Path(os.environ['JACOBIN_USAGE_FILE']).write_text(json.dumps({'tokens_in': 100, 'tokens_out': 10, 'source': 'api_usage'}), encoding='utf-8')\n"
                "sys.exit(2)\n",
                encoding="utf-8",
            )
            rv_fail.chmod(0o755)
            rv_ok = tmp / "rv_ok.py"
            rv_ok.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os; from pathlib import Path\n"
                "Path(os.environ['JACOBIN_USAGE_FILE']).write_text(json.dumps({'tokens_in': 200, 'tokens_out': 20, 'source': 'cli_json'}), encoding='utf-8')\n"
                "print('REQUEST_CHANGES\\n- P1 | README.md:1 | fix | ex | fix\\ngap=wrong-pr-base | owner=skill')\n",
                encoding="utf-8",
            )
            rv_ok.chmod(0o755)
            subprocess.check_call(
                [sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "enqueue", "iss-mix", "--title", "Mix test"],
                stdout=subprocess.DEVNULL,
            )
            out = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "run", "iss-mix",
                "--repo", str(repo), "--worktree-root", str(wts),
                "--worker-model", "antigravity", "--worker-cmd-json", json.dumps([str(worker)]),
                "--reviewers-json", json.dumps([
                    {"name": "down", "model": "kimi", "cmd": [str(rv_fail)]},
                    {"name": "codex-rv", "model": "codex", "cmd": [str(rv_ok)]},
                ]),
            ], text=True))
            self.assertEqual(out["state"], "blocked")
            self.assertEqual(out["reason"], "gate_g1_failed")
            st = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "status", "--issue-key", "iss-mix",
            ], text=True))[0]
            self.assertEqual(st["gap"], "wrong-pr-base")
            self.assertEqual(st["owner"], "skill")
            self.assertEqual(st["tokens_in"], 300)
            self.assertEqual(st["tokens_out"], 30)
            self.assertEqual(st["token_source"], "partial")

    def test_unmetered_reviewer_failure_marks_partial_not_complete(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = make_temp_repo(tmp)
            state = tmp / "state"
            wts = tmp / "wts"
            worker = tmp / "worker.py"
            worker.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os; from pathlib import Path\n"
                "p = Path(os.environ['JACOBIN_WORKTREE']) / 'README.md'\n"
                "p.write_text(p.read_text(encoding='utf-8') + '\\nEdit\\n', encoding='utf-8')\n"
                "Path(os.environ['JACOBIN_USAGE_FILE']).write_text(json.dumps({'tokens_in': 10, 'tokens_out': 5, 'source': 'api_usage'}), encoding='utf-8')\n",
                encoding="utf-8",
            )
            worker.chmod(0o755)
            rv_skip = tmp / "rv_skip.sh"
            rv_skip.write_text("#!/usr/bin/env bash\necho 'SKIP: missing cli' >&2\nexit 1\n", encoding="utf-8")
            rv_skip.chmod(0o755)
            rv_unmetered = tmp / "rv_bad.py"
            rv_unmetered.write_text("#!/usr/bin/env python3\nprint('garbage verdict')\n", encoding="utf-8")
            rv_unmetered.chmod(0o755)
            rv_ok = tmp / "rv_ok.py"
            rv_ok.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os; from pathlib import Path\n"
                "Path(os.environ['JACOBIN_USAGE_FILE']).write_text(json.dumps({'tokens_in': 50, 'tokens_out': 8, 'source': 'api_usage'}), encoding='utf-8')\n"
                "print('APPROVE')\n",
                encoding="utf-8",
            )
            rv_ok.chmod(0o755)
            subprocess.check_call(
                [sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "enqueue", "iss-skip", "--title", "Skip vs unmetered"],
                stdout=subprocess.DEVNULL,
            )
            out = json.loads(subprocess.check_output([
                sys.executable, "-B", str(ORCH_SCRIPT), "--state-dir", str(state), "run", "iss-skip",
                "--repo", str(repo), "--worktree-root", str(wts),
                "--worker-model", "antigravity", "--worker-cmd-json", json.dumps([str(worker)]),
                "--reviewers-json", json.dumps([
                    {"name": "skip", "model": "claude", "cmd": [str(rv_skip)]},
                    {"name": "bad", "model": "glm", "cmd": [str(rv_unmetered)]},
                    {"name": "ok", "model": "codex", "cmd": [str(rv_ok)]},
                ]),
            ], text=True))
            self.assertEqual(out["state"], "draft_pr")
            self.assertEqual(out["tokens_in"], 60)
            self.assertEqual(out["token_source"], "partial")

    def test_openai_compat_persists_usage_even_when_content_invalid(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import os
        import threading

        class _BadContentHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                _ = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                body = json.dumps({
                    "choices": [{"message": {"content": None}}],
                    "usage": {"prompt_tokens": 77, "completion_tokens": 0},
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                pass

        srv = HTTPServer(("127.0.0.1", 0), _BadContentHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                usage_path = Path(td) / "usage.json"
                helper = ROOT / "pipeline" / "wrappers" / "openai_compat_reviewer.py"
                env = {**os.environ, "DEEPSEEK_API_KEY": "test-dummy", "JACOBIN_USAGE_FILE": str(usage_path), "JACOBIN_ISSUE_TITLE": "t"}
                res = subprocess.run(
                    [sys.executable, "-B", str(helper), "--provider", "deepseek", "--base-url", f"http://127.0.0.1:{srv.server_address[1]}/v1"],
                    env=env, text=True, capture_output=True,
                )
                self.assertNotEqual(res.returncode, 0)
                self.assertEqual(json.loads(usage_path.read_text(encoding="utf-8")), {"tokens_in": 77, "tokens_out": 0, "source": "api_usage"})
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
