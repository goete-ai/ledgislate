"""Task 13.03: `ledgislate git merge` around the real Git, from start to commit.

Each wrapper call is a separate process. One action identity runs from the
merge start, through a stopped merge (MERGE_HEAD), conflict resolution and
requalification, to the verified merge commit. A stopped merge is never a
completed merge, and an unrelated later commit never finalizes the action.
"""

import json
from pathlib import Path
import shlex
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from test_git_commit_wrapper import RUNTIME
from test_integration_cases import CATALOGUE, IntegrationFixture

MERGE_CATALOGUE = CATALOGUE.replace('"action":"git.commit"', '"action":"git.merge"')
assert MERGE_CATALOGUE != CATALOGUE
GATES = ("review/diff", "test/integration", "test/unit")


class MergeFixture(IntegrationFixture):
    def setUp(self):
        super().setUp()
        (self.state / "GATES.md").write_text(MERGE_CATALOGUE)

    def integration(self, request="integration"):
        self.case = self.begin(request, "--integrate", "feature", "--into", "main")["qualification"]
        return self.case

    def qualify(self, prefix):
        for gate in GATES:
            self.done(self.case, gate, f"{prefix}-{gate}")

    def merge(self, *options, request="merge", expect=0, env=None):
        command = [sys.executable, "-B", "-m", "ledgislate", "git", "merge", "--state-root",
                   str(self.state), "--repository", str(self.path), "--qualification", self.case,
                   "--request-id", request, "--json", *options]
        completed = subprocess.run(command, capture_output=True, text=True, timeout=120,
                                   stdin=subprocess.DEVNULL,
                                   env={**self.env, "PYTHONPATH": RUNTIME, **(env or {})})
        self.assertEqual(completed.returncode, expect, (completed.stdout, completed.stderr))
        text = completed.stdout or completed.stderr.strip().splitlines()[-1]
        return json.loads(text)

    def merge_head(self):
        result = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "MERGE_HEAD"],
                                cwd=self.path, env=self.env, capture_output=True, text=True)
        return result.stdout.strip() or None

    def parents(self, rev="HEAD"):
        return self.git(self.path, "rev-list", "--parents", "-n", "1", rev).split()[1:]

    def hook(self, name, body):
        path = self.path / ".git" / "hooks" / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)

    def handoff(self):
        return [(h.action, h.state, h.conflicts) for h in self.stored(self.case).handoffs]


class CleanMerges(MergeFixture):
    def test_clean_merge_is_one_verified_finalized_action(self):
        self.integration()
        self.qualify("clean")
        main, feature = (self.git(self.path, "rev-parse", r) for r in ("main", "feature"))
        tree = dict(self.stored(self.case).candidates[-1].context)["result_tree"]
        envelope = self.merge("--message", "Merge feature")
        result = envelope["result"]
        self.assertEqual((result["external_outcome"], result["ledger_outcome"], result["phase"]),
                         ("succeeded", "finalized", "start"))
        self.assertEqual(self.parents(), [main, feature])
        self.assertEqual("sha1:" + self.git(self.path, "rev-parse", "HEAD^{tree}"), tree)
        self.assertEqual(self.git(self.path, "log", "-1", "--format=%s"), "Merge feature")
        case = self.stored(self.case)
        self.assertEqual((case.state, case.handoffs), ("closed_finalized", ()))
        replay = self.merge("--message", "Merge feature")
        self.assertEqual(replay["publication"]["state"], "replayed")
        self.assertEqual(self.parents(), [main, feature])

    def test_no_commit_hands_off_and_continue_finalizes_the_same_action(self):
        self.integration()
        self.qualify("handoff")
        started = self.merge("--no-commit", request="start", expect=1)
        result = started["result"]
        action = result["action"]
        self.assertEqual((envelope_outcome(started), result["ledger_outcome"]),
                         ("not_finalized", "handed_off"))
        self.assertEqual(self.merge_head(), self.git(self.path, "rev-parse", "feature"))
        self.assertEqual(self.handoff(), [(action, "in_progress", ())])
        self.assertEqual(self.stored(self.case).state, "open")  # No consumption yet.
        self.assertEqual(self.stored(self.case).preparations, ())
        finished = self.merge("--continue", "--action", action, request="continue")["result"]
        self.assertEqual((finished["action"], finished["ledger_outcome"], finished["phase"]),
                         (action, "finalized", "continue"))
        self.assertEqual(self.handoff(), [(action, "completed", ())])
        self.assertEqual(len(self.parents()), 2)
        self.assertIsNone(self.merge_head())

    def test_resolution_edit_invalidates_affected_checks_before_continuing(self):
        self.integration()
        self.qualify("edit")
        action = self.merge("--no-commit", request="start", expect=1)["result"]["action"]
        (self.path / "src/app.py").write_text("edited while resolving\n")
        self.git(self.path, "add", "src/app.py")
        refused = self.merge("--continue", "--action", action, request="early", expect=2)
        self.assertIn("staged index differs", refused["error"]["message"])
        self.cli("refresh", "--qualification", self.case, *self.here(), "--resolution",
                 "--request-id", "resolution")
        gates = self.gates(self.case)
        self.assertEqual({g: r["applicability"] for g, r in gates.items()},
                         {"test/unit": "stale", "review/diff": "stale",
                          "test/integration": "stale"})
        self.assertEqual(self.merge("--continue", "--action", action, request="unready",
                                    expect=2)["error"]["code"], "not_ready")
        self.qualify("requalified")
        finished = self.merge("--continue", "--action", action, request="continue")["result"]
        self.assertEqual(finished["ledger_outcome"], "finalized")
        self.assertEqual(self.git(self.path, "show", "HEAD:src/app.py"), "edited while resolving")


class Conflicts(MergeFixture):
    def setUp(self):
        super().setUp()
        self.advance("src/app.py", "destination change\n")

    def test_conflict_resolution_requalification_and_commit_carry_one_action(self):
        self.integration()
        self.assertFalse(self.cli("check", "--qualification", self.case, expect=1)["result"]["ready"])
        started = self.merge(request="start", expect=1)["result"]  # Conflicted: hands off.
        action = started["action"]
        self.assertEqual((started["ledger_outcome"], started["conflicts"]),
                         ("handed_off", ["src/app.py"]))
        self.assertEqual(self.handoff(), [(action, "in_progress", ("src/app.py",))])
        self.assertIn("unresolved conflicts", self.merge(
            "--continue", "--action", action, request="unresolved", expect=2)["error"]["message"])
        (self.path / "src/app.py").write_text("resolved by a person\n")
        self.git(self.path, "add", "src/app.py")
        self.assertIn("refresh --resolution", self.merge(
            "--continue", "--action", action, request="uncaptured", expect=2)["error"]["message"])
        self.cli("refresh", "--qualification", self.case, *self.here(), "--resolution",
                 "--request-id", "resolution")
        candidate = self.stored(self.case).candidates[-1]
        self.assertTrue(candidate.inventory.complete)
        self.assertEqual(dict(candidate.context)["resolution"], "index")
        self.qualify("resolved")
        finished = self.merge("--continue", "--action", action, request="continue")["result"]
        self.assertEqual((finished["action"], finished["ledger_outcome"]), (action, "finalized"))
        self.assertEqual(self.parents(), [self.git(self.path, "rev-parse", "HEAD^1"),
                                          self.git(self.path, "rev-parse", "feature")])
        self.assertEqual(self.git(self.path, "show", "HEAD:src/app.py"), "resolved by a person")
        events = self.cli("history", "--qualification", self.case, "--kind",
                          "merge_handoff")["result"]["events"]
        self.assertEqual(dict(map(tuple, events[0]["facts"]))["state"], "completed")

    def test_abort_records_the_abandoned_merge_and_leaves_the_case_open(self):
        self.integration()
        action = self.merge(request="start", expect=1)["result"]["action"]
        aborted = self.merge("--abort", "--action", action, request="abort")["result"]
        self.assertEqual(aborted["ledger_outcome"], "merge_aborted")
        self.assertIsNone(self.merge_head())
        self.assertEqual(self.git(self.path, "status", "--porcelain"), "")
        self.assertEqual(self.handoff(), [(action, "aborted", ("src/app.py",))])
        self.assertEqual(self.stored(self.case).state, "open")
        again = self.merge(request="restart", expect=1)["result"]  # A new merge may start.
        self.assertNotEqual(again["action"], action)


class Boundaries(MergeFixture):
    def test_an_unrelated_subsequent_commit_never_finalizes_the_merge_action(self):
        self.advance("src/app.py", "destination change\n")
        self.integration()
        action = self.merge(request="start", expect=1)["result"]["action"]
        (self.path / "src/app.py").write_text("resolved\n")
        self.git(self.path, "add", "src/app.py")
        self.cli("refresh", "--qualification", self.case, *self.here(), "--resolution",
                 "--request-id", "resolution")
        self.qualify("resolved")
        self.hook("pre-commit", "exit 1\n")  # The commit fails; the merge stays stopped.
        stopped = self.merge("--continue", "--action", action, request="rejected",
                             expect=1)["result"]
        self.assertEqual(stopped["ledger_outcome"], "handed_off")
        self.assertEqual(self.handoff()[0][1], "in_progress")
        (self.path / ".git/hooks/pre-commit").unlink()
        self.git(self.path, "merge", "--abort")
        (self.path / "test/unit/t.py").write_text("unrelated work\n")
        self.git(self.path, "commit", "--quiet", "-am", "unrelated")
        unrelated = self.git(self.path, "rev-parse", "HEAD")
        refused = self.merge("--continue", "--action", action, request="after", expect=2)
        self.assertIn("no longer stopped in this merge", refused["error"]["message"])
        observed = self.cli("action", "observe", "--qualification", self.case, *self.here(),
                            "--action", action, "--commit", unrelated,
                            "--request-id", "claim")["result"]
        self.assertEqual(observed["state"], "observed-unqualified")
        self.assertIn("parents_differ", observed["reasons"])
        self.assertEqual(self.cli("action", "finalize", "--qualification", self.case,
                                  "--action", action, "--request-id", "final",
                                  expect=2)["error"]["code"], "not_ready")
        self.assertEqual(self.stored(self.case).state, "open")

    def test_interrupted_handoff_settles_without_running_git_again(self):
        self.integration()
        self.qualify("crash")
        action = self.merge("--no-commit", request="start", expect=1)["result"]["action"]
        self.hook("post-commit", 'kill -9 "$LEDGISLATE_WRAPPER_PID"\n')
        crashed = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "git", "merge", "--state-root",
             str(self.state), "--repository", str(self.path), "--qualification", self.case,
             "--continue", "--action", action, "--request-id", "continue", "--json"],
            capture_output=True, timeout=120, env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(crashed.returncode, -9)
        (self.path / ".git/hooks/post-commit").unlink()
        commits = self.git(self.path, "rev-list", "--count", "HEAD")
        finished = self.merge("--continue", "--action", action, request="continue")["result"]
        self.assertEqual(finished["ledger_outcome"], "finalized")
        self.assertIsNone(finished["git"])  # Its exit was never recorded; Git did not rerun.
        self.assertEqual(self.git(self.path, "rev-list", "--count", "HEAD"), commits)
        self.assertEqual(self.handoff(), [(action, "completed", ())])

    def test_interrupted_clean_merge_is_finalized_once_by_the_exact_retry(self):
        self.integration()
        self.qualify("start-crash")
        self.hook("post-merge", 'kill -9 "$LEDGISLATE_WRAPPER_PID"\n')
        crashed = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "git", "merge", "--state-root",
             str(self.state), "--repository", str(self.path), "--qualification", self.case,
             "--request-id", "start", "--json"],
            capture_output=True, timeout=120, env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(crashed.returncode, -9)
        (self.path / ".git/hooks/post-merge").unlink()
        merged = self.git(self.path, "rev-parse", "HEAD")
        finished = self.merge(request="start")["result"]
        self.assertEqual((finished["ledger_outcome"], finished["commit"]),
                         ("finalized", "sha1:" + merged))
        self.assertEqual(self.git(self.path, "rev-parse", "HEAD"), merged)  # Merged once.

    def test_wrong_kinds_and_wrong_checkouts_are_refused_before_git(self):
        self.integration()
        self.qualify("refusals")
        self.git(self.path, "checkout", "--quiet", "feature")
        error = self.merge(request="wrong-branch", expect=2)["error"]
        self.assertIn("destination branch", error["message"])
        self.git(self.path, "checkout", "--quiet", "main")
        (self.state / "GATES.md").write_text(CATALOGUE)  # A git.commit profile.
        commit_case = self.begin("commit-kind", "--integrate", "feature", "--into",
                                 "main")["qualification"]
        self.case = commit_case
        error = self.merge(request="wrong-kind", expect=2)["error"]
        self.assertIn("git.merge action", error["message"])
        self.assertIsNone(self.merge_head())


def envelope_outcome(envelope):
    return envelope["outcome"]


if __name__ == "__main__":
    unittest.main()
