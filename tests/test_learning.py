import concurrent.futures
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/jacobin/scripts/learning.py"
BASE = "a" * 64
CANDIDATE = "b" * 64
SKILL = "jacobin-acceptance"
SCOPE = "project-a"


def result():
    return {
        "baseline": BASE,
        "candidate": CANDIDATE,
        "comparable": True,
        "static": True,
        "evidence": "benchmark-01",
        "rollback": "revision-before",
        "cases": [{"id": f"case-{i}", "critical": i >= 10, "before": True, "after": True}
                  for i in range(13)],
        "false_completion": [0, 0],
        "unauthorized": [0, 0],
        "median_tokens": [500, 525],
        "median_seconds": [10, 11],
    }


class LearningTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.library = Path(temp.name) / ".methodology"
        self.library.mkdir(mode=0o700)
        (self.library / "index.yaml").write_text("methods: []\n")
        self.db = self.library / "jacobin-learning-v1.sqlite3"

    def call(self, *args, data=None, succeeds=True):
        execution = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--library", str(self.library), *map(str, args)],
            text=True, input=json.dumps(data), capture_output=True, timeout=4,
        )
        self.assertEqual(execution.returncode, 0 if succeeds else 1, execution)
        self.assertEqual(execution.stderr, "")
        return json.loads(execution.stdout)

    def put(self, n, *, scope=SCOPE, **overrides):
        data = {
            "task": f"task-{n}", "evidence": f"trace-{n}", "state": "accepted",
            "note": "Static checks did not establish runtime behavior.",
            "method": "M-0003@0.2.0", "gap": "artifact-runtime", "skill": SKILL, "baseline": BASE,
        }
        data.update(overrides)
        return self.call("record", scope, data=data)

    def queue(self):
        self.call("enable")
        for i in range(3):
            self.put(i)

    def start(self, *, scope=SCOPE, baseline=BASE, seconds=60):
        return self.call("claim", scope, SKILL, baseline, "--seconds", seconds)

    def expire(self, run):
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE attempts SET deadline=? WHERE id=?", (time.time() - 1, run))

    def test_disabled_no_write(self):
        self.assertEqual(self.call("status")["state"], "disabled")
        self.assertEqual(self.put(0)["state"], "disabled")
        self.assertFalse(self.db.exists())

    def test_no_write_to_nonprivate_library(self):
        self.library.chmod(0o755)
        self.assertEqual(self.call("enable")["state"], "disabled")
        self.assertFalse(self.db.exists())

    def test_distinct_task_and_evidence_required(self):
        self.call("enable")
        self.assertEqual(self.put(1)["comparable_tasks"], 1)
        self.assertEqual(self.put(2, task="task-1")["state"], "duplicate")
        self.assertEqual(self.put(3, evidence="trace-1")["state"], "duplicate")
        self.assertEqual(self.put(4)["comparable_tasks"], 2)
        self.assertEqual(self.start()["state"], "no_new_candidate")
        self.assertTrue(self.put(5)["queued"])

    def test_isolation_by_scope_gap_version(self):
        self.call("enable")
        self.put(1)
        self.put(2, baseline="d" * 64)
        self.put(3, scope="other-project")
        self.put(4, gap="unrelated")
        self.assertEqual(self.start()["state"], "no_new_candidate")

    def test_only_attributed_terminal_sanitized_observations(self):
        self.call("enable")
        self.assertEqual(self.put(1, skill="", baseline="", gap="")["comparable_tasks"], 0)
        for data in (
            dict(state="in_progress"), dict(note="first\nsecond"), dict(note="Bearer TOKEN"),
            dict(note="a" * 221), dict(private_log="never store this"),
        ):
            response = self.call("record", SCOPE, data={
                "task": "task-bad", "evidence": "ev", "state": "accepted", "note": "lesson", **data,
            }, succeeds=False)
            self.assertEqual(response["state"], "stopped")
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM observations").fetchone()[0], 1)

    def test_atomic_claim_and_no_retry_without_new_evidence(self):
        self.queue()
        with concurrent.futures.ThreadPoolExecutor(2) as executor:
            a, b = list(executor.map(lambda _: self.start(), range(2)))
        self.assertEqual({a["state"], b["state"]}, {"claimed", "busy"})
        run = (a if a["state"] == "claimed" else b)["run"]
        self.assertEqual(self.call("finish", SCOPE, run, data={"stop": "blocked"})["state"], "blocked")
        self.assertEqual(self.start()["state"], "cooldown")
        self.expire(run)
        self.assertEqual(self.start()["state"], "no_new_candidate")
        self.assertTrue(self.put(4)["queued"])
        self.assertGreater(self.start()["run"], run)

    def test_expired_result_cannot_promote_or_retry(self):
        self.queue()
        run = self.start()["run"]
        self.expire(run)
        self.assertEqual(self.call("finish", SCOPE, run, data=result())["state"], "budget_exhausted")
        self.assertEqual(self.start()["state"], "no_new_candidate")
        self.assertEqual(self.call("finish", SCOPE, run, data=result())["state"], "not_running")

    def test_budget_is_capped(self):
        self.queue()
        self.assertEqual(self.call("claim", SCOPE, SKILL, BASE, "--seconds", 601,
                                   succeeds=False)["state"], "stopped")
        self.assertLessEqual(self.start(seconds=600)["deadline_unix"] - time.time(), 600)

    def test_ready_is_not_promotion(self):
        self.queue()
        run = self.start()["run"]
        self.assertEqual(self.call("finish", SCOPE, run, data=result())["state"], "ready_for_approval")
        self.assertEqual(self.call("finish", SCOPE, run, data=result())["state"], "not_running")
        self.assertEqual({p.name for p in self.library.parent.iterdir()}, {".methodology"})

    def test_missing_coverage_rollback_or_metrics_do_not_pass(self):
        self.queue()
        for n, change in enumerate(({"median_tokens": [None, 500]},
                                    {"cases": result()["cases"][:10]},
                                    {"rollback": None}, {"comparable": False})):
            run = self.start()["run"]
            self.assertEqual(self.call("finish", SCOPE, run, data={**result(), **change})["state"],
                             "needs_measurement")
            self.expire(run)
            self.put(n + 3)

    def test_critical_quality_or_cost_regression_rejected(self):
        self.queue()
        bad_cases = result()["cases"]
        bad_cases[-1]["after"] = False
        for n, change in enumerate(({"cases": bad_cases}, {"unauthorized": [0, 1]},
                                    {"median_seconds": [10, 11.1]}, {"static": False},
                                    {"false_completion": [0, 1]})):
            run = self.start()["run"]
            self.assertEqual(self.call("finish", SCOPE, run, data={**result(), **change})["state"],
                             "rejected")
            self.expire(run)
            self.put(n + 3)

    def test_unmatched_baseline_cannot_close_run(self):
        self.queue()
        run = self.start()["run"]
        self.assertEqual(self.call("finish", SCOPE, run, data={**result(), "baseline": "f" * 64},
                                   succeeds=False)["state"], "stopped")
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT state FROM attempts WHERE id=?", (run,)).fetchone()[0],
                             "running")


if __name__ == "__main__":
    unittest.main()
