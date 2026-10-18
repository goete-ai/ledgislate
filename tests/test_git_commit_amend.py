"""Task 12.04: first, detached and amended commits through the real wrapper.

An amend is a rewrite-related action: its candidate binds HEAD's own parents,
the new tree and message, and the replaced commit (`amends`). The verified
old/new relation is exposed for the later rewrite subsystem without touching
the original receipt of the action that produced the replaced commit.
"""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.wiring import FileLedger
from test_git_commit_metadata import MESSAGE_GATE
from test_git_commit_wrapper import GATES, WrapperFixture


class AmendFixture(WrapperFixture):
    def begin(self, argv, request, *, successor=None):
        extra = ("--successor-of", successor) if successor else ()
        self.case = self.cli("begin", *self.here(), "--profile", "commit", "--commit-args",
                             json.dumps(argv), "--request-id", request, *extra
                             )["result"]["qualification"]
        return self.case

    def clear(self, prefix, gates=GATES):
        for gate in gates:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", f"{prefix}-{gate}")

    def gates(self, expect):
        return {g["gate"]: g for g in self.cli("check", *self.here(), expect=expect)["result"]["gates"]}

    def oid(self, rev="HEAD"):
        return "sha1:" + self.git(self.repo_path, "rev-parse", rev)

    def parents(self, rev="HEAD"):
        line = self.git(self.repo_path, "rev-list", "--parents", "-n", "1", rev).split()[1:]
        return " ".join("sha1:" + p for p in line)


class FirstAndDetached(AmendFixture):
    def test_first_commit_has_an_explicit_empty_parent_vector(self):
        self.repo_path = self.repo("unborn repository", commit=False)
        for name in ("src/app.py", "test/unit/t.py", "test/integration/t.py"):
            (self.repo_path / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo_path / name).write_text(name)
        self.git(self.repo_path, "add", ".")
        error = self.cli("begin", *self.here(), "--profile", "commit", "--commit-args",
                         '["--amend","-m","x"]', "--request-id", "unborn-amend", expect=2)["error"]
        self.assertIn("needs an existing HEAD commit", error["message"])
        self.begin(["-m", "First commit"], "first")
        candidate = self.stored().candidates[-1]
        self.assertEqual(dict(candidate.context)["parents"], "")
        self.assertNotIn("amends", dict(candidate.context))
        self.clear("first")
        result = self.wrapper("-m", "First commit", request="first")[0]["result"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        [record] = self.stored().actions
        self.assertEqual(dict(record.intent.expected_external_state)["head"], "none")
        self.assertEqual(dict(record.result.facts)["parents"], "")
        self.assertEqual(self.parents(), "")  # A root commit, not a fabricated HEAD.
        self.assertEqual(result["commit"], self.oid())
        self.assertIsNone(result["rewrite"])

    def test_detached_commit_is_verified_through_head(self):
        before_main = self.oid("refs/heads/main")
        self.git(self.repo_path, "checkout", "--quiet", "--detach")
        self.begin(["-m", "Detached work"], "detached")
        self.clear("detached")
        result = self.wrapper("-m", "Detached work", request="detached")[0]["result"]
        self.assertEqual((result["ledger_outcome"], result["commit"]), ("finalized", self.oid()))
        [record] = [r for r in self.stored().actions]
        facts = dict(record.result.facts)
        self.assertEqual((facts["ref"], facts["parents"]), ("HEAD", before_main))
        self.assertEqual(dict(record.intent.expected_external_state)["ref"], "detached")
        self.assertEqual(self.oid("refs/heads/main"), before_main)  # No branch moved.


class Amend(AmendFixture):
    def setUp(self):
        super().setUp()
        (self.state / "GATES.md").write_text(MESSAGE_GATE)
        self.git(self.repo_path, "commit", "--quiet", "-m", "WIP")  # A native HEAD to amend.
        self.wip, self.wip_parents = self.oid(), self.parents()

    def test_message_only_amend_reuses_content_results_but_not_message_checks(self):
        self.begin(["--amend", "-m", "Final title"], "amend-1")
        context = dict(self.stored().candidates[-1].context)
        self.assertEqual((context["parents"], context["amends"]), (self.wip_parents, self.wip))
        self.clear("amend-1")
        selected = {g.id: g.selected for g in self.stored().qualification.gates}
        self.cli("refresh", *self.here(), "--commit-args", '["--amend","-m","Better title"]',
                 "--request-id", "reword")
        gates = self.gates(1)
        self.assertEqual({name: (row["ready"], row["applicability"]) for name, row in gates.items()},
                         {"test/unit": (True, "current"), "test/integration": (True, "current"),
                          "review/diff": (False, "stale")})
        # Reused, not re-recorded: the content results are the original ones.
        current = {g.id: g.selected for g in self.stored().qualification.gates}
        self.assertEqual({g: current[g] for g in ("test/unit", "test/integration")},
                         {g: selected[g] for g in ("test/unit", "test/integration")})
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "Reread title",
                 "--request-id", "reword-review")
        tree = self.git(self.repo_path, "rev-parse", "HEAD^{tree}")
        result = self.wrapper("--amend", "-m", "Better title", request="reword")[0]["result"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        self.assertEqual(result["rewrite"], {"operation": "amend", "old": self.wip,
                                             "new": self.oid(), "source": "verified_action",
                                             "action": result["action"], "qualified": True})
        self.assertEqual((self.parents(), self.git(self.repo_path, "rev-parse", "HEAD^{tree}")),
                         (self.wip_parents, tree))
        self.assertEqual(self.git(self.repo_path, "log", "-1", "--format=%s"), "Better title")
        self.assertEqual(self.commits(), 2)  # Replaced, not added.

    def test_content_changing_amend_invalidates_content_results(self):
        self.begin(["--amend", "-m", "Same title"], "amend-2")
        self.clear("amend-2")
        (self.repo_path / "src/app.py").write_text("changed while amending\n")
        self.git(self.repo_path, "add", "src/app.py")
        self.cli("refresh", *self.here(), "--request-id", "content")  # Same argv is preserved.
        gates = self.gates(1)
        self.assertEqual({name: row["ready"] for name, row in gates.items()},
                         {"test/unit": False, "test/integration": False, "review/diff": False})
        self.assertEqual(self.wrapper("--amend", "-m", "Same title", request="early",
                                      expect=2)[0]["error"]["code"], "not_ready")
        self.clear("amend-2-again")
        result = self.wrapper("--amend", "-m", "Same title", request="content")[0]["result"]
        self.assertEqual((result["ledger_outcome"], result["rewrite"]["old"]),
                         ("finalized", self.wip))
        self.assertEqual(self.git(self.repo_path, "show", "HEAD:src/app.py"),
                         "changed while amending")

    def test_no_edit_amend_binds_the_existing_message_and_editor_amend_is_unknown(self):
        self.begin(["--amend", "--no-edit"], "no-edit")
        self.clear("no-edit")
        # The fixture pins commit dates; a later committer date (as in real use)
        # keeps the rewrite from reproducing the identical object.
        result = self.wrapper("--amend", "--no-edit", request="no-edit",
                              env={"GIT_COMMITTER_DATE": "2026-01-02T00:00:00Z"})[0]["result"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        self.assertEqual(self.git(self.repo_path, "log", "-1", "--format=%s"), "WIP")
        self.begin(["--amend"], "editor", successor=self.case)
        self.assertNotIn("message", dict(self.stored().candidates[-1].context))
        self.assertFalse(self.gates(1)["review/diff"]["ready"])

    def test_amend_reproducing_the_identical_object_is_not_claimed_as_a_rewrite(self):
        # Pinned dates, same tree, parents and message: Git rewrites HEAD to the
        # very same object. The branch never moved, so nothing is finalized.
        self.begin(["--amend", "--no-edit"], "identical")
        self.clear("identical")
        result = self.wrapper("--amend", "--no-edit", request="identical", expect=1)[0]["result"]
        self.assertEqual((result["ledger_outcome"], result["reasons"], result["rewrite"]),
                         ("pending", ["git_succeeded_without_commit"], None))
        self.assertEqual(self.oid(), self.wip)
        self.assertEqual(self.stored().state, "open")


class OriginalAndCurrentReceipts(AmendFixture):
    def test_amending_a_finalized_commit_keeps_the_original_receipt(self):
        original = self.wrapper("-m", "Original", request="original")[0]["result"]
        first_case, commit = self.case, original["commit"]
        before = self.stored()
        self.begin(["--amend", "-m", "Reworded"], "successor", successor=first_case)
        self.clear("successor")
        amended = self.wrapper("--amend", "-m", "Reworded", request="amend")[0]["result"]
        self.assertEqual(amended["rewrite"]["old"], commit)
        self.assertEqual((amended["rewrite"]["new"], amended["commit"]), (self.oid(), self.oid()))
        self.assertNotEqual(commit, self.oid())
        # The original action, its case and its exact receipt are unchanged.
        self.case = first_case
        self.assertEqual(self.stored(), before)
        replay, _ = self.wrapper("-m", "Original", request="original")
        self.assertEqual(replay["publication"]["state"], "replayed")
        self.assertEqual((replay["result"]["commit"], replay["result"]["rewrite"]), (commit, None))
        diagnosis = self.cli("action", "diagnose", "--qualification", first_case,
                             *self.here(), "--action", original["action"])["result"]
        self.assertEqual((diagnosis["diagnosis"], diagnosis["result"]["commit"]),
                         ("finalized", commit))
        self.assertIsNone(diagnosis["rewrite"])
        # The replaced object still exists; only the branch moved to its rewrite.
        self.git(self.repo_path, "cat-file", "-e", commit.split(":", 1)[1] + "^{commit}")


class NestedAmend(AmendFixture):
    def test_amend_over_a_nested_parent_tree_is_captured_and_recorded_as_lineage(self):
        # 19.03: the private selection lacked the parent's nested trees, so an
        # amend whose parent had subdirectories was refused before Git; and a
        # wrapper-only amend left no lineage without the post-rewrite hook.
        original = self.wrapper("-m", "Original", request="original")[0]["result"]
        self.assertIn("src/app.py", self.git(self.repo_path, "ls-tree", "-r", "--name-only",
                                             "HEAD"))
        (self.repo_path / "src/app.py").write_text("second\n")
        self.git(self.repo_path, "add", "src/app.py")
        self.git(self.repo_path, "commit", "--quiet", "-m", "nested parent")
        self.begin(["--amend", "-m", "Reworded"], "nested", successor=self.case)
        self.clear("nested")
        envelope = self.wrapper("--amend", "-m", "Reworded", request="amend")[0]
        amended = envelope["result"]
        self.assertEqual(amended["ledger_outcome"], "finalized")
        self.assertEqual(self.parents(), original["commit"])
        ledger = FileLedger()
        root = ledger.admit_root(str(self.state))
        [event] = ledger.load_lineage(root).events
        self.assertEqual((event.operation, event.source.kind), ("amend", "verified_action"))
        self.assertEqual((event.relations[0].originals, event.relations[0].replacements),
                         ((amended["rewrite"]["old"],), (amended["commit"],)))
        replay = self.wrapper("--amend", "-m", "Reworded", request="amend")[0]
        self.assertEqual(replay["publication"]["state"], "replayed")
        self.assertEqual(len(ledger.load_lineage(root).events), 1)


if __name__ == "__main__":
    unittest.main()
