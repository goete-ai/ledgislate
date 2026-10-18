"""Task 14.03: the installed post-commit hook observes outcomes and spools recovery.

Real Git runs the installed forwarder. A named case and prepared action are
observed and finalized under request IDs derived from the action and commit,
so duplicate callbacks and the wrapper converge on one record. A durable spool
entry is written before accounting starts; if accounting cannot finish the
commit is reported as existing with pending accounting, and `hooks replay`
finishes it. Commits matching no prepared action are recorded as unmatched,
never attributed to the newest open case.
"""

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.cli import commands
from ledgislate.domain.errors import StorageFailure
from ledgislate.wiring import FileLedger, main
from test_git_commit_wrapper import GATES, WrapperFixture


class PostCommitFixture(WrapperFixture):
    def setUp(self):
        super().setUp()
        self.cli("hooks", "install", "--repository", str(self.repo_path), "--scope", "common",
                 "--hook", "post-commit")
        self.hook_path = self.repo_path / ".git" / "hooks" / "post-commit"

    def prepare(self, action, message, case=None, options=()):
        self.cli("action", "prepare", "--qualification", case or self.case, *self.here(),
                 *options, "--action", action, "--commit-args", json.dumps(["-m", message]),
                 "--request-id", "prepare-" + action)

    def context(self, action, case=None):
        return {"LEDGISLATE_QUALIFICATION": case or self.case, "LEDGISLATE_ACTION": action}

    def environment(self, extra=None):
        base = {k: v for k, v in self.env.items() if not k.startswith("LEDGISLATE_")}
        return {**base, **(extra or {})}

    def plain(self, *args, env=None):
        return subprocess.run(["git", "commit", *args], cwd=self.repo_path, capture_output=True,
                              text=True, timeout=120, env=self.environment(env))

    def rerun_hook(self, env=None):
        """Git does not rerun a hook; a duplicate callback is the same script run again."""
        return subprocess.run([str(self.hook_path)], cwd=self.repo_path, capture_output=True,
                              text=True, timeout=120, env=self.environment(env))

    def forward(self, env, expect=0):
        """The forwarder in-process, as the hook would run it, for failure injection."""
        out, err = io.StringIO(), io.StringIO()
        previous = os.getcwd()
        os.chdir(self.repo_path)
        try:
            with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(err):
                status = main(["hooks", "forward", "post-commit", "--state-root",
                               str(self.state), "--json"])
        finally:
            os.chdir(previous)
        self.assertEqual(status, expect, (out.getvalue(), err.getvalue()))
        return (json.loads(out.getvalue())["result"] if out.getvalue() else None), err.getvalue()

    def unhooked_commit(self, message):
        """A commit made without any hook (--no-verify still runs post-commit)."""
        self.git(self.repo_path, "-c", "core.hooksPath=" + str(self.base / "no hooks"),
                 "commit", "--quiet", "-m", message)

    def spool(self):
        return self.cli("hooks", "spool")["result"]

    def record(self, action, case=None):
        case = self.stored() if case is None else self.stored_case(case)
        return [r for r in case.actions if r.intent.action_id == action]

    def stored_case(self, case_id):
        from ledgislate.domain.identity import parse_id
        ledger = FileLedger()
        return ledger.load_cases(ledger.admit_root(str(self.state))).get(
            parse_id(case_id, "qualification"))

    def head_now(self):
        return "sha1:" + self.git(self.repo_path, "rev-parse", "HEAD")


class Accounting(PostCommitFixture):
    def test_prepared_plain_commit_is_finalized_and_duplicates_converge(self):
        self.prepare("plain-1", "plain")
        committed = self.plain("-m", "plain", env=self.context("plain-1"))
        self.assertEqual(committed.returncode, 0, committed.stderr)
        self.assertIn(f"commit {self.head_now()} recorded for action plain-1: finalized",
                      committed.stderr)
        [record] = self.record("plain-1")
        self.assertEqual((record.state, dict(record.result.facts)["commit"]),
                         ("finalized", self.head_now()))
        self.assertEqual(self.spool()["entries"], [])
        before = self.stored()
        for _ in range(2):  # Duplicate callbacks replay the same request identities.
            again = self.rerun_hook(env=self.context("plain-1"))
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertIn("recorded for action plain-1: finalized", again.stderr)
        self.assertEqual(self.stored(), before)
        self.assertEqual(self.spool()["entries"], [])

    def test_wrapper_and_hook_observations_converge_on_one_record(self):
        envelope, stderr = self.wrapper("-m", "wrapped")
        result = envelope["result"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        self.assertIn(f"recorded for action {result['action']}: finalized", stderr)
        [record] = self.stored().actions
        self.assertEqual(dict(record.result.facts)["commit"], result["commit"])
        again = self.wrapper("-m", "wrapped")[0]
        self.assertEqual(again["publication"]["state"], "replayed")
        self.assertEqual(self.spool()["entries"], [])

    def test_a_mismatched_commit_is_observed_unqualified_not_finalized(self):
        self.prepare("plain-2", "plain")
        (self.repo_path / "extra.txt").write_text("not qualified\n")
        self.git(self.repo_path, "add", "extra.txt")
        committed = self.plain("-m", "plain", env=self.context("plain-2"))
        self.assertEqual(committed.returncode, 0, committed.stderr)
        self.assertIn("recorded for action plain-2: observed-unqualified", committed.stderr)
        [record] = self.record("plain-2")
        self.assertEqual(record.state, "observed-unqualified")
        self.assertEqual(self.stored().state, "open")
        self.assertEqual(self.spool()["entries"], [])


class Recovery(PostCommitFixture):
    def test_state_root_write_failure_spools_and_replay_finishes(self):
        self.prepare("plain-3", "plain")
        self.unhooked_commit("plain")
        commit = self.head_now()
        with mock.patch.object(FileLedger, "transact",
                               side_effect=StorageFailure("state disk is full")):
            result, stderr = self.forward(self.context("plain-3"))
        self.assertEqual((result["state"], result["durable"]), ("pending", True))
        self.assertIn(f"commit {commit} exists; ledger accounting is pending", stderr)
        self.assertIn("do not commit again", stderr)
        [entry] = self.spool()["entries"]
        self.assertEqual((entry["state"], entry["commit"], entry["action"]),
                         ("pending", commit, "plain-3"))
        self.assertEqual(self.record("plain-3"), [])
        replay = self.cli("hooks", "replay")["result"]
        self.assertEqual([(r["action"], r["state"]) for r in replay["replayed"]],
                         [("plain-3", "finalized")])
        self.assertEqual(self.spool()["entries"], [])
        self.assertEqual(self.record("plain-3")[0].state, "finalized")
        self.assertEqual(self.cli("hooks", "replay")["result"]["replayed"], [])  # Converged.

    def test_interrupted_post_hook_leaves_a_replayable_spool(self):
        self.prepare("plain-4", "plain")
        self.unhooked_commit("plain")
        original = commands.run_observation

        def interrupt_finalize(sub, argv, ledger):
            if sub == "finalize":
                raise KeyboardInterrupt
            return original(sub, argv, ledger)

        with mock.patch.object(commands, "run_observation", interrupt_finalize):
            _, stderr = self.forward(self.context("plain-4"), expect=130)
        self.assertIn('"interrupted"', stderr)
        self.assertEqual(self.record("plain-4")[0].state, "observed")  # Observed, not final.
        [entry] = self.spool()["entries"]
        self.assertEqual(entry["state"], "pending")
        again = self.rerun_hook(env=self.context("plain-4"))  # A later duplicate finishes it.
        self.assertIn("recorded for action plain-4: finalized", again.stderr)
        self.assertEqual(self.spool()["entries"], [])
        self.assertEqual(len(self.record("plain-4")), 1)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root ignores permissions")
    def test_unwritable_state_root_reports_the_commit_as_existing(self):
        self.prepare("plain-5", "plain")
        self.state.chmod(0o500)
        self.addCleanup(self.state.chmod, 0o700)
        committed = self.plain("-m", "plain", env=self.context("plain-5"))
        self.assertEqual(committed.returncode, 0, committed.stderr)  # Git's commit stands.
        commit = self.head_now()
        self.assertIn(f"commit {commit} exists", committed.stderr)
        self.assertIn("could not be spooled either", committed.stderr)
        self.assertIn("do not commit again", committed.stderr)
        self.assertIn(f"--action plain-5 --commit {commit}", committed.stderr)
        self.state.chmod(0o700)
        # A publication interrupted by the failure needs explicit storage recovery first.
        from ledgislate.storage.recovery import recover
        recover(FileLedger().admit_root(str(self.state)))
        reconciled = self.cli("action", "reconcile", "--qualification", self.case, *self.here(),
                              "--action", "plain-5", "--commit", commit,
                              "--request-id", "reconcile-5")["result"]
        self.assertEqual(reconciled["state"], "finalized")


class Unmatched(PostCommitFixture):
    def test_multiple_open_cases_never_receive_an_unmatched_commit(self):
        alternate = self.base / "alternate index"
        shutil.copyfile(self.repo_path / ".git" / "index", alternate)
        other = self.cli("begin", *self.here(), "--index", str(alternate), "--profile",
                         "commit", "--request-id", "begin-other")["result"]["qualification"]
        for gate in GATES:
            self.cli("done", "--qualification", other, "--gate", gate, "--file",
                     str(self.log), "--request-id", "other-" + gate)
        self.prepare("first", "plain")
        self.prepare("second", "plain", case=other, options=("--index", str(alternate)))
        committed = self.plain("-m", "plain")  # No context: two open, prepared cases.
        self.assertEqual(committed.returncode, 0, committed.stderr)
        self.assertIn("matches no prepared action (no_action_named)", committed.stderr)
        self.assertIn("not attributed to any open case", committed.stderr)
        self.assertEqual((self.record("first"), self.record("second", other)), ([], []))
        [entry] = self.spool()["entries"]
        self.assertEqual((entry["state"], entry["commit"], entry["qualification"]),
                         ("unmatched", self.head_now(), None))
        # A case naming another case's action is still unmatched, not redirected.
        crossed = self.rerun_hook(env=self.context("second"))
        self.assertIn("matches no prepared action (action_not_prepared_in_case)", crossed.stderr)
        self.assertEqual((self.record("first"), self.record("second", other)), ([], []))
        self.assertEqual(self.cli("hooks", "replay")["result"]["replayed"], [])
        entries = self.spool()["entries"]
        self.assertEqual([e["state"] for e in entries], ["unmatched", "unmatched"])
        for entry in entries:
            self.cli("hooks", "discard", "--entry", entry["id"])
        self.assertEqual(self.spool()["entries"], [])

    def test_a_pending_entry_cannot_be_discarded(self):
        self.prepare("plain-6", "plain")
        self.unhooked_commit("plain")
        with mock.patch.object(FileLedger, "transact", side_effect=StorageFailure("full")):
            self.forward(self.context("plain-6"))
        [entry] = self.spool()["entries"]
        error = self.cli("hooks", "discard", "--entry", entry["id"], expect=2)["error"]
        self.assertEqual(error["code"], "conflict")


if __name__ == "__main__":
    unittest.main()
