"""Branch, integration and artifact candidates against real repositories."""

import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.git.integration import (capture_artifact, capture_branch,
                                                 capture_integration, integration_projection)
from ledgislate.domain.contracts import Candidate, Gate, Projection, Qualification, Result, evaluate
from ledgislate.domain.errors import Conflict, InvalidRequest, UnsupportedCapability
from ledgislate.storage.files import create_root
from test_candidate_discovery import GitFixture, ident
from test_storage_files import listing


def cand(number):
    return ident("candidate", number)


class Integrations(GitFixture):
    def setUp(self):
        super().setUp()
        self.path = self.repo()
        self.git(self.path, "checkout", "--quiet", "-b", "feature")
        (self.path / "feature.py").write_text("feature\n")
        self.git(self.path, "add", ".")
        self.git(self.path, "commit", "--quiet", "-m", "feature")
        self.git(self.path, "checkout", "--quiet", "main")

    def advance_main(self, name="main.py", text="main\n"):
        (self.path / name).write_text(text)
        self.git(self.path, "add", ".")
        self.git(self.path, "commit", "--quiet", "-m", f"main {name}")

    def test_branch_candidate_is_the_source_tip_tree(self):
        branch = capture_branch(cand(1), self.path, "feature")
        context = dict(branch.context)
        self.assertEqual(context["source_tip"],
                         "sha1:" + self.git(self.path, "rev-parse", "feature"))
        self.assertEqual(context["tree"], "sha1:" + self.git(self.path, "rev-parse", "feature^{tree}"))
        self.assertEqual([e.path for e in branch.inventory.entries], [b"feature.py", b"file.txt"])
        self.assertEqual(branch.kind, "git.branch")

    def test_merge_integration_records_tips_bases_mode_and_result_without_touching_refs(self):
        self.advance_main()
        before = (listing(self.path / ".git" / "refs"), (self.path / ".git" / "index").read_bytes(),
                  sorted(os.listdir(self.path)))
        merged = capture_integration(cand(1), self.path, "feature", "main", "merge")
        self.assertEqual((listing(self.path / ".git" / "refs"),
                          (self.path / ".git" / "index").read_bytes(),
                          sorted(os.listdir(self.path))), before)
        context = dict(merged.context)
        self.assertEqual(context["merge_bases"],
                         "sha1:" + self.git(self.path, "merge-base", "feature", "main"))
        self.assertEqual([e.path for e in merged.inventory.entries],
                         [b"feature.py", b"file.txt", b"main.py"])
        self.assertEqual(len(context["result_parents"].split()), 2)
        squash = capture_integration(cand(2), self.path, "feature", "main", "squash")
        self.assertEqual(dict(squash.context)["result_tree"], context["result_tree"])
        self.assertEqual(len(dict(squash.context)["result_parents"].split()), 1)
        self.assertNotEqual(squash.context, merged.context)

    def test_fast_forward_requires_an_ancestor_destination(self):
        forward = capture_integration(cand(1), self.path, "feature", "main", "fast-forward")
        self.assertEqual(dict(forward.context)["result_tree"],
                         "sha1:" + self.git(self.path, "rev-parse", "feature^{tree}"))
        self.advance_main()
        with self.assertRaisesRegex(Conflict, "fast-forward is impossible"):
            capture_integration(cand(2), self.path, "feature", "main", "fast-forward")

    def test_conflicts_leave_the_result_unknown(self):
        (self.path / "file.txt").write_text("main side\n")
        self.git(self.path, "commit", "--quiet", "-am", "main edit")
        self.git(self.path, "checkout", "--quiet", "feature")
        (self.path / "file.txt").write_text("feature side\n")
        self.git(self.path, "commit", "--quiet", "-am", "feature edit")
        self.git(self.path, "checkout", "--quiet", "main")
        conflicted = capture_integration(cand(1), self.path, "feature", "main", "merge")
        self.assertFalse(conflicted.inventory.complete)
        self.assertIn("file.txt", conflicted.inventory.unknown[0])
        self.assertFalse(integration_projection(conflicted).complete)

    def test_multiple_merge_bases_are_all_recorded(self):
        # Criss-cross history: two branches each merge the other's tip.
        self.git(self.path, "checkout", "--quiet", "-b", "a", "main")
        self.advance_main("a.py", "a\n")
        self.git(self.path, "checkout", "--quiet", "-b", "b", "main")
        self.advance_main("b.py", "b\n")
        a, b = self.git(self.path, "rev-parse", "a"), self.git(self.path, "rev-parse", "b")
        self.git(self.path, "checkout", "--quiet", "a")
        self.git(self.path, "merge", "--quiet", "--no-edit", b)
        self.git(self.path, "checkout", "--quiet", "b")
        self.git(self.path, "merge", "--quiet", "--no-edit", a)
        # 13.02: an implicit virtual base is never qualified; choose one explicitly.
        with self.assertRaisesRegex(UnsupportedCapability, "2 merge bases"):
            capture_integration(cand(1), self.path, "a", "b", "merge")
        criss = capture_integration(cand(1), self.path, "a", "b", "merge", merge_base=a)
        self.assertEqual(len(dict(criss.context)["merge_bases"].split()), 2)
        self.assertEqual(dict(criss.context)["merge_base"], "sha1:" + a)
        with self.assertRaisesRegex(InvalidRequest, "not a merge base"):
            capture_integration(cand(1), self.path, "a", "b", "merge", merge_base="main")

    def test_source_only_evidence_cannot_qualify_a_changed_target_integration(self):
        first = capture_integration(cand(1), self.path, "feature", "main", "merge")
        projection = integration_projection(first)
        branch = capture_branch(cand(2), self.path, "feature")
        source_only = Projection(tuple((e.path.decode(), e.identity)
                                       for e in branch.inventory.entries))
        result = Result("r", "integration-test", str(cand(1)), 0, "passed", projection)
        branch_result = Result("b", "integration-test", str(cand(2)), 0, "passed", source_only)
        self.advance_main()
        moved = capture_integration(cand(3), self.path, "feature", "main", "merge")
        for evidence, expected in ((result, "stale"), (branch_result, "stale")):
            value = Qualification("q", moved.admitted(), "p", (Gate(
                "integration-test", 0, integration_projection(moved), selected=evidence.id),),
                (evidence,))
            self.assertEqual(evaluate(value).gates[0].applicability, expected)
        unchanged = capture_integration(cand(4), self.path, "feature", "main", "merge")
        self.assertEqual(integration_projection(unchanged), integration_projection(moved))

    def test_source_movement_changes_the_integration(self):
        before = capture_integration(cand(1), self.path, "feature", "main", "merge")
        self.git(self.path, "checkout", "--quiet", "feature")
        self.advance_main("more.py", "more\n")
        self.git(self.path, "checkout", "--quiet", "main")
        after = capture_integration(cand(2), self.path, "feature", "main", "merge")
        self.assertNotEqual(integration_projection(before), integration_projection(after))

    def test_invalid_integrations(self):
        for arguments in (("feature", "main", "rebase"), ("missing", "main", "merge"),
                          ("feature", "missing", "merge")):
            with self.assertRaises(InvalidRequest):
                capture_integration(cand(1), self.path, *arguments)
        orphan = self.repo("orphan", commit=False)
        (orphan / "other.txt").write_text("unrelated\n")
        self.git(orphan, "add", ".")
        self.git(orphan, "commit", "--quiet", "-m", "unrelated root")
        self.git(self.path, "fetch", "--quiet", str(orphan), "main:orphan")
        with self.assertRaisesRegex(UnsupportedCapability, "share no history"):
            capture_integration(cand(1), self.path, "orphan", "main", "merge")
        with self.assertRaises(InvalidRequest):
            integration_projection(capture_branch(cand(2), self.path, "feature"))


class Artifacts(GitFixture):
    def test_artifact_manifest_owns_its_files_and_relations_need_a_receipt(self):
        root = create_root(self.base / "state")
        wheel = self.base / "pkg-1.0.whl"
        wheel.write_bytes(b"PK\x03\x04 wheel bytes")
        notes = self.base / "NOTES.txt"
        notes.write_bytes(b"release notes")
        artifact = capture_artifact(cand(10), root, (("pkg.whl", str(wheel)),
                                                     ("NOTES.txt", str(notes))))
        self.assertEqual([e.path for e in artifact.inventory.entries], [b"NOTES.txt", b"pkg.whl"])
        self.assertEqual((artifact.kind, artifact.provenance.facts), ("artifact", ()))
        wheel.write_bytes(b"rebuilt")
        stored = {e.identity[7:] for e in artifact.inventory.entries}
        self.assertTrue(stored <= set(os.listdir(root.path / "objects" / "sha256")))
        related = capture_artifact(cand(11), root, (("pkg.whl", str(wheel)),),
                                   receipt=(("built_from", str(cand(1))),))
        self.assertEqual(dict(related.provenance.facts), {"built_from": str(cand(1))})
        with self.assertRaises(InvalidRequest):
            capture_artifact(cand(12), root, (("x", str(wheel)),), receipt=(("source", "x"),))
        with self.assertRaises(Exception):
            capture_artifact(cand(13), root, (("missing", str(self.base / "absent")),))
        with self.assertRaises(InvalidRequest):
            capture_artifact(cand(14), root, ())


if __name__ == "__main__":
    unittest.main()
