"""Action diagnosis and reconciliation after real process deaths around a commit."""

import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import parse_id
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture

GATES3 = ("review/diff", "test/integration", "test/unit")
# Runs one CLI command with a ledger that dies (os._exit) before or after its transaction.
CRASH = textwrap.dedent("""
    import os, sys
    sys.path.insert(0, sys.argv[1])
    from ledgislate.cli import main
    from ledgislate.wiring import FileLedger
    when = sys.argv[2]

    class Dying(FileLedger):
        def transact(self, *arguments, **options):
            if when == "before":
                os._exit(137)
            book = super().transact(*arguments, **options)
            os._exit(137)

    sys.exit(main(sys.argv[3:], ledger=Dying()))
""")


class Reconcile(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.case_id = self.case
        for gate in GATES3:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", f"pass-{gate}")
        self.cli("action", "prepare", *self.here(), "--action", "a1", "--request-id", "prep")

    def action(self, sub, *extra, expect=0):
        return self.cli("action", sub, *self.here(), "--action", "a1", *extra,
                        expect=expect)["result"]

    def crash(self, when, *argv):
        result = subprocess.run(
            [sys.executable, "-B", "-c", CRASH, str(ROOT / "src"), when, *argv,
             "--state-root", str(self.state), "--json"],
            capture_output=True, timeout=120, cwd=self.base)
        self.assertEqual((result.returncode, result.stdout), (137, b""), result.stderr)

    def commit(self, message="the action", *extra):
        self.git(self.repo_path, "commit", "--quiet", *extra, "-m", message)
        return "sha1:" + self.git(self.repo_path, "rev-parse", "HEAD")

    def repository(self):
        return (self.git(self.repo_path, "for-each-ref", "--format=%(refname) %(objectname)"),
                self.git(self.repo_path, "reflog", "--format=%H"),
                self.git(self.repo_path, "rev-parse", "HEAD"))

    def stored(self):
        ledger = FileLedger()
        return ledger.load_cases(ledger.admit_root(str(self.state))).get(
            parse_id(self.case_id, "qualification"))

    def test_killed_before_invocation(self):
        before = self.stored()
        found = self.action("diagnose")
        self.assertEqual(found["diagnosis"], "not_performed")
        self.assertIn("perform it", found["advice"])
        result = self.action("reconcile")
        self.assertEqual((result["reconciled"], result["diagnosis"]), (False, "not_performed"))
        self.assertEqual(self.stored(), before)

    def test_external_success_with_missing_ledger_write(self):
        commit = self.commit()
        repository = self.repository()
        found = self.action("diagnose")
        self.assertEqual((found["diagnosis"], found["current"]["outcome"]),
                         ("external_succeeded_ledger_pending", commit))
        self.assertIn("do not perform it again", found["advice"])
        result = self.action("reconcile", "--request-id", "rec")
        self.assertEqual((result["state"], result["case_state"], result["observed"]),
                         ("finalized", "closed_finalized", "observed"))
        self.assertEqual(self.repository(), repository)  # Nothing touched the repository.
        self.assertEqual(self.action("diagnose")["diagnosis"], "finalized")

    def test_killed_during_and_after_observation(self):
        commit = self.commit()
        self.crash("before", "action", "observe", *self.here(), "--action", "a1", "--commit",
                   commit)
        self.assertEqual(self.stored().actions, ())
        self.assertEqual(self.action("diagnose")["diagnosis"],
                         "external_succeeded_ledger_pending")
        self.crash("after", "action", "observe", *self.here(), "--action", "a1", "--commit",
                   commit)
        found = self.action("diagnose")
        self.assertEqual(found["diagnosis"], "observed")
        self.assertIn("finalize", found["advice"])
        self.assertEqual(self.action("reconcile")["state"], "finalized")

    def test_killed_after_finalization_before_output(self):
        commit = self.commit()
        self.action("observe", "--commit", commit)
        self.crash("after", "action", "finalize", *self.here(), "--action", "a1",
                   "--request-id", "fin")
        self.assertEqual(self.action("diagnose")["diagnosis"], "finalized")
        quiet = self.action("reconcile")
        self.assertEqual((quiet["reconciled"], quiet["receipt"]["request_id"]), (False, "fin"))
        again = self.action("finalize", "--request-id", "fin")
        self.assertEqual(again["receipt"]["request_id"], "fin")
        self.assertEqual(len(self.stored().action_uses), 1)

    def test_newest_head_alone_is_not_proof(self):
        commit = self.commit()
        self.commit("someone else, later", "--allow-empty")
        found = self.action("diagnose")
        self.assertEqual(found["diagnosis"], "ambiguous")
        self.assertNotIn("perform it,", found["advice"])
        kept = self.action("reconcile", "--request-id", "r1")
        self.assertEqual((kept["state"], kept["reasons"]), ("unresolved", ["ambiguous"]))
        self.assertEqual(self.stored().state, "open")
        proven = self.action("reconcile", "--commit", commit, "--request-id", "r2")
        self.assertEqual((proven["state"], proven["reasons"][0]), ("finalized",
                                                                   "reachable_from_ref"))

    def test_partial_outcome_is_recognized(self):
        (self.repo_path / "src" / "app.py").write_text("partial")
        self.git(self.repo_path, "commit", "--quiet", "-m", "partial", "--", "src/app.py")
        partial = "sha1:" + self.git(self.repo_path, "rev-parse", "HEAD")
        self.assertEqual(self.action("diagnose")["diagnosis"], "ambiguous")
        result = self.action("reconcile", "--commit", partial, "--request-id", "p")
        self.assertEqual((result["state"], result["observed"]),
                         ("observed-unqualified", "observed-unqualified"))
        self.assertIn("tree_differs", result["reasons"])
        self.assertEqual(self.action("diagnose")["diagnosis"], "observed-unqualified")

    def test_competing_reconciliation(self):
        self.commit()
        environment = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        environment.pop("LEDGISLATE_STATE_ROOT", None)
        processes = [subprocess.Popen(
            [sys.executable, "-B", "-m", "ledgislate", "action", "reconcile", *self.here(),
             "--action", "a1", "--state-root", str(self.state), "--json"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment, cwd=self.base)
            for _ in range(3)]
        results = []
        for process in processes:
            out, err = process.communicate(timeout=120)
            results.append((process.returncode, out, err))
        finished = [json.loads(out)["result"] for code, out, _ in results if code == 0]
        refused = [json.loads(err)["error"]["code"] for code, _, err in results if code != 0]
        self.assertTrue(finished, results)
        self.assertTrue(set(refused) <= {"conflict"}, refused)  # Lock contention only.
        self.assertTrue(all(r["state"] == "finalized" for r in finished))
        stored = self.stored()
        self.assertEqual(len(stored.action_uses), 1)
        self.assertEqual(len(stored.actions), 1)
        self.assertEqual(stored.actions[0].state, "finalized")
        receipt = dict(stored.actions[0].receipt)

        # A caller can reach reconciliation after another has finalized. That
        # read-only branch reports the settled diagnosis and original receipt;
        # it did not perform an observation and has no `observed` field. Always
        # exercise that branch, even if all three competitors read earlier.
        late = self.action("reconcile", "--request-id", "late-reconcile")
        self.assertFalse(late["reconciled"])
        self.assertEqual(self.stored(), stored)
        for report in [*finished, late]:
            self.assertEqual(report["state"], "finalized")
            self.assertEqual(report["receipt"], receipt)
            if report["reconciled"]:
                self.assertEqual(report["observed"], "observed")
                self.assertIsInstance(report["already_finalized"], bool)
                self.assertEqual(report["reasons"],
                                 ["already_observed"] if report["already_finalized"] else [])
            else:
                self.assertEqual((report["diagnosis"], report["request_id"]),
                                 ("finalized", None))
                self.assertNotIn("observed", report)
                self.assertNotIn("already_finalized", report)
        self.assertEqual(sum(not r["already_finalized"] for r in finished
                             if r["reconciled"]), 1)


if __name__ == "__main__":
    unittest.main()
