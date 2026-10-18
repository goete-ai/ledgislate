"""Task 13.04: fast-forward and squash are different action outcomes, with real Git.

A fast-forward is verified by the destination ref's old and new values; no
commit is created. A squash only stages content: that is a non-consuming
handoff, and the later single-parent commit is the action. An up-to-date merge
is recorded as no action. Destination movement races never attribute or
consume anything they did not verify.
"""

import contextlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.cli import merge as merge_wrapper
from ledgislate.wiring import main
from test_integration_cases import CATALOGUE
from test_merge_wrapper import MergeFixture


def catalogue(action):
    return CATALOGUE.replace('"action":"git.commit"', f'"action":"{action}"')


class FastForwards(MergeFixture):
    def setUp(self):
        super().setUp()
        (self.state / "GATES.md").write_text(catalogue("git.fast_forward"))
        self.git(self.path, "checkout", "--quiet", "-b", "ahead", "main")
        (self.path / "src/app.py").write_text("ahead of main\n")
        self.git(self.path, "commit", "--quiet", "-am", "ahead")
        self.git(self.path, "checkout", "--quiet", "main")

    def ff_case(self, request="ff"):
        self.case = self.begin(request, "--integrate", "ahead", "--into", "main",
                               "--mode", "fast-forward")["qualification"]
        return self.case

    def advance_main_ref(self):
        tree = self.git(self.path, "rev-parse", "main^{tree}")
        moved = self.git(self.path, "commit-tree", tree, "-p", "main", "-m", "moved")
        self.git(self.path, "update-ref", "refs/heads/main", moved)
        return moved

    def test_fast_forward_moves_the_ref_without_creating_a_commit(self):
        old, new = (self.git(self.path, "rev-parse", r) for r in ("main", "ahead"))
        self.ff_case()
        self.qualify("ff")
        commits = set(self.git(self.path, "rev-list", "--all").split())
        result = self.merge()["result"]
        self.assertEqual((result["ledger_outcome"], result["commit"]), ("finalized", None))
        self.assertEqual(self.git(self.path, "rev-parse", "main"), new)
        self.assertEqual(set(self.git(self.path, "rev-list", "--all").split()), commits)
        [record] = self.stored(self.case).actions
        self.assertEqual(dict(record.result.facts), {"ref": "refs/heads/main",
                                                     "old": "sha1:" + old, "new": "sha1:" + new})
        self.assertEqual(record.intent.kind, "git.fast_forward")

    def test_impossible_fast_forward_is_refused_before_git(self):
        self.ff_case()
        self.qualify("moved")
        moved = self.advance_main_ref()  # The destination diverged after qualification.
        error = self.merge(request="diverged", expect=2)["error"]
        self.assertEqual(error["code"], "conflict")
        self.assertEqual(self.git(self.path, "rev-parse", "main"), moved)
        self.assertEqual(self.stored(self.case).actions, ())

    def test_ff_only_failure_from_a_racing_destination_is_unresolved_and_not_attributed(self):
        self.ff_case()
        self.qualify("race")
        verify = merge_wrapper._MergeWrapper._verify
        raced = {}

        def verify_then_move(wrapper):
            problems = verify(wrapper)
            raced["moved"] = self.advance_main_ref()  # After the last check, before Git.
            return problems

        out = io.StringIO()
        with mock.patch.object(merge_wrapper._MergeWrapper, "_verify", verify_then_move), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            status = main(["git", "merge", "--state-root", str(self.state), "--repository",
                           str(self.path), "--qualification", self.case, "--request-id",
                           "race", "--json"])
        result = json.loads(out.getvalue())["result"]
        self.assertEqual(status, 1)
        self.assertNotEqual(result["git"]["exit_status"], 0)  # git merge --ff-only refused.
        self.assertEqual((result["external_outcome"], result["ledger_outcome"],
                          result["reasons"]), ("failed", "unresolved",
                                               ["ref_moved_after_git_failure"]))
        [record] = self.stored(self.case).actions
        self.assertEqual((record.state, record.result), ("unresolved", None))
        self.assertEqual(self.git(self.path, "rev-parse", "main"), raced["moved"])

    def test_up_to_date_integrations_are_recorded_as_no_action(self):
        self.case = self.begin("same", "--integrate", "main", "--into", "main",
                               "--mode", "fast-forward")["qualification"]
        head = self.git(self.path, "rev-parse", "HEAD")
        result = self.merge(request="noop")["result"]
        self.assertEqual((result["ledger_outcome"], result["external_outcome"]),
                         ("no_action", "not_run"))
        self.assertEqual(self.git(self.path, "rev-parse", "HEAD"), head)
        self.assertEqual((self.stored(self.case).state, self.stored(self.case).preparations),
                         ("open", ()))
        self.assertEqual(self.merge(request="noop")["publication"]["state"], "replayed")
        # A merge of a source the destination already contains is no action too.
        (self.state / "GATES.md").write_text(catalogue("git.merge"))
        self.git(self.path, "branch", "older", "main~1")
        self.case = self.begin("older", "--integrate", "older", "--into", "main")["qualification"]
        self.assertEqual(self.merge(request="noop-merge")["result"]["ledger_outcome"],
                         "no_action")
        self.assertEqual(self.git(self.path, "rev-parse", "HEAD"), head)


class Squashes(MergeFixture):
    def setUp(self):
        super().setUp()
        (self.state / "GATES.md").write_text(catalogue("git.squash"))

    def squash_case(self):
        self.case = self.begin("squash", "--integrate", "feature", "--into", "main",
                               "--mode", "squash")["qualification"]
        return self.case

    def test_squash_stages_without_closing_then_edit_requalify_and_single_parent_commit(self):
        self.squash_case()
        self.qualify("squash")
        main_tip = self.git(self.path, "rev-parse", "main")
        started = self.merge(request="stage", expect=1)["result"]
        action = started["action"]
        self.assertEqual(started["ledger_outcome"], "handed_off")
        self.assertTrue((self.path / ".git" / "SQUASH_MSG").exists())
        self.assertIsNone(self.merge_head())
        self.assertEqual(self.git(self.path, "rev-parse", "HEAD"), main_tip)
        case = self.stored(self.case)
        self.assertEqual((case.state, case.preparations, case.action_uses), ("open", (), ()))
        self.assertEqual(self.handoff(), [(action, "in_progress", ())])
        (self.path / "src/app.py").write_text("edited after squashing\n")
        self.git(self.path, "add", "src/app.py")
        refused = self.merge("--continue", "--action", action, request="early", expect=2)
        self.assertIn("staged index differs", refused["error"]["message"])
        self.cli("refresh", "--qualification", self.case, *self.here(), "--resolution",
                 "--request-id", "edited")
        self.assertEqual(self.gates(self.case)["test/unit"]["applicability"], "stale")
        self.qualify("requalified")
        finished = self.merge("--continue", "--action", action, request="commit")["result"]
        self.assertEqual((finished["action"], finished["ledger_outcome"]), (action, "finalized"))
        self.assertEqual(self.parents(), [main_tip])  # Single parent: the destination tip.
        self.assertEqual(self.git(self.path, "show", "HEAD:src/app.py"), "edited after squashing")
        self.assertIn("Squashed commit", self.git(self.path, "log", "-1", "--format=%B"))
        [record] = self.stored(self.case).actions
        self.assertEqual(record.intent.kind, "git.squash")
        self.assertEqual(self.handoff(), [(action, "completed", ())])
        context = dict(self.stored(self.case).candidates[-1].context)
        self.assertEqual((context["source_tip"], context["destination_tip"]),
                         ("sha1:" + self.git(self.path, "rev-parse", "feature"), "sha1:" + main_tip))

    def test_destination_movement_during_a_staged_squash_blocks_its_commit(self):
        self.squash_case()
        self.qualify("race")
        action = self.merge(request="stage", expect=1)["result"]["action"]
        tree = self.git(self.path, "rev-parse", "main^{tree}")
        moved = self.git(self.path, "commit-tree", tree, "-p", "main", "-m", "someone else")
        self.git(self.path, "update-ref", "refs/heads/main", moved)
        refused = self.merge("--continue", "--action", action, request="moved", expect=2)
        self.assertIn("no longer stopped", refused["error"]["message"])
        self.assertEqual(self.git(self.path, "rev-parse", "main"), moved)
        self.assertEqual(self.stored(self.case).actions, ())
        self.assertEqual(self.stored(self.case).state, "open")

    def test_an_abandoned_squash_is_recorded_after_the_index_is_restored(self):
        self.squash_case()
        action = self.merge(request="stage", expect=1)["result"]["action"]
        refused = self.merge("--abort", "--action", action, request="dirty", expect=2)
        self.assertIn("restore the index", refused["error"]["message"])
        self.git(self.path, "reset", "--quiet", "--merge")
        aborted = self.merge("--abort", "--action", action, request="abort")["result"]
        self.assertEqual(aborted["ledger_outcome"], "merge_aborted")
        self.assertEqual(self.handoff(), [(action, "aborted", ())])
        self.assertEqual(self.stored(self.case).state, "open")


if __name__ == "__main__":
    unittest.main()
