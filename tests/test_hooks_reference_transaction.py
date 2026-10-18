"""Task 14.05: narrowly scoped reference-transaction verification with real Git.

The installed forwarder checks, at the `prepared` phase only, an update of an
action token's prepared ref from its prepared HEAD. Multi-ref transactions
stand or fall together, aborts are reported, unrelated refs and updates
without a token are never blocked, and a stale token no longer matches. The
hook never writes the ledger or takes its lock, so a held writer lock and
nested callbacks cannot deadlock Git. Process barriers drive the races.
"""

import json
from pathlib import Path
import shlex
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.storage.files import acquire_writer_lock
from ledgislate.wiring import FileLedger
from test_git_commit_races import RaceFixture


class TransactionFixture(RaceFixture):
    hooks = ("reference-transaction",)

    def setUp(self):
        super().setUp()
        self.cli("hooks", "install", "--repository", str(self.repo_path), "--scope", "common",
                 *[a for h in self.hooks for a in ("--hook", h)])

    def environment(self, extra=None):
        base = {k: v for k, v in self.env.items() if not k.startswith("LEDGISLATE_")}
        return {**base, **(extra or {})}

    def native(self, *args, env=None, stdin=None, expect=0):
        completed = subprocess.run(["git", *args], cwd=self.repo_path, capture_output=True,
                                   text=True, timeout=120, env=self.environment(env),
                                   input=stdin)
        self.assertEqual(completed.returncode, expect, (completed.stdout, completed.stderr))
        return completed.stderr

    def prepare(self, action, message="plain"):
        self.cli("action", "prepare", "--qualification", self.case, *self.here(), "--action",
                 action, "--commit-args", json.dumps(["-m", message]),
                 "--request-id", "prepare-" + action)

    def token(self, action):
        return {"LEDGISLATE_QUALIFICATION": self.case, "LEDGISLATE_ACTION": action}

    def rev(self, name):
        """The object a ref names, or "" when it does not exist."""
        return subprocess.run(["git", "rev-parse", "--verify", "--quiet", name],
                              cwd=self.repo_path, capture_output=True, text=True,
                              env=self.env).stdout.strip()

    def prepared_outcome(self):
        """A commit object that is exactly the prepared outcome: staged tree, HEAD parent."""
        tree = self.git(self.repo_path, "write-tree")
        return self.git(self.repo_path, "commit-tree", tree, "-p", self.head, "-m", "plain")

    def unrelated_commit(self):
        tree = self.git(self.repo_path, "rev-parse", "HEAD^{tree}")
        return self.git(self.repo_path, "commit-tree", tree, "-p", self.head, "-m", "other")


class Transactions(TransactionFixture):
    def test_wrapped_commit_ref_update_is_checked_then_finalized(self):
        envelope, stderr = self.wrapper("-m", "checked")
        result = envelope["result"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        commit = result["commit"].split(":", 1)[1]
        self.assertIn(f"refs/heads/main -> {commit} matches prepared action {result['action']}",
                      stderr)
        self.assertIn("update committed", stderr)

    def test_multi_ref_transaction_with_a_wrong_outcome_is_refused_whole(self):
        self.prepare("plain-1")
        wrong = self.unrelated_commit()
        script = (f"start\nupdate refs/heads/main {wrong} {self.head}\n"
                  f"create refs/tags/side {self.head}\nprepare\ncommit\n")
        stderr = self.native("update-ref", "--stdin", env=self.token("plain-1"), stdin=script,
                             expect=128)
        self.assertIn(f"refused refs/heads/main -> {wrong} for action plain-1: tree_differs",
                      stderr)
        self.assertEqual((self.rev("refs/heads/main"), self.rev("refs/tags/side")),
                         (self.head, ""))  # Neither ref moved: the transaction failed whole.

    def test_prepared_outcome_passes_and_an_aborted_transaction_is_only_reported(self):
        self.prepare("plain-2")
        outcome = self.prepared_outcome()
        aborted = self.native("update-ref", "--stdin", env=self.token("plain-2"), stdin=(
            f"start\nupdate refs/heads/main {outcome} {self.head}\n"
            f"create refs/tags/side {self.head}\nprepare\nabort\n"))
        self.assertIn("matches prepared action plain-2", aborted)
        self.assertIn("refs/heads/main update aborted for action plain-2", aborted)
        self.assertEqual(self.rev("refs/heads/main"), self.head)
        committed = self.native("update-ref", "--stdin", env=self.token("plain-2"), stdin=(
            f"start\nupdate refs/heads/main {outcome} {self.head}\n"
            f"create refs/tags/side {self.head}\nprepare\ncommit\n"))
        self.assertIn("refs/heads/main update committed for action plain-2", committed)
        self.assertEqual((self.rev("refs/heads/main"), self.rev("refs/tags/side")),
                         (outcome, self.head))
        self.assertEqual(self.stored().actions, ())  # The hook recorded nothing.

    def test_unrelated_refs_and_absent_tokens_are_never_blocked(self):
        self.prepare("plain-3")
        for args in (("tag", "release"), ("branch", "other"),
                     ("update-ref", "refs/notes/extra", self.head)):
            stderr = self.native(*args, env=self.token("plain-3"))
            self.assertNotIn("ledgislate", stderr)
        # Without a token even the prepared ref moves unchecked: explicit policy.
        wrong = self.unrelated_commit()
        self.assertNotIn("ledgislate", self.native("update-ref", "refs/heads/main", wrong))
        self.assertEqual(self.rev("refs/heads/main"), wrong)
        status = self.cli("hooks", "status", *self.here())["result"]
        self.assertEqual(status["reference_transaction_without_token"], "allow-unchecked")
        self.assertTrue(any(line.startswith("reference-transaction:")
                            for line in status["accounting"]))

    def test_a_stale_token_no_longer_matches_after_the_transition(self):
        result = self.wrapper("-m", "first")[0]["result"]
        (self.repo_path / "later.txt").write_text("later\n")
        self.git(self.repo_path, "add", "later.txt")
        stderr = self.native("commit", "-m", "later", env=self.token(result["action"]))
        self.assertIn("not the prepared transition", stderr)
        self.assertNotIn("refused", stderr)


class Races(TransactionFixture):
    def test_reset_while_git_runs_is_refused_at_the_ref_update(self):
        self.barrier()
        process = self.start("-m", "racing reset")
        self.wait_ready()
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "runner was wrong",
                 "--request-id", "race-reset")
        self.release.touch()
        stdout, stderr = process.communicate(timeout=120)
        self.assertEqual(process.returncode, 1, (stdout, stderr))
        result = json.loads(stdout)["result"]
        self.assertIn("refused refs/heads/main", stderr)
        self.assertIn("reset", stderr)
        # The ref never moved, so the action is a verified abort, not a commit to
        # judge afterwards as observed-unqualified.
        self.assertEqual((result["external_outcome"], result["ledger_outcome"]),
                         ("failed", "aborted"))
        self.assertEqual(self.rev("HEAD"), self.head)
        self.assertEqual(self.stored().state, "open")

    def test_a_tokenless_competing_writer_is_not_blocked_by_the_hook(self):
        self.barrier()
        process = self.start("-m", "loser")
        self.wait_ready()
        other = self.unrelated_commit()
        self.native("update-ref", "refs/heads/main", other)  # No token: allowed.
        self.release.touch()
        result = self.finish(process, 1)
        self.assertEqual((result["ledger_outcome"], result["reasons"]),
                         ("unresolved", ["ref_moved_after_git_failure"]))
        self.assertEqual(self.rev("HEAD"), other)

    def test_a_competing_writer_inheriting_the_token_is_refused(self):
        # A hook run inside the wrapped commit inherits the token; its rogue update
        # of the prepared ref is not the prepared outcome and is refused.
        wrong = self.unrelated_commit()
        rogue = self.base / "rogue status"
        self.hook("pre-commit", f"git update-ref refs/heads/main {wrong} {self.head}\n"
                                f"echo $? > {shlex.quote(str(rogue))}\nexit 0\n")
        result = self.wrapper("-m", "real")[0]["result"]
        self.assertNotEqual(rogue.read_text().strip(), "0")
        self.assertEqual(result["ledger_outcome"], "finalized")
        self.assertNotEqual(self.rev("HEAD"), wrong)


class LockOrdering(TransactionFixture):
    hooks = ("reference-transaction", "post-commit")

    def test_a_held_ledger_lock_never_blocks_the_ref_callback(self):
        self.prepare("plain-4")
        ledger = FileLedger()
        with acquire_writer_lock(ledger.admit_root(str(self.state))):
            completed = subprocess.run(["git", "commit", "-m", "plain"], cwd=self.repo_path,
                                       capture_output=True, text=True, timeout=60,
                                       env=self.environment(self.token("plain-4")))
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("matches prepared action plain-4", completed.stderr)
        # Only the post-commit accounting needed the lock; it spooled instead.
        self.assertIn("ledger accounting is pending", completed.stderr)
        replay = self.cli("hooks", "replay")["result"]
        self.assertEqual([r["state"] for r in replay["replayed"]], ["finalized"])

    def test_nested_callbacks_inside_a_wrapped_commit(self):
        # A hook inside the wrapped commit reads the ledger and starts its own
        # (unrelated) ref transaction; both callbacks run to completion.
        self.hook("pre-commit", f"{self.ledgislate()} check --state-root "
                                f"{shlex.quote(str(self.state))} --qualification "
                                f"\"$LEDGISLATE_QUALIFICATION\" --json > /dev/null\n"
                                "git update-ref refs/notes/nested HEAD\n")
        envelope, stderr = self.wrapper("-m", "nested")
        self.assertEqual(envelope["result"]["ledger_outcome"], "finalized")
        self.assertEqual(self.rev("refs/notes/nested"), self.head)
        self.assertIn("matches prepared action", stderr)
        self.assertEqual(len(self.stored().actions), 1)


if __name__ == "__main__":
    unittest.main()
