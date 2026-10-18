"""Task 12.02: `ledgislate git commit` around a real Git, through the public CLI.

Each wrapper call is a separate real process running the actual Git with real
hooks, editors and signing programs. Hooks re-enter the ledger through the
handed-off identity while Git runs. The crash rows kill the wrapper process
itself after Git created its commit, then repeat the exact request.
"""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

import ledgislate
from ledgislate.domain.identity import parse_id
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture

GATES = ("review/diff", "test/integration", "test/unit")
# Child processes import the same runtime as this test: the source tree, or an
# installed distribution when the gate runs these tests outside any checkout.
RUNTIME = str(Path(ledgislate.__file__).resolve().parents[1])


class WrapperFixture(RecordingFixture):
    def setUp(self):
        super().setUp()
        for gate in GATES:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", "pass-" + gate)
        self.head = self.git(self.repo_path, "rev-parse", "HEAD")

    def wrapper(self, *git_args, request="wrap-1", options=(), env=None, expect=0,
                stdin=subprocess.DEVNULL):
        command = [sys.executable, "-B", "-m", "ledgislate", "git", "commit",
                   "--state-root", str(self.state), "--repository", str(self.repo_path),
                   "--request-id", request, "--json", *options, "--", *git_args]
        environment = {**self.env, "PYTHONPATH": RUNTIME, **(env or {})}
        completed = subprocess.run(command, capture_output=True, text=True, timeout=120,
                                   env=environment, stdin=stdin)
        self.assertEqual(completed.returncode, expect, (completed.stdout, completed.stderr))
        if not completed.stdout:  # A typed error envelope is on stderr.
            return json.loads(completed.stderr.strip().splitlines()[-1]), completed.stderr
        return json.loads(completed.stdout), completed.stderr

    def stored(self):
        ledger = FileLedger()
        return ledger.load_cases(ledger.admit_root(str(self.state))).get(
            parse_id(self.case, "qualification"))

    def commits(self):
        return int(self.git(self.repo_path, "rev-list", "--count", "HEAD"))

    def hook(self, name, body):
        path = self.repo_path / ".git" / "hooks" / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)

    def ledgislate(self):
        """A shell prefix running this source tree's CLI from inside a hook."""
        return (f"PYTHONPATH={shlex.quote(RUNTIME)} "
                f"{shlex.quote(sys.executable)} -B -m ledgislate")


class Success(WrapperFixture):
    def test_commit_success_is_one_finalized_action_with_separate_git_output(self):
        envelope, stderr = self.wrapper("-m", "wrapped commit")
        result = envelope["result"]
        commit = self.git(self.repo_path, "rev-parse", "HEAD")
        self.assertEqual((envelope["command"], envelope["outcome"]), ("git.commit", "succeeded"))
        self.assertEqual((result["external_outcome"], result["ledger_outcome"]),
                         ("succeeded", "finalized"))
        self.assertEqual(result["commit"], "sha1:" + commit)
        self.assertEqual(result["git"], {"exit_status": 0, "signal": None,
                                         "interrupted": False})
        self.assertEqual(result["argv"], ["-m", "wrapped commit"])
        self.assertIn("wrapped commit", stderr)  # Git's own summary, not in the receipt.
        self.assertNotIn("wrapped commit", envelope["result"]["advice"])
        case = self.stored()
        self.assertEqual(case.state, "closed_finalized")
        [record] = case.actions
        self.assertEqual((record.intent.action_id, record.state),
                         (result["action"], "finalized"))
        self.assertEqual(len(case.preparations), 1)
        self.assertEqual(self.git(self.repo_path, "log", "-1", "--format=%s"), "wrapped commit")
        self.assertEqual(self.commits(), 2)
        # Exact retry replays the receipt; Git never runs again.
        again, again_err = self.wrapper("-m", "wrapped commit")
        self.assertEqual(again["publication"]["state"], "replayed")
        self.assertEqual({k: v for k, v in again["result"].items() if k != "publication"},
                         {k: v for k, v in result.items() if k != "publication"})
        self.assertEqual(again_err, "")
        self.assertEqual(self.commits(), 2)


    def test_handoff_reaches_hooks_and_index_and_identity_are_exact(self):
        seen = self.base / "hook environment.txt"
        self.hook("pre-commit", "env | grep '^LEDGISLATE_' | sort > " + shlex.quote(str(seen))
                  + "\n")
        result = self.wrapper("-m", "handoff", request="handoff")[0]["result"]
        values = dict(line.split("=", 1) for line in seen.read_text().splitlines())
        self.assertEqual(values, {
            "LEDGISLATE_ACTION": result["action"], "LEDGISLATE_GIT_WRAPPER": "1",
            "LEDGISLATE_QUALIFICATION": self.case, "LEDGISLATE_REPOSITORY": str(self.repo_path),
            "LEDGISLATE_REQUEST_ID": "handoff", "LEDGISLATE_STATE_ROOT": str(self.state),
            "LEDGISLATE_WRAPPER_PID": values["LEDGISLATE_WRAPPER_PID"]})
        self.assertEqual(result["ledger_outcome"], "finalized")


    def test_human_mode_keeps_git_output_on_stderr_and_the_receipt_on_stdout(self):
        completed = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "git", "commit", "--state-root",
             str(self.state), "--repository", str(self.repo_path), "--request-id", "human",
             "--", "-m", "human summary"], capture_output=True, text=True, timeout=120,
            env={**self.env, "PYTHONPATH": RUNTIME}, stdin=subprocess.DEVNULL)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        rows = dict(line.split(": ", 1) for line in completed.stdout.splitlines())
        self.assertEqual(json.loads(rows["ledger_outcome"]), "finalized")
        self.assertIn("human summary", completed.stderr)
        self.assertNotIn("files changed", completed.stdout)


class NativeFailures(WrapperFixture):
    def assert_aborted(self, envelope, request, argv=("-m", "x")):
        result = envelope["result"]
        self.assertEqual((envelope["outcome"], result["external_outcome"],
                          result["ledger_outcome"], result["commit"]),
                         ("not_finalized", "failed", "aborted", None))
        self.assertNotEqual(result["git"]["exit_status"], 0)
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)
        case = self.stored()
        self.assertEqual(case.state, "open")  # A native failure finalizes nothing.
        [record] = [r for r in case.actions if r.intent.action_id == result["action"]]
        self.assertEqual(record.state, "aborted")
        self.assertEqual(record.observations,
                         ((f"git-exit:{result['git']['exit_status']}", "aborted"),))
        [preparation] = [p for p in case.preparations if p.action_id == result["action"]]
        self.assertEqual(preparation.state, "cancelled")
        self.assertEqual(case.action_uses, ())
        # The receipt is final: repeating the request neither reruns Git nor changes it.
        replay = self.wrapper(*argv, request=request, expect=1)[0]
        self.assertEqual(replay["publication"]["state"], "replayed")
        self.assertEqual(replay["result"]["ledger_outcome"], "aborted")
        return result

    def test_hook_rejection_is_aborted_and_a_new_request_can_commit(self):
        self.hook("pre-commit", "echo 'rejected by policy hook' >&2\nexit 1\n")
        envelope, stderr = self.wrapper("-m", "x", request="rejected", expect=1)
        self.assert_aborted(envelope, "rejected")
        self.assertIn("rejected by policy hook", stderr)
        (self.repo_path / ".git/hooks/pre-commit").unlink()
        result = self.wrapper("-m", "x", request="after-fix")[0]["result"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        self.assertEqual(self.commits(), 2)

    def test_editor_failure_is_aborted(self):
        envelope, stderr = self.wrapper(request="editor", env={"GIT_EDITOR": "false"},
                                        expect=1)
        result = envelope["result"]
        self.assertIn("problem with the editor", stderr)
        self.assertEqual(result["ledger_outcome"], "aborted")
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)
        self.assertEqual(self.stored().state, "open")

    def test_cancelled_message_in_editor_is_aborted(self):
        editor = self.base / "cancel editor.sh"
        editor.write_text("#!/bin/sh\n: > \"$1\"\n")  # The person deletes every line.
        editor.chmod(0o755)
        envelope, stderr = self.wrapper(request="cancelled", expect=1,
                                        env={"GIT_EDITOR": shlex.quote(str(editor))})
        self.assertIn("empty commit message", stderr)
        self.assertEqual(envelope["result"]["ledger_outcome"], "aborted")
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)

    def test_interrupt_while_git_waits_is_recorded_after_git_ends(self):
        editor = self.base / "interrupting editor.sh"
        editor.write_text('#!/bin/sh\nkill -INT "$LEDGISLATE_WRAPPER_PID"\nsleep 1\nexit 1\n')
        editor.chmod(0o755)
        envelope, _ = self.wrapper(request="interrupted", expect=1,
                                   env={"GIT_EDITOR": shlex.quote(str(editor))})
        result = envelope["result"]
        self.assertTrue(result["git"]["interrupted"])
        self.assertEqual((result["external_outcome"], result["ledger_outcome"]),
                         ("failed", "aborted"))

    def test_signing_failure_is_aborted(self):
        self.git(self.repo_path, "config", "commit.gpgSign", "true")
        self.git(self.repo_path, "config", "gpg.program", "false")
        envelope, stderr = self.wrapper("-m", "signed", request="signing", expect=1,
                                        env={"GIT_CONFIG_COUNT": "0"})
        self.assertIn("gpg failed to sign", stderr)
        self.assert_aborted(envelope, "signing", ("-m", "signed"))


class Refusals(WrapperFixture):
    def test_not_ready_unsupported_and_nested_wrappers_never_run_git(self):
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "rerun",
                 "--request-id", "reset")
        error = self.wrapper("-m", "x", request="unready", expect=2)[0]["error"]
        self.assertEqual(error["code"], "not_ready")
        error = self.wrapper("--signoff", "-m", "x", request="signoff", expect=2)[0]["error"]
        self.assertEqual(error["code"], "unsupported_capability")
        error = self.wrapper("-m", "x", request="nested", expect=2,
                             env={"LEDGISLATE_GIT_WRAPPER": "1"})[0]["error"]
        self.assertIn("nested", error["message"])
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)
        self.assertEqual(self.stored().preparations, ())


class Reentry(WrapperFixture):
    def test_nested_hook_callbacks_converge_on_one_receipt(self):
        log = self.base / "callbacks.jsonl"
        cli = self.ledgislate()
        common = ('--state-root "$LEDGISLATE_STATE_ROOT" --qualification '
                  '"$LEDGISLATE_QUALIFICATION" --json')
        # pre-commit reads the case while Git runs (no lock is held) and tries
        # a nested wrapper, which is refused before anything is prepared.
        self.hook("pre-commit", f'{cli} status {common} >> {shlex.quote(str(log))}\n'
                  f'{cli} git commit {common} --repository "$PWD" -- -m nested '
                  f'2>> {shlex.quote(str(log))} && exit 1\nexit 0\n')
        self.hook("post-commit",
                  f'{cli} action observe {common} --repository "$PWD" --action '
                  f'"$LEDGISLATE_ACTION" --commit "$(git rev-parse HEAD)" '
                  f'--request-id hook-observe >> {shlex.quote(str(log))}\n'
                  f'{cli} action finalize {common} --repository "$PWD" --action '
                  f'"$LEDGISLATE_ACTION" --request-id hook-finalize >> {shlex.quote(str(log))}\n')
        result = self.wrapper("-m", "callbacks", request="callbacks")[0]["result"]
        lines = [json.loads(line) for line in log.read_text().splitlines()]
        status, nested, observed, finalized = lines
        self.assertEqual((status["command"], status["result"]["state"]), ("status", "open"))
        self.assertEqual(nested["error"]["code"], "invalid_request")
        self.assertEqual(observed["result"]["state"], "observed")
        self.assertEqual(finalized["result"]["state"], "finalized")
        self.assertEqual((result["ledger_outcome"], result["already_finalized"]),
                         ("finalized", False))
        case = self.stored()
        [record] = case.actions
        self.assertEqual((record.state, record.receipt[0]), ("finalized",
                                                             ("request_id", "hook-finalize")))
        self.assertEqual(len(record.observations), 1)
        self.assertEqual(self.commits(), 2)


class Recovery(WrapperFixture):
    def test_crash_after_commit_is_reconciled_by_exact_retry_without_second_commit(self):
        self.hook("post-commit", 'kill -9 "$LEDGISLATE_WRAPPER_PID"\n')
        command_env = {}
        completed = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "git", "commit", "--state-root",
             str(self.state), "--repository", str(self.repo_path), "--request-id", "crash",
             "--json", "--", "-m", "crash"], capture_output=True, text=True, timeout=120,
            env={**self.env, "PYTHONPATH": RUNTIME, **command_env})
        self.assertEqual(completed.returncode, -9)
        self.assertEqual(completed.stdout, "")
        commit = self.git(self.repo_path, "rev-parse", "HEAD")
        self.assertNotEqual(commit, self.head)
        (self.repo_path / ".git/hooks/post-commit").unlink()
        action = self.stored().preparations[0].action_id
        diagnosis = self.cli("action", "diagnose", *self.here(), "--qualification", self.case,
                             "--action", action)["result"]["diagnosis"]
        self.assertEqual(diagnosis, "external_succeeded_ledger_pending")
        result = self.wrapper("-m", "crash", request="crash")[0]["result"]
        self.assertEqual((result["external_outcome"], result["ledger_outcome"], result["commit"]),
                         ("succeeded", "finalized", "sha1:" + commit))
        self.assertIsNone(result["git"])  # Its exit was never recorded; Git did not run again.
        self.assertEqual(self.commits(), 2)
        self.assertEqual(self.stored().state, "closed_finalized")

    def test_crash_before_exit_with_no_commit_stays_pending_and_never_reruns(self):
        self.hook("pre-commit", 'kill -9 "$LEDGISLATE_WRAPPER_PID"\nexit 1\n')
        subprocess.run([sys.executable, "-B", "-m", "ledgislate", "git", "commit",
                        "--state-root", str(self.state), "--repository", str(self.repo_path),
                        "--request-id", "lost", "--json", "--", "-m", "lost"],
                       capture_output=True, timeout=120,
                       env={**self.env, "PYTHONPATH": RUNTIME})
        (self.repo_path / ".git/hooks/pre-commit").unlink()
        envelope = self.wrapper("-m", "lost", request="lost", expect=1)[0]
        result = envelope["result"]
        self.assertEqual((result["external_outcome"], result["ledger_outcome"],
                          result["reasons"]), ("unknown", "pending",
                                               ["git_exit_unknown_no_commit"]))
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)
        self.assertIn("do not run git commit again", result["advice"])

    def test_git_success_with_ledger_failure_is_visibly_recoverable(self):
        transactions = self.state / "transactions"
        self.hook("post-commit", f"chmod a-w {shlex.quote(str(transactions))}\n")
        self.addCleanup(transactions.chmod, 0o755)
        envelope, _ = self.wrapper("-m", "pending", request="pending", expect=1)
        result = envelope["result"]
        commit = self.git(self.repo_path, "rev-parse", "HEAD")
        self.assertEqual((result["external_outcome"], result["ledger_outcome"]),
                         ("unknown", "pending"))
        self.assertIn("ledger_error", result)
        self.assertIn("do not run git commit again", result["advice"])
        transactions.chmod(0o755)
        (self.repo_path / ".git/hooks/post-commit").unlink()
        # The interrupted publication needs the storage layer's explicit recovery
        # (it never reruns Git); only then can the exact request settle.
        from ledgislate.storage.recovery import recover
        recover(FileLedger().admit_root(str(self.state)))
        final = self.wrapper("-m", "pending", request="pending")[0]["result"]
        self.assertEqual((final["ledger_outcome"], final["commit"]),
                         ("finalized", "sha1:" + commit))
        self.assertIsNone(final["git"])  # Its exit could not be recorded; Git never reran.
        self.assertEqual(self.commits(), 2)


if __name__ == "__main__":
    unittest.main()
