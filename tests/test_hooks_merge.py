"""Task 14.04: pre-merge-commit and post-merge with mode-specific semantics.

Real Git runs the installed forwarders around wrapped and plain merges. An
automatic merge is checked against its exact qualified result before the
merge commit, then observed after it. A conflicted merge runs no merge hook;
the commit that concludes it goes through pre-commit/post-commit. Fast-forwards
are observed afterwards only. A staged squash is reported and never consumed;
its later commit is the outcome. Receipts are compared with the wrapper's.
"""

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from test_ff_squash import catalogue
from test_merge_wrapper import GATES, MergeFixture

HOOKS = ("pre-commit", "post-commit", "pre-merge-commit", "post-merge")


class HookedMerge(MergeFixture):
    def setUp(self):
        super().setUp()
        installed = self.cli("hooks", "install", "--repository", str(self.path), "--scope",
                             "common", *[a for h in HOOKS for a in ("--hook", h)])
        self.assertEqual(installed["result"]["installed"], list(HOOKS))

    def merge_err(self, *options, request="merge", expect=0):
        """The wrapper with its stderr, where the hooks report."""
        command = [sys.executable, "-B", "-m", "ledgislate", "git", "merge", "--state-root",
                   str(self.state), "--repository", str(self.path), "--qualification", self.case,
                   "--request-id", request, "--json", *options]
        from test_git_commit_wrapper import RUNTIME
        completed = subprocess.run(command, capture_output=True, text=True, timeout=120,
                                   stdin=subprocess.DEVNULL,
                                   env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(completed.returncode, expect, (completed.stdout, completed.stderr))
        return json.loads(completed.stdout)["result"], completed.stderr

    def native(self, *args, env=None, expect=0):
        environment = {k: v for k, v in self.env.items() if not k.startswith("LEDGISLATE_")}
        completed = subprocess.run(["git", *args], cwd=self.path, capture_output=True,
                                   text=True, timeout=120, env={**environment, **(env or {})})
        self.assertEqual(completed.returncode, expect, completed.stderr)
        return completed.stderr

    def named(self, action=None):
        return {"LEDGISLATE_QUALIFICATION": self.case,
                **({"LEDGISLATE_ACTION": action} if action else {})}

    def prepare(self, action, kind):
        self.cli("action", "prepare", "--qualification", self.case, *self.here(), "--action",
                 action, "--kind", kind, "--request-id", "prepare-" + action)

    def records(self):
        return self.stored(self.case).actions

    def spool(self):
        return self.cli("hooks", "spool")["result"]["entries"]

    def head(self):
        return "sha1:" + self.git(self.path, "rev-parse", "HEAD")


class AutomaticMerges(HookedMerge):
    def test_wrapped_automatic_merge_is_checked_then_observed_once(self):
        self.integration()
        self.qualify("auto")
        result, stderr = self.merge_err("--message", "Merge feature")
        action = result["action"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        self.assertIn(f"ledgislate pre-merge-commit: candidate ready for {self.case} "
                      f"action {action}", stderr)
        self.assertIn(f"ledgislate post-merge: commit {result['commit']} recorded for action "
                      f"{action}: finalized", stderr)
        self.assertNotIn("ledgislate post-commit", stderr)  # git merge runs post-merge only.
        [record] = self.records()  # Hook and wrapper converge on one record.
        self.assertEqual((record.intent.kind, record.state), ("git.merge", "finalized"))
        self.assertEqual(dict(record.result.facts)["commit"], result["commit"])
        self.assertEqual(self.spool(), [])

    def test_plain_merge_of_a_prepared_action_matches_the_wrapper_receipt_facts(self):
        self.integration()
        self.qualify("plain")
        self.prepare("plain-merge", "git.merge")
        main, feature = (self.git(self.path, "rev-parse", r) for r in ("main", "feature"))
        stderr = self.native("merge", "--no-ff", "-m", "Merge feature", "feature",
                             env=self.named("plain-merge"))
        self.assertIn("ledgislate pre-merge-commit: candidate ready", stderr)
        self.assertIn("parents are verified when post-merge observes it", stderr)
        self.assertIn("recorded for action plain-merge: finalized", stderr)
        [record] = self.records()
        tree = dict(self.stored(self.case).candidates[-1].context)["result_tree"]
        self.assertEqual(dict(record.result.facts), {
            "commit": self.head(), "parents": f"sha1:{main} sha1:{feature}",
            "ref": "refs/heads/main", "tree": tree})
        self.assertEqual(self.stored(self.case).state, "closed_finalized")

    def test_a_merge_of_another_source_tip_is_refused_before_the_merge_commit(self):
        self.integration()
        self.qualify("moved")
        self.git(self.path, "checkout", "--quiet", "feature")
        (self.path / "src/extra.py").write_text("added after qualification\n")
        self.git(self.path, "add", "src/extra.py")
        self.git(self.path, "commit", "--quiet", "-m", "late feature work")
        self.git(self.path, "checkout", "--quiet", "main")
        head = self.head()
        stderr = self.native("merge", "--no-ff", "-m", "Merge feature", "feature",
                             env=self.named(), expect=1)
        self.assertIn("ledgislate pre-merge-commit: commit refused", stderr)
        self.assertIn("tree_differs", stderr)
        self.assertEqual(self.head(), head)  # No merge commit; the merge is left stopped.
        self.assertIsNotNone(self.merge_head())
        self.assertEqual((self.records(), self.stored(self.case).state), ((), "open"))

    def test_an_unnamed_plain_merge_is_unmatched_and_attributed_to_no_case(self):
        self.integration()
        self.qualify("unnamed")
        stderr = self.native("merge", "--no-ff", "-m", "Merge feature", "feature")
        self.assertIn("ledgislate pre-merge-commit: not checked", stderr)
        self.assertIn("matches no prepared action (no_action_named)", stderr)
        [entry] = self.spool()
        self.assertEqual((entry["hook"], entry["state"], entry["commit"]),
                         ("post-merge", "unmatched", self.head()))
        self.assertEqual((self.records(), self.stored(self.case).state), ((), "open"))


class ConflictedMerges(HookedMerge):
    def setUp(self):
        super().setUp()
        self.advance("src/app.py", "destination change\n")

    def test_the_concluding_commit_goes_through_commit_integration(self):
        self.integration()
        started, stderr = self.merge_err(request="start", expect=1)
        action = started["action"]
        self.assertEqual(started["ledger_outcome"], "handed_off")
        self.assertNotIn("pre-merge-commit:", stderr)  # A stopped merge runs no merge hook.
        self.assertNotIn("post-merge:", stderr)
        (self.path / "src/app.py").write_text("resolved by a person\n")
        self.git(self.path, "add", "src/app.py")
        # Before the resolution is captured, a plain concluding commit is refused.
        refused = self.native("commit", "--no-edit", env=self.named(), expect=1)
        self.assertIn("ledgislate pre-commit: commit refused", refused)
        self.assertIn("resolution_not_captured", refused)
        self.cli("refresh", "--qualification", self.case, *self.here(), "--resolution",
                 "--request-id", "resolution")
        self.qualify("resolved")
        finished, stderr = self.merge_err("--continue", "--action", action, request="continue")
        self.assertEqual(finished["ledger_outcome"], "finalized")
        self.assertIn(f"ledgislate pre-commit: candidate ready for {self.case} action {action}",
                      stderr)
        self.assertIn(f"ledgislate post-commit: commit {finished['commit']} recorded for action "
                      f"{action}: finalized", stderr)
        [record] = self.records()
        self.assertEqual((record.intent.kind, dict(record.result.facts)["commit"]),
                         ("git.merge", finished["commit"]))
        self.assertEqual(self.handoff(), [(action, "completed", ("src/app.py",))])


class FastForwardAndSquash(HookedMerge):
    def ahead(self):
        self.git(self.path, "checkout", "--quiet", "-b", "ahead", "main")
        (self.path / "src/app.py").write_text("ahead of main\n")
        self.git(self.path, "commit", "--quiet", "-am", "ahead")
        self.git(self.path, "checkout", "--quiet", "main")

    def test_wrapped_fast_forward_is_observed_after_the_fact(self):
        (self.state / "GATES.md").write_text(catalogue("git.fast_forward"))
        self.ahead()
        self.case = self.begin("ff", "--integrate", "ahead", "--into", "main", "--mode",
                               "fast-forward")["qualification"]
        self.qualify("ff")
        result, stderr = self.merge_err()
        self.assertEqual(result["ledger_outcome"], "finalized")
        self.assertNotIn("pre-merge-commit:", stderr)  # No hook runs before a fast-forward.
        self.assertIn(f"ledgislate post-merge: commit {self.head()} recorded for action "
                      f"{result['action']}: finalized", stderr)
        [record] = self.records()
        self.assertEqual(dict(record.result.facts)["new"], self.head())

    def test_plain_fast_forward_of_a_prepared_action(self):
        (self.state / "GATES.md").write_text(catalogue("git.fast_forward"))
        self.ahead()
        old = self.head()
        self.case = self.begin("ff", "--integrate", "ahead", "--into", "main", "--mode",
                               "fast-forward")["qualification"]
        self.qualify("ff")
        self.prepare("plain-ff", "git.fast_forward")
        stderr = self.native("merge", "--ff-only", "ahead", env=self.named("plain-ff"))
        self.assertIn("recorded for action plain-ff: finalized", stderr)
        [record] = self.records()
        self.assertEqual(dict(record.result.facts),
                         {"ref": "refs/heads/main", "old": old, "new": self.head()})

    def test_staged_squash_is_never_consumed_and_its_commit_is_the_outcome(self):
        (self.state / "GATES.md").write_text(catalogue("git.squash"))
        self.case = self.begin("squash", "--integrate", "feature", "--into", "main", "--mode",
                               "squash")["qualification"]
        self.qualify("squash")
        staged, stderr = self.merge_err(request="stage", expect=1)
        self.assertEqual(staged["ledger_outcome"], "handed_off")
        self.assertIn("ledgislate post-merge: a staged squash is not an action outcome", stderr)
        case = self.stored(self.case)
        self.assertEqual((case.state, case.actions, case.preparations), ("open", (), ()))
        self.assertEqual(self.spool(), [])
        finished, stderr = self.merge_err("--continue", "--action", staged["action"],
                                          request="commit")
        self.assertEqual(finished["ledger_outcome"], "finalized")
        self.assertIn("ledgislate pre-commit: candidate ready", stderr)
        self.assertIn(f"ledgislate post-commit: commit {finished['commit']} recorded for action "
                      f"{staged['action']}: finalized", stderr)
        [record] = self.records()
        self.assertEqual((record.intent.kind, len(self.parents())), ("git.squash", 1))

    def test_plain_squash_with_a_named_action_records_nothing(self):
        (self.state / "GATES.md").write_text(catalogue("git.squash"))
        self.case = self.begin("squash", "--integrate", "feature", "--into", "main", "--mode",
                               "squash")["qualification"]
        self.qualify("squash")
        stderr = self.native("merge", "--squash", "feature", env=self.named("not-prepared"))
        self.assertIn("a staged squash is not an action outcome", stderr)
        self.assertEqual((self.records(), self.spool()), ((), []))


class Coverage(HookedMerge):
    def test_status_claims_only_installed_owned_hooks(self):
        status = self.cli("hooks", "status", "--repository", str(self.path))["result"]
        self.assertEqual([line.split(":", 1)[0] for line in status["accounting"]],
                         ["post-commit", "post-merge", "pre-commit", "pre-merge-commit"])
        self.assertTrue(any("conflicted" in line for line in status["not_covered"]))
        self.cli("hooks", "uninstall", "--repository", str(self.path), "--hook", "post-merge",
                 "--hook", "pre-merge-commit")
        edited = self.path / ".git" / "hooks" / "post-commit"
        edited.write_text(edited.read_text() + "# mine now\n")
        status = self.cli("hooks", "status", "--repository", str(self.path))["result"]
        self.assertEqual([line.split(":", 1)[0] for line in status["accounting"]],
                         ["pre-commit"])  # Removed and edited hooks claim nothing.


if __name__ == "__main__":
    unittest.main()
