"""Task 12.03: produced trees, parents and final commit metadata, with real Git.

`review/diff` here binds the final message (`"context":["message"]`). Its
qualified identity comes from the captured `-m` values; the produced commit's
actual message is compared only after Git created the object. Every mismatch
stays observed-unqualified: nothing is reset, amended or rolled back.
"""

import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.git.invocation import final_message, parse_invocation
from test_cli_recording import WAIVABLE
from test_git_commit_wrapper import GATES, WrapperFixture

# review/diff is the only whole-candidate gate in the example catalogue.
MESSAGE_GATE = WAIVABLE.replace('"inputs":{"mode":"candidate"}',
                                '"inputs":{"mode":"candidate","context":["message"]}')
assert MESSAGE_GATE.count('"context":["message"]') == 1


class MetadataFixture(WrapperFixture):
    catalogue = MESSAGE_GATE
    argv = ("-m", "Add parser  ", "-m", "", "-m", "Body line\t\n\n\nlast")

    def setUp(self):
        super().setUp()
        (self.state / "GATES.md").write_text(self.catalogue)
        self.case = self.cli("begin", *self.here(), "--profile", "commit", "--commit-args",
                             json.dumps(self.argv), "--request-id", "metadata-begin"
                             )["result"]["qualification"]
        for gate in GATES:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", "metadata-" + gate)
        self.prepared_tree = self.stored().candidates[-1].context

    def message_digest(self, rev="HEAD"):
        raw = self.git(self.repo_path, "cat-file", "commit", rev)
        return "sha256:" + hashlib.sha256((raw.split("\n\n", 1)[1] + "\n").encode()).hexdigest()

    def assert_unqualified_and_kept(self, result, reasons):
        self.assertEqual((result["external_outcome"], result["ledger_outcome"], result["reasons"]),
                         ("succeeded", "observed-unqualified", reasons))
        case = self.stored()
        self.assertEqual((case.state, case.action_uses), ("open", ()))
        # No automatic repair: the produced commit stays where Git put it.
        self.assertEqual("sha1:" + self.git(self.repo_path, "rev-parse", "HEAD"), result["commit"])
        self.assertTrue(all(g.epoch == 0 for g in case.qualification.gates))


class FinalMessage(MetadataFixture):
    def test_matching_final_message_finalizes_and_equals_native_cleanup(self):
        context = dict(self.stored().candidates[-1].context)
        result = self.wrapper(*self.argv, request="same-message")[0]["result"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        self.assertEqual(context["message"], self.message_digest())
        self.assertEqual(self.git(self.repo_path, "log", "-1", "--format=%B"),
                         "Add parser\n\nBody line\n\nlast")

    def test_commit_msg_hook_altering_the_message_is_observed_unqualified(self):
        self.hook("commit-msg", 'printf "\\nSigned-off-by: Hook <h@example.invalid>\\n" >> "$1"\n')
        result = self.wrapper(*self.argv, request="altered", expect=1)[0]["result"]
        self.assert_unqualified_and_kept(result, ["message_differs"])
        self.assertEqual(self.commits(), 2)

    def test_a_different_message_than_qualified_refuses_before_git(self):
        error = self.wrapper("-m", "Something else", request="other", expect=2)[0]["error"]
        self.assertEqual(error["code"], "not_ready")
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)

    def test_editor_message_is_unknown_so_a_message_gate_refuses_before_git(self):
        before = self.stored()
        error = self.wrapper(request="editor", env={"GIT_EDITOR": "true"}, expect=2)[0]["error"]
        self.assertEqual(error["code"], "not_ready")
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)
        # The refused preparation published nothing; an editor's message has no
        # qualified identity before Git runs (no `message` context value).
        self.assertEqual(self.stored(), before)
        self.cli("refresh", *self.here(), "--commit-args", "[]", "--request-id", "no-message")
        self.assertNotIn("message", dict(self.stored().candidates[-1].context))
        gates = {g["gate"]: g for g in self.cli("check", *self.here(), expect=1)["result"]["gates"]}
        self.assertEqual(gates["review/diff"]["applicability"], "unknown")
        self.assertTrue(gates["test/unit"]["ready"])  # Content-only gates are unaffected.


class UnboundMessage(MetadataFixture):
    catalogue = WAIVABLE

    def test_without_a_message_gate_an_altered_message_still_finalizes(self):
        self.hook("commit-msg", 'printf "\\nTrailer: added\\n" >> "$1"\n')
        result = self.wrapper(*self.argv, request="unbound")[0]["result"]
        self.assertEqual((result["ledger_outcome"], result["reasons"]), ("finalized", []))


class TreesAndParents(MetadataFixture):
    def prepare(self):
        return self.cli("action", "prepare", *self.here(), "--action", "manual",
                        "--commit-args", json.dumps(self.argv), "--request-id", "manual")

    def observe(self, commit, expect=0):
        return self.cli("action", "observe", *self.here(), "--action", "manual", "--commit",
                        commit, "--request-id", "observe-" + commit[:8], expect=expect)

    def test_correct_tree_with_moved_parent_is_observed_unqualified(self):
        self.prepare()
        # Someone advances the branch without touching the index or work tree.
        tree = self.git(self.repo_path, "rev-parse", "HEAD^{tree}")
        other = self.git(self.repo_path, "commit-tree", tree, "-p", "HEAD", "-m", "moved")
        self.git(self.repo_path, "update-ref", "refs/heads/main", other)
        self.git(self.repo_path, "commit", "--quiet", *self.argv)
        commit = self.git(self.repo_path, "rev-parse", "HEAD")
        self.assertEqual("sha1:" + self.git(self.repo_path, "rev-parse", "HEAD^{tree}"),
                         dict(self.stored().candidates[-1].context)["tree"])
        result = self.observe(commit)["result"]
        self.assertEqual((result["state"], result["reasons"]),
                         ("observed-unqualified", ["parents_differ"]))
        self.assertEqual(self.cli("action", "finalize", *self.here(), "--action", "manual",
                                  "--request-id", "finish", expect=2)["error"]["code"],
                         "not_ready")

    def test_correct_tree_and_parents_with_other_message_is_not_reconciled_as_success(self):
        self.prepare()
        tree = self.git(self.repo_path, "write-tree")
        forged = self.git(self.repo_path, "commit-tree", tree, "-p", "HEAD", "-m", "not qualified")
        self.git(self.repo_path, "update-ref", "refs/heads/main", forged)
        diagnosis = self.cli("action", "diagnose", *self.here(), "--action",
                             "manual")["result"]
        self.assertEqual(diagnosis["diagnosis"], "ambiguous")
        self.assertEqual(diagnosis["current"]["mismatches"], ["message_differs"])
        result = self.cli("action", "reconcile", *self.here(), "--action", "manual", "--commit",
                          forged, "--request-id", "reconcile")["result"]
        self.assertEqual((result["state"], result["reasons"]),
                         ("observed-unqualified", ["message_differs"]))
        self.assertEqual(self.stored().state, "open")

    def test_index_changed_by_another_hook_is_observed_unqualified(self):
        self.hook("pre-commit", "printf 'hook bytes\\n' > src/app.py\ngit add -- src/app.py\n")
        result = self.wrapper(*self.argv, request="hooked", expect=1)[0]["result"]
        self.assert_unqualified_and_kept(result, ["tree_differs"])

    def test_commit_object_claims_must_name_this_repository_commit(self):
        self.prepare()
        tree = self.git(self.repo_path, "write-tree")
        missing = self.observe(tree)["result"]  # A tree object is not a commit.
        self.assertEqual((missing["state"], missing["reasons"]), ("unresolved", ["object_missing"]))
        self.git(self.repo_path, "commit", "--quiet", *self.argv)
        commit = self.git(self.repo_path, "rev-parse", "HEAD")
        foreign = self.observe("sha256:" + commit)["result"]  # Wrong object-format tag.
        self.assertEqual((foreign["state"], foreign["reasons"]), ("unresolved", ["object_missing"]))
        self.assertEqual(self.observe("HEAD", expect=2)["error"]["code"], "invalid_request")
        tagged = self.observe("sha1:" + commit)["result"]
        self.assertEqual((tagged["state"], tagged["result"]["commit"]),
                         ("observed", "sha1:" + commit))


class EmptyCommits(MetadataFixture):
    argv = ("--allow-empty", "-m", "Empty marker")

    def test_qualified_empty_commit_and_refused_empty_commit(self):
        # Make the index equal HEAD first, then qualify an explicitly empty commit.
        self.git(self.repo_path, "commit", "--quiet", "-m", "everything")
        self.case = self.cli("begin", *self.here(), "--profile", "commit", "--commit-args",
                             json.dumps(self.argv), "--request-id", "empty-begin"
                             )["result"]["qualification"]
        for gate in GATES:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", "empty-" + gate)
        result = self.wrapper(*self.argv, request="empty")[0]["result"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD^{tree}"),
                         self.git(self.repo_path, "rev-parse", "HEAD~1^{tree}"))
        # Without --allow-empty, Git itself refuses: a verified abort, no commit.
        self.case = self.cli("begin", *self.here(), "--profile", "commit", "--commit-args",
                             json.dumps(["-m", "Empty marker"]), "--request-id", "plain-begin"
                             )["result"]["qualification"]
        for gate in GATES:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", "plain-" + gate)
        before = self.commits()
        refused = self.wrapper("-m", "Empty marker", request="plain", expect=1)[0]["result"]
        self.assertEqual((refused["external_outcome"], refused["ledger_outcome"]),
                         ("failed", "aborted"))
        self.assertEqual(self.commits(), before)


class MessageOracle(unittest.TestCase):
    def test_parser_collects_every_message_form_in_order(self):
        invocation = parse_invocation(("-qm", "one", "--message=two", "--message", "three",
                                       "-mfour", "--", "-m"))
        self.assertEqual(invocation.messages, ("one", "two", "three", "four"))
        self.assertEqual(final_message(("a  ", "", "b\n\n\nc\t")), b"a\n\nb\n\nc\n")
        self.assertEqual(final_message(("",)), b"")


if __name__ == "__main__":
    unittest.main()
