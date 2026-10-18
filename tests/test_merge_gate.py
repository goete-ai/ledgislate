"""G13.1: the integrated branch and merge sequence through its public boundary.

Each row runs a real `ledgislate git merge` process around the actual Git in a
fresh repository and checks the final objects and refs, the separate accounting
of the outcome (action kind and state, handoffs, nothing consumed by an
intermediate state) and the evidence binding: a finalized action uses exactly
the results that currently clear its gates. Members' focused modules
(13.01-13.05) run beside this module and supply the remaining rows.
"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from test_ff_squash import catalogue
from test_merge_wrapper import GATES, MergeFixture


class ActionMatrix(MergeFixture):
    def clearing(self):
        case = self.stored(self.case)
        return sorted(g.selected for g in case.qualification.gates if g.selected)

    def assert_finalized(self, kind, result):
        case = self.stored(self.case)
        [record] = case.actions
        self.assertEqual((result["ledger_outcome"], record.intent.kind, record.state, case.state),
                         ("finalized", kind, "finalized", "closed_finalized"))
        # The consumed results are exactly the ones that cleared each gate.
        self.assertEqual(sorted(case.action_uses[0][1]), self.clearing())
        return case, record

    def test_merge_commit(self):
        self.integration()
        self.qualify("merge")
        main, feature = (self.git(self.path, "rev-parse", r) for r in ("main", "feature"))
        tree = dict(self.stored(self.case).candidates[-1].context)["result_tree"]
        result = self.merge()["result"]
        case, record = self.assert_finalized("git.merge", result)
        self.assertEqual(self.parents(), [main, feature])
        self.assertEqual("sha1:" + self.git(self.path, "rev-parse", "HEAD^{tree}"), tree)
        self.assertEqual(dict(record.result.facts)["commit"],
                         "sha1:" + self.git(self.path, "rev-parse", "main"))
        self.assertEqual(case.handoffs, ())

    def test_conflict_resume(self):
        self.advance("src/app.py", "destination change\n")
        self.integration()
        started = self.merge(request="start", expect=1)["result"]
        self.assertEqual((started["ledger_outcome"], self.stored(self.case).state),
                         ("handed_off", "open"))
        (self.path / "src/app.py").write_text("merged by hand\n")
        self.git(self.path, "add", "src/app.py")
        self.cli("refresh", "--qualification", self.case, *self.here(), "--resolution",
                 "--request-id", "resolution")
        self.qualify("resolved")
        result = self.merge("--continue", "--action", started["action"],
                            request="continue")["result"]
        case, record = self.assert_finalized("git.merge", result)
        self.assertEqual(record.intent.action_id, started["action"])
        self.assertEqual([(h.state, h.conflicts) for h in case.handoffs],
                         [("completed", ("src/app.py",))])
        self.assertEqual(len(self.parents()), 2)
        self.assertEqual(self.git(self.path, "show", "HEAD:src/app.py"), "merged by hand")

    def test_fast_forward(self):
        (self.state / "GATES.md").write_text(catalogue("git.fast_forward"))
        self.git(self.path, "checkout", "--quiet", "-b", "ahead", "main")
        (self.path / "src/app.py").write_text("ahead\n")
        self.git(self.path, "commit", "--quiet", "-am", "ahead")
        self.git(self.path, "checkout", "--quiet", "main")
        old, new = (self.git(self.path, "rev-parse", r) for r in ("main", "ahead"))
        objects = set(self.git(self.path, "rev-list", "--all").split())
        self.case = self.begin("ff", "--integrate", "ahead", "--into", "main", "--mode",
                               "fast-forward")["qualification"]
        self.qualify("ff")
        case, record = self.assert_finalized("git.fast_forward", self.merge()["result"])
        self.assertEqual(dict(record.result.facts),
                         {"ref": "refs/heads/main", "old": "sha1:" + old, "new": "sha1:" + new})
        self.assertEqual(set(self.git(self.path, "rev-list", "--all").split()), objects)

    def test_squash_preparation_and_commit(self):
        (self.state / "GATES.md").write_text(catalogue("git.squash"))
        self.case = self.begin("squash", "--integrate", "feature", "--into", "main",
                               "--mode", "squash")["qualification"]
        self.qualify("squash")
        main = self.git(self.path, "rev-parse", "main")
        staged = self.merge(request="stage", expect=1)["result"]
        case = self.stored(self.case)
        self.assertEqual((staged["ledger_outcome"], case.state, case.actions, case.action_uses),
                         ("handed_off", "open", (), ()))
        result = self.merge("--continue", "--action", staged["action"],
                            request="commit")["result"]
        case, record = self.assert_finalized("git.squash", result)
        self.assertEqual(self.parents(), [main])
        self.assertEqual([h.state for h in case.handoffs], ["completed"])

    def test_no_op(self):
        self.git(self.path, "branch", "contained", "main~1")
        self.case = self.begin("noop", "--integrate", "contained", "--into",
                               "main")["qualification"]
        head = self.git(self.path, "rev-parse", "main")
        result = self.merge(request="noop")["result"]
        case = self.stored(self.case)
        self.assertEqual((result["ledger_outcome"], result["external_outcome"]),
                         ("no_action", "not_run"))
        self.assertEqual((case.state, case.preparations, case.actions, case.handoffs),
                         ("open", (), (), ()))
        self.assertEqual(self.git(self.path, "rev-parse", "main"), head)


class Sequence(MergeFixture):
    def test_branch_link_drift_requalify_merge_and_keep_the_branch_case(self):
        branch = self.begin("branch", "--branch", "feature")["qualification"]
        for gate in ("test/unit", "review/diff"):
            self.done(branch, gate, "branch-" + gate)
        branch_before = self.stored(branch)
        self.integration()
        self.cli("link", "--qualification", self.case, "--from", branch, "--gate",
                 "test/unit", "--request-id", "link")
        for gate in ("review/diff", "test/integration"):
            self.done(self.case, gate, "integration-" + gate)
        self.advance("doc/readme.md", "destination moved again\n")  # Target drift.
        self.cli("refresh", "--qualification", self.case, *self.here(), "--request-id", "drift")
        stale = {g: r["applicability"] for g, r in self.gates(self.case).items()}
        self.assertEqual(stale, {"test/unit": "current", "review/diff": "stale",
                                 "test/integration": "stale"})
        self.assertEqual(self.merge(request="too-early", expect=2)["error"]["code"], "not_ready")
        for gate in ("review/diff", "test/integration"):
            self.done(self.case, gate, "requalified-" + gate)
        result = self.merge(request="merge")["result"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        case = self.stored(self.case)
        linked = next(link.result for link in case.links)
        self.assertIn(linked, case.action_uses[0][1])  # The linked branch evidence was used.
        self.assertEqual(self.stored(branch), branch_before)  # The branch case is unchanged.


if __name__ == "__main__":
    unittest.main()
