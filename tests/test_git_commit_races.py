"""Task 12.05: reset races, drift and competing commits around the real wrapper.

Barriers are real processes: a Git hook announces itself with a file and waits
until the test releases it, while another process resets the case, moves the
branch or runs a second wrapper. Kills crash the wrapper itself. Every outcome
must be truthful: no reset is undone and no foreign commit is attributed.
"""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.cli import git as git_wrapper
from ledgislate.wiring import main
from test_git_commit_wrapper import RUNTIME, WrapperFixture


class RaceFixture(WrapperFixture):
    def setUp(self):
        super().setUp()
        self.ready = self.base / "hook ready"
        self.release = self.base / "hook release"
        self.armed = self.base / "barrier armed"
        self.calls = self.base / "hook calls"

    def barrier(self, name="pre-commit", after=""):
        """Block the first hook call until released; later calls pass through."""
        q = shlex.quote
        self.armed.write_text("armed")
        self.hook(name, f"echo called >> {q(str(self.calls))}\n"
                        f"if mv {q(str(self.armed))} {q(str(self.armed))}.taken 2>/dev/null; then\n"
                        f"  : > {q(str(self.ready))}\n"
                        f"  i=0; while [ ! -e {q(str(self.release))} ]; do\n"
                        f"    i=$((i+1)); [ $i -gt 600 ] && exit 3; sleep 0.1; done\n"
                        f"fi\n{after}")

    def start(self, *git_args, request="race"):
        command = [sys.executable, "-B", "-m", "ledgislate", "git", "commit", "--state-root",
                   str(self.state), "--repository", str(self.repo_path), "--request-id",
                   request, "--json", "--", *git_args]
        return subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                stdin=subprocess.DEVNULL, text=True,
                                env={**self.env, "PYTHONPATH": RUNTIME})

    def wait_ready(self):
        deadline = time.monotonic() + 60
        while not self.ready.exists():
            self.assertLess(time.monotonic(), deadline, "the Git hook never reached the barrier")
            time.sleep(0.05)

    def crashed(self, *git_args):
        process = self.start(*git_args)
        process.communicate(timeout=120)
        return process.returncode

    def finish(self, process, expect):
        stdout, stderr = process.communicate(timeout=120)
        self.assertEqual(process.returncode, expect, (stdout, stderr))
        return json.loads(stdout)["result"]

    def gate(self, name):
        return next(g for g in self.stored().qualification.gates if g.id == name)


class Resets(RaceFixture):
    def test_reset_while_git_runs_is_observed_unqualified_and_stays_reset(self):
        self.barrier()
        process = self.start("-m", "racing reset")
        self.wait_ready()
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "runner was wrong",
                 "--request-id", "race-reset")
        self.release.touch()
        result = self.finish(process, 1)
        self.assertEqual((result["external_outcome"], result["ledger_outcome"]),
                         ("succeeded", "observed-unqualified"))
        self.assertIn("reset", result["reasons"])
        case = self.stored()
        self.assertEqual((case.state, case.action_uses), ("open", ()))
        self.assertEqual((self.gate("test/unit").epoch, self.gate("test/unit").selected), (1, None))
        self.assertEqual(result["commit"], "sha1:" + self.git(self.repo_path, "rev-parse", "HEAD"))

    def test_reset_after_crash_before_observation_is_never_finalized(self):
        self.hook("post-commit", 'kill -9 "$LEDGISLATE_WRAPPER_PID"\n')
        self.assertEqual(self.crashed("-m", "crash"), -9)
        (self.repo_path / ".git/hooks/post-commit").unlink()
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "late doubt",
                 "--request-id", "late-reset")
        result = self.wrapper("-m", "crash", request="race", expect=1)[0]["result"]
        self.assertEqual(result["ledger_outcome"], "observed-unqualified")
        self.assertIn("reset", result["reasons"])
        self.assertEqual(self.stored().state, "open")
        self.assertEqual(self.gate("test/unit").epoch, 1)

    def test_reset_after_verified_observation_finalizes_frozen_facts_without_undoing_it(self):
        prepared = {g.id: g.selected for g in self.stored().qualification.gates}
        common = ('--state-root "$LEDGISLATE_STATE_ROOT" --qualification '
                  '"$LEDGISLATE_QUALIFICATION" --repository "$PWD" --action "$LEDGISLATE_ACTION"')
        self.hook("post-commit", f'{self.ledgislate()} action observe {common} --commit '
                                 f'"$(git rev-parse HEAD)" --request-id early-observe --json\n'
                                 'kill -9 "$LEDGISLATE_WRAPPER_PID"\n')
        self.assertEqual(self.crashed("-m", "ordered"), -9)
        (self.repo_path / ".git/hooks/post-commit").unlink()
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "after the fact",
                 "--request-id", "after-reset")
        result = self.wrapper("-m", "ordered", request="race")[0]["result"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        case = self.stored()
        # The ordered observation consumed exactly the prepared results; the
        # later reset is still in force on the gate and in its history.
        self.assertEqual(sorted(case.action_uses[0][1]), sorted(prepared.values()))
        self.assertEqual((self.gate("test/unit").epoch, self.gate("test/unit").selected), (1, None))


class DriftAndCompetition(RaceFixture):
    def test_index_drift_before_launch_refuses_before_git(self):
        original = git_wrapper._Wrapper._prepare

        def prepare_then_drift(wrapper):
            original(wrapper)
            (self.repo_path / "src/app.py").write_text("drifted after preparation\n")
            self.git(self.repo_path, "add", "src/app.py")

        with mock.patch.object(git_wrapper._Wrapper, "_prepare", prepare_then_drift), \
                mock.patch.object(git_wrapper._Wrapper, "_launch",
                                  side_effect=AssertionError("Git must not run")):
            import contextlib
            import io
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = main(["git", "commit", "--state-root", str(self.state),
                               "--repository", str(self.repo_path), "--request-id", "drift",
                               "--json", "--", "-m", "x"])
        self.assertTrue(out.getvalue(), err.getvalue())
        result = json.loads(out.getvalue())["result"]
        self.assertEqual((status, result["ledger_outcome"], result["external_outcome"]),
                         (1, "not_launched", "not_run"))
        self.assertIn("candidate_changed", result["problems"])
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)
        self.assertEqual(self.stored().preparations[0].state, "cancelled")

    def test_competing_commit_making_git_fail_is_unresolved_and_not_attributed(self):
        self.barrier()
        process = self.start("-m", "loser")
        self.wait_ready()
        tree = self.git(self.repo_path, "rev-parse", "HEAD^{tree}")
        other = self.git(self.repo_path, "commit-tree", tree, "-p", "HEAD", "-m", "winner")
        self.git(self.repo_path, "update-ref", "refs/heads/main", other)
        self.release.touch()
        result = self.finish(process, 1)
        self.assertNotEqual(result["git"]["exit_status"], 0)
        self.assertEqual((result["external_outcome"], result["ledger_outcome"], result["commit"],
                          result["reasons"]),
                         ("failed", "unresolved", None, ["ref_moved_after_git_failure"]))
        [record] = self.stored().actions
        self.assertEqual((record.state, record.result), ("unresolved", None))
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), other)
        self.assertEqual(self.stored().state, "open")

    def test_same_request_concurrently_runs_git_once(self):
        self.barrier()
        process = self.start("-m", "once")
        self.wait_ready()
        second = self.wrapper("-m", "once", request="race", expect=1)[0]["result"]
        self.assertEqual((second["ledger_outcome"], second["reasons"]),
                         ("pending", ["git_exit_unknown_no_commit"]))
        self.release.touch()
        first = self.finish(process, 0)
        self.assertEqual(first["ledger_outcome"], "finalized")
        self.assertEqual(self.calls.read_text().count("called"), 1)
        self.assertEqual(self.commits(), 2)

    def test_competing_wrapper_requests_finalize_once_and_never_attribute_the_other(self):
        self.barrier()
        process = self.start("-m", "first", request="first")
        self.wait_ready()
        # Git holds no index lock while pre-commit waits: the second request's
        # own Git commits and finalizes the case first.
        second = self.wrapper("-m", "second", request="second")[0]["result"]
        self.assertEqual(second["ledger_outcome"], "finalized")
        self.release.touch()
        first = self.finish(process, 1)
        # The first Git's ref update then fails; the winner is not its outcome.
        self.assertNotEqual(first["git"]["exit_status"], 0)
        self.assertEqual((first["external_outcome"], first["ledger_outcome"], first["commit"]),
                         ("failed", "unresolved", None))
        case = self.stored()
        self.assertEqual(case.state, "closed_finalized")
        [winner] = [r for r in case.actions if r.intent.action_id == second["action"]]
        self.assertEqual(case.action_uses[0][0], winner.intent.action_id)
        self.assertEqual(self.commits(), 2)


class Boundaries(RaceFixture):
    def test_native_commit_outside_the_wrapper_is_never_observed(self):
        self.cli("action", "prepare", *self.here(), "--action", "native",
                 "--request-id", "native-prepare")
        before = self.stored()
        self.git(self.repo_path, "commit", "--quiet", "-m", "outside")
        self.assertEqual(self.stored(), before)  # Nothing infers or records it.
        self.assertEqual(before.actions, ())
        self.assertTrue(self.cli("check", *self.here())["result"]["ready"])

    def test_unverifiable_modes_are_refused_before_git(self):
        (self.state / "GATES.md").write_text(
            (self.state / "GATES.md").read_text().replace('"action":"git.commit"',
                                                          '"action":"artifact.publish"'))
        artifact_case = self.cli("begin", *self.here(), "--profile", "commit", "--no-select",
                                 "--request-id", "artifact-case")["result"]["qualification"]
        error = self.wrapper("-m", "x", request="artifact", expect=2,
                             options=("--qualification", artifact_case))[0]["error"]
        self.assertIn("only git.commit", error["message"])
        (self.repo_path / ".git/MERGE_HEAD").write_text(self.head + "\n")
        error = self.wrapper("-m", "x", request="merge", expect=2)[0]["error"]
        self.assertEqual(error["code"], "unsupported_capability")
        (self.repo_path / ".git/MERGE_HEAD").unlink()
        error = self.wrapper("-m", "x", request="ambient", expect=2,
                             env={"GIT_DIR": str(self.repo_path / ".git")})[0]["error"]
        self.assertEqual(error["code"], "unsupported_capability")
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)
        self.assertEqual(self.commits(), 1)

    def test_capability_matrix_states_coverage_and_race_outcomes(self):
        modes = self.cli("commit-modes")["result"]
        self.assertIn("never inferred or qualified", modes["coverage"])
        matrix = dict(map(tuple, modes["matrix"]))
        self.assertEqual(matrix["native git commit without a named action, with hooks disabled, "
                                "or in another clone"],
                         "unmatched or not observed; never attributed to a case")
        self.assertEqual(matrix["competing commit makes Git fail"],
                         "unresolved; the other commit is not attributed")
        self.assertEqual(matrix["reset while Git runs, or before the outcome is observed"],
                         "observed-unqualified; the reset stands")


if __name__ == "__main__":
    unittest.main()
