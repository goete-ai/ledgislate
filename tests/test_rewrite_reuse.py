"""Task 15.03: reevaluating result applicability across rewritten objects.

Real Git rewrites produce related commits; their branch cases are compared
gate by gate through `rewrite reuse`. Four gates expose the dimensions:

- `test/unit` declares source and unit paths (content only);
- `review/diff` covers the whole tree;
- `test/integration` also declares the `parents` context (base-sensitive);
- `review/message` declares the `message` context (metadata).

A pass is reused only where a recorded relation links the commits and the
exact projection still matches; resets survive every mapping, and a patch-id
match is a suggestion, never a reuse decision.
"""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from test_cli_workspace import GATES
from test_integration_cases import IntegrationFixture

PARENTS = '"inputs":{"mode":"declared","sets":["source","shared","integration"],' \
          '"context":["parents"]}'
MESSAGE_GATE = """
- [ ] **review/message — Review the commit message**

<!-- gate: {"id":"review/message","required":true,"requires":[],"after":[],"consumes":[],"inputs":{"mode":"declared","sets":["source"],"context":["message"]},"evidence":{"accept":["message","file","directory","execution"]}} -->

Review the exact commit message.
"""
CATALOGUE = GATES.replace(
    '"inputs":{"mode":"declared","sets":["source","shared","integration"]}', PARENTS).replace(
    '"gates":["test/unit","test/integration","review/diff"]',
    '"gates":["test/unit","test/integration","review/diff","review/message"]') + MESSAGE_GATE
ALL = ("test/unit", "test/integration", "review/diff", "review/message")


class ReuseFixture(IntegrationFixture):
    def setUp(self):
        super().setUp()
        (self.state / "GATES.md").write_text(CATALOGUE)
        self.mapped = 0

    def branch_case(self, ref, request):
        return self.begin(request, "--branch", ref)["qualification"]

    def qualify(self, case, prefix):
        for gate in ALL:
            self.done(case, gate, f"{prefix}-{gate}")
        self.assertEqual({g: r["ready"] for g, r in self.gates(case, expect=0).items()},
                         dict.fromkeys(ALL, True))

    def mapping(self, operation, relations):
        self.mapped += 1
        path = self.base / f"map {self.mapped}.json"
        path.write_text(json.dumps({"ledgislate_rewrite_map": 1, "operation": operation,
                                    "object_format": "sha1", "relations": relations}))
        return self.cli("rewrite", "import", *self.here(), "--file", str(path))["result"]

    def reuse(self, target, source, request, expect=0):
        return self.cli("rewrite", "reuse", "--qualification", target, "--from", source,
                        "--request-id", request, expect=expect)

    def commit_tree(self, tree, *parents, message="feature work"):
        args = [a for p in parents for a in ("-p", p)]
        return self.git(self.path, "commit-tree", tree, *args, "-m", message)

    def outcome(self, result):
        return {row["gate"]: row["reused"] for row in result["decisions"]}


class MetadataAndBases(ReuseFixture):
    def test_message_only_amend_keeps_source_checks_but_not_the_message_gate(self):
        source = self.branch_case("feature", "original")
        self.qualify(source, "original")
        old = self.tip("feature")
        self.git(self.path, "checkout", "--quiet", "feature")
        self.git(self.path, "commit", "--quiet", "--amend", "-m", "feature work, reworded")
        self.git(self.path, "checkout", "--quiet", "main")
        new = self.tip("feature")
        self.mapping("amend", [{"originals": [old], "replacements": [new]}])
        target = self.branch_case("feature", "amended")
        result = self.reuse(target, source, "reuse-amend")["result"]
        self.assertEqual(self.outcome(result), {"test/unit": True, "test/integration": True,
                                                "review/diff": True, "review/message": False})
        self.assertEqual((result["source_commit"], result["target_commit"]), (old, new))
        self.assertIn("not current for this case's inputs", next(
            r["reason"] for r in result["decisions"] if r["gate"] == "review/message"))
        gates = self.gates(target)
        self.assertEqual({g: r["ready"] for g, r in gates.items()},
                         {"test/unit": True, "test/integration": True, "review/diff": True,
                          "review/message": False})
        # Provenance: the reused pass keeps its original candidate and epoch.
        case = self.stored(target)
        linked = {link.gate: link for link in case.links}
        original = self.stored(source)
        self.assertEqual(linked["test/unit"].source_candidate,
                         next(r.candidate_id for r in original.qualification.results
                              if r.gate_id == "test/unit"))
        # The exact request replays; nothing is linked twice.
        again = self.reuse(target, source, "reuse-amend")["result"]
        self.assertEqual(again["reused"], result["reused"])
        self.assertEqual(len(self.stored(target).links), 3)

    def test_byte_equal_tree_with_changed_parents_invalidates_base_sensitive_results(self):
        source = self.branch_case("feature", "original")
        self.qualify(source, "original")
        old = self.tip("feature")
        # The same tree and message on another parent (a reparenting rewrite).
        reparented = self.commit_tree(self.tip("feature^{tree}")[5:], self.tip("main")[5:])
        self.git(self.path, "branch", "reparented", reparented)
        self.mapping("rebase", [{"originals": [old], "replacements": [reparented]}])
        target = self.branch_case("reparented", "reparented")
        result = self.reuse(target, source, "reuse-reparent")["result"]
        self.assertEqual(self.outcome(result), {"test/unit": True, "test/integration": False,
                                                "review/diff": True, "review/message": True})

    def test_rebase_onto_a_changed_base_invalidates_integration_sensitive_results(self):
        source = self.branch_case("feature", "original")
        self.qualify(source, "original")
        old = self.tip("feature")
        self.git(self.path, "checkout", "--quiet", "feature")
        self.git(self.path, "rebase", "--quiet", "main")  # main changed doc/readme.md.
        self.git(self.path, "checkout", "--quiet", "main")
        new = self.tip("feature")
        self.mapping("rebase", [{"originals": [old], "replacements": [new]}])
        target = self.branch_case("feature", "rebased")
        result = self.reuse(target, source, "reuse-rebase")["result"]
        # Source paths are unchanged; the whole tree and the base are not.
        self.assertEqual(self.outcome(result), {"test/unit": True, "test/integration": False,
                                                "review/diff": False, "review/message": True})

    def test_whitespace_patch_id_collision_is_only_a_suggestion(self):
        source = self.branch_case("feature", "original")
        self.qualify(source, "original")
        old = self.tip("feature")
        self.git(self.path, "checkout", "--quiet", "-b", "spaced", "feature~1")
        (self.path / "src/app.py").write_text("feature  change\n")  # Whitespace only.
        self.git(self.path, "commit", "--quiet", "-am", "feature work")
        self.git(self.path, "checkout", "--quiet", "main")
        spaced = self.tip("spaced")
        suggested = self.cli("rewrite", "suggest", *self.here(), "--original", old,
                             "--candidate", spaced)["result"]
        self.assertEqual([(s["original"], s["candidate"]) for s in suggested["suggestions"]],
                         [(old, spaced)])  # Patch-ids ignore whitespace: they collide.
        self.assertIn("correspondence hint only", suggested["decision"])
        target = self.branch_case("spaced", "spaced")
        refused = self.reuse(target, source, "reuse-unrelated", expect=2)["error"]
        self.assertIn("no recorded rewrite relates", refused["message"])
        self.assertEqual(self.stored(target).links, ())
        # Even with an explicit (claimed) mapping, exact inputs decide.
        self.mapping("unknown", [{"originals": [old], "replacements": [spaced]}])
        result = self.reuse(target, source, "reuse-claimed")["result"]
        self.assertEqual(self.outcome(result), {"test/unit": False, "test/integration": False,
                                                "review/diff": False, "review/message": False})


class SquashSplitAndResets(ReuseFixture):
    def two_commits(self):
        self.git(self.path, "checkout", "--quiet", "-b", "stack", "feature")
        (self.path / "test/unit/t.py").write_text("more unit tests\n")
        self.git(self.path, "commit", "--quiet", "-am", "unit work")
        self.git(self.path, "checkout", "--quiet", "main")
        return self.tip("feature"), self.tip("stack")

    def test_squash_reuses_only_where_one_original_saw_exactly_the_inputs(self):
        first, second = self.two_commits()
        on_first = self.branch_case("feature", "first")
        self.qualify(on_first, "first")
        on_second = self.branch_case("stack", "second")
        self.qualify(on_second, "second")
        squashed = self.commit_tree(self.tip("stack^{tree}")[5:], self.tip("feature~1")[5:],
                                    message="squashed work")
        self.git(self.path, "branch", "squashed", squashed)
        self.mapping("squash", [{"originals": [first, second], "replacements": [squashed]}])
        target = self.branch_case("squashed", "squashed")
        from_first = self.reuse(target, on_first, "from-first")["result"]
        # The first original never saw the unit change or the final tree, but its
        # integration inputs (source, integration tests, base parent) are exact.
        self.assertEqual(self.outcome(from_first), {
            "test/unit": False, "test/integration": True, "review/diff": False,
            "review/message": False})
        from_second = self.reuse(target, on_second, "from-second")["result"]
        # The second saw the final tree, but on another parent and with another
        # message: base- and message-sensitive passes do not apply.
        self.assertEqual(self.outcome(from_second), {
            "test/unit": True, "test/integration": False, "review/diff": True,
            "review/message": False})
        self.assertEqual(from_second["shapes"], ["many_to_one"])
        self.assertIn("explicit_coverage", from_second["requires"])

    def test_split_parts_each_compare_their_own_inputs(self):
        whole = self.tip("feature")
        on_whole = self.branch_case("feature", "whole")
        self.qualify(on_whole, "whole")
        base = self.tip("feature~1")[5:]
        self.git(self.path, "checkout", "--quiet", "-b", "part-one", base)
        (self.path / "doc/readme.md").write_text("split docs\n")
        self.git(self.path, "commit", "--quiet", "-am", "part one")
        self.git(self.path, "checkout", "--quiet", "-b", "part-two")
        self.git(self.path, "checkout", "--quiet", whole[5:], "--", "src/app.py")
        self.git(self.path, "commit", "--quiet", "-m", "feature work")
        self.git(self.path, "checkout", "--quiet", "main")
        one, two = self.tip("part-one"), self.tip("part-two")
        self.mapping("split", [{"originals": [whole], "replacements": [one, two]}])
        first = self.reuse(self.branch_case("part-one", "one"), on_whole, "into-one")["result"]
        second = self.reuse(self.branch_case("part-two", "two"), on_whole, "into-two")["result"]
        # Part one lacks the source change; part two has it but not the same tree or base.
        self.assertEqual(self.outcome(first)["test/unit"], False)
        self.assertEqual(self.outcome(second), {"test/unit": True, "test/integration": False,
                                                "review/diff": False, "review/message": True})

    def test_reset_epochs_survive_every_mapping(self):
        source = self.branch_case("feature", "original")
        self.qualify(source, "original")
        old = self.tip("feature")
        self.git(self.path, "checkout", "--quiet", "feature")
        self.git(self.path, "commit", "--quiet", "--amend", "-m", "feature work, again")
        self.git(self.path, "checkout", "--quiet", "main")
        new = self.tip("feature")
        self.mapping("amend", [{"originals": [old], "replacements": [new]}])
        # A reset in the source after the rewrite leaves nothing to reuse there.
        self.cli("reset", "--qualification", source, "--gate", "test/unit", "--reason",
                 "runner was wrong", "--request-id", "source-reset")
        target = self.branch_case("feature", "amended")
        # A reset in the target before reuse: old evidence cannot clear that epoch.
        self.cli("reset", "--qualification", target, "--gate", "review/diff", "--reason",
                 "doubt", "--request-id", "target-reset")
        result = self.reuse(target, source, "reuse-after-resets")["result"]
        decisions = {r["gate"]: r for r in result["decisions"]}
        self.assertFalse(decisions["test/unit"]["reused"])
        self.assertIn("no current passing result", decisions["test/unit"]["reason"])
        self.assertFalse(decisions["review/diff"]["reused"])
        self.assertIn("was reset", decisions["review/diff"]["reason"])
        self.assertTrue(decisions["test/integration"]["reused"])
        target_gates = {g.id: g for g in self.stored(target).qualification.gates}
        self.assertEqual((target_gates["review/diff"].epoch, target_gates["review/diff"].selected),
                         (1, None))


if __name__ == "__main__":
    unittest.main()
