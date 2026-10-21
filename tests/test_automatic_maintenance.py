"""Opt-in automatic budget maintenance after new evidence arrives (25.02)."""

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import StorageFailure
from ledgislate.storage import deletion
from ledgislate.wiring import FileLedger, main
from test_git_commit_wrapper import RUNTIME
from test_retention_gate import killed_at
from test_retention_maintenance import MaintenanceFixture

CONFIG = """
[retention]
clock = "utc"
age_origin = "closed-use"
max_bytes = 1
{automatic}

[[retention.stages]]
after_days = 7
operation = "lossless-pack"

[[retention.stages]]
after_days = 180
operation = "delete-payloads"
"""


class Automatic(MaintenanceFixture):
    def configure(self, automatic=True):
        config = self.state / "ledgislate.toml"
        config.write_text(config.read_text().split("[retention]")[0] + CONFIG.format(
            automatic="automatic = true" if automatic else ""))

    def second_case(self):
        (self.repo_path / "src/app.py").write_text("second change\n")
        self.git(self.repo_path, "add", "src/app.py")
        self.case = self.cli("begin", *self.here(), "--profile", "commit",
                             "--request-id", "begin-2")["result"]["qualification"]
        return self.case

    def human(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(self.state)])
        return status, out.getvalue(), err.getvalue()

    def runs(self):
        return self.cli("maintenance", "runs")["result"]

    def test_off_unless_configured(self):
        self.second_case()
        self.configure(automatic=False)
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "new evidence",
                 "--request-id", "new")
        self.assertEqual(self.runs()["runs"], [])
        self.assertEqual(self.availability(self.message), "owned_original")
        self.assertNotIn("automatic_maintenance", self.cli("status", *self.here())["result"])

    def test_a_write_over_budget_culls_old_evidence_and_reports_it(self):
        self.second_case()
        self.configure()
        status_code, out, err = self.human("done", *self.here(), "--gate", "review/diff",
                                           "--message", "new evidence", "--request-id", "new")
        # The trigger's own output comes first and its status is unchanged; then
        # the culling is reported.
        self.assertEqual(status_code, 0, err)
        self.assertIn("request_id", out)
        self.assertRegex(err, r"automatic maintenance culled [1-9]\d* capture\(s\)")
        [run] = self.runs()["runs"]
        self.assertEqual((run["state"], run["trigger"]), ("completed", "done"))
        self.assertIn(self.message, run["deleted"])
        self.assertEqual(run["request_id"], f"auto:{run['plan_id']}")
        self.assertEqual(self.availability(self.message), "deleted_by_policy")
        # The new evidence belongs to an open case: held, so the budget falls short.
        self.assertEqual(run["budget"]["before"], "over")
        status = self.cli("status", *self.here())["result"]["automatic_maintenance"]
        self.assertEqual((status["configured"], status["last"]["state"], status["interrupted"]),
                         (True, "completed", []))
        # The same receipt as an explicit apply: an exact apply of the plan replays it.
        ledger, root = self.ledger()
        tombstone = json.loads((self.state / "tombstones" / f"{self.message}.json").read_text())
        self.assertTrue(tombstone["policy"].startswith("retention-policy:"))

    def test_reads_and_previews_never_run_it(self):
        self.second_case()
        self.configure()
        start = len(self.runs()["runs"])
        for argv in (("status", *self.here()), ("check", *self.here()),
                     ("history", *self.here()), ("evidence", *self.here()),
                     ("reset", *self.here(), "--gate", "test/unit", "--reason", "preview",
                      "--dry-run"),
                     ("maintenance", "plan")):
            with self.subTest(argv=argv[0]):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    main([*argv, "--state-root", str(self.state), "--json"])
                self.assertEqual(len(self.runs()["runs"]), start)

    def test_a_failed_run_never_fails_the_trigger_and_is_resumed(self):
        self.second_case()
        self.configure()
        real = deletion.delete_payloads
        with mock.patch.object(deletion, "delete_payloads",
                               side_effect=StorageFailure("disk full")):
            status, out, err = self.human("done", *self.here(), "--gate", "review/diff",
                                          "--message", "new evidence", "--request-id", "new")
        self.assertEqual(status, 0, err)
        self.assertIn("warning: automatic maintenance failed: disk full", err)
        failed = self.runs()
        self.assertEqual(failed["runs"][-1]["state"], "failed")
        self.assertEqual(len(failed["interrupted"]), 1)
        self.assertEqual(self.cli("status", *self.here())["result"]["automatic_maintenance"]
                         ["last"]["state"], "failed")
        self.assertEqual(self.availability(self.message), "owned_original")
        self.assertIs(deletion.delete_payloads, real)
        # The next write resumes the interrupted apply first.
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "later",
                 "--request-id", "later")
        resumed = self.runs()
        self.assertEqual(resumed["interrupted"], [])
        self.assertEqual(resumed["runs"][-1]["state"], "completed")
        self.assertEqual(resumed["runs"][-1]["resumed"], failed["interrupted"])
        self.assertEqual(self.availability(self.message), "deleted_by_policy")

    def test_process_death_mid_run_is_recoverable(self):
        self.second_case()
        self.configure()
        completed = subprocess.run(
            [sys.executable, "-B", "-c", killed_at("ledgislate.storage.deletion",
                                                   "delete_payloads"),
             "done", *self.here(), "--gate", "review/diff", "--message", "new evidence",
             "--request-id", "new", "--state-root", str(self.state), "--json"],
            capture_output=True, text=True, timeout=120, env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(completed.returncode, 9, completed.stderr)
        # The trigger's own result was published and printed before maintenance began.
        self.assertEqual(json.loads(completed.stdout)["publication"]["state"], "published")
        interrupted = self.runs()
        self.assertEqual(interrupted["runs"][-1]["state"], "running")
        self.assertEqual(len(interrupted["interrupted"]), 1)
        self.assertEqual(self.availability(self.message), "owned_original")
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "later",
                 "--request-id", "later")
        recovered = self.runs()
        self.assertEqual((recovered["interrupted"], recovered["runs"][-1]["state"]),
                         ([], "completed"))
        self.assertEqual(self.availability(self.message), "deleted_by_policy")
        self.reachable()

    def test_a_budget_unreachable_because_of_holds(self):
        for capture in self.captures_of(self.first):
            self.cli("retention", "pin", "--capture", capture, "--reason", "audit")
        self.second_case()
        self.configure()
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "new evidence",
                 "--request-id", "new")
        run = self.runs()["runs"][-1]
        self.assertEqual((run["state"], run["deleted"], run["budget"]["status"]),
                         ("completed", [], "shortfall"))
        reasons = " ".join(r["reason"] for r in run["budget"]["remaining"])
        self.assertIn("pin:audit", reasons)
        self.assertIn("open_case:", reasons)
        self.assertEqual(self.availability(self.message), "owned_original")

    def test_a_concurrent_writer_completes_during_automatic_maintenance(self):
        self.second_case()
        self.configure()
        writer = {}
        real = deletion.delete_payloads

        def slow_delete(*args, **kwargs):
            # Another process writes while this run holds the collection guard.
            writer["process"] = subprocess.Popen(
                [sys.executable, "-B", "-m", "ledgislate", "done", *self.here(), "--gate",
                 "test/integration", "--message", "concurrent evidence", "--request-id",
                 "concurrent", "--state-root", str(self.state), "--json"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                env={**self.env, "PYTHONPATH": RUNTIME})
            return real(*args, **kwargs)

        with mock.patch.object(deletion, "delete_payloads", side_effect=slow_delete):
            self.cli("done", *self.here(), "--gate", "review/diff", "--message",
                     "new evidence", "--request-id", "new")
        out, err = writer["process"].communicate(timeout=300)
        self.assertEqual(writer["process"].returncode, 0, err)
        self.assertEqual(json.loads(out)["publication"]["state"], "published")
        runs = self.runs()["runs"]
        self.assertEqual(runs[0]["state"], "completed")
        self.assertIn(self.message, runs[0]["deleted"])
        new = [e for e in self.cli("evidence", *self.here())["result"]["evidence"]
               if e["gate"] == "test/integration"]
        self.assertEqual({e["availability"] for e in new}, {"owned_original"})
        self.reachable()

    def test_configuration_needs_a_budget(self):
        config = self.state / "ledgislate.toml"
        config.write_text(config.read_text().split("[retention]")[0]
                          + "[retention]\nautomatic = true\n")
        error = self.cli("maintenance", "plan", expect=2)["error"]
        self.assertIn("needs a max_bytes budget", error["message"])


if __name__ == "__main__":
    unittest.main()
