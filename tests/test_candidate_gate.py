"""G03.1 integration: every candidate kind captured, kept distinct and materialized."""

import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.files.materialize import materialize
from ledgislate.adapters.files.workspace import capture_fileset, capture_workspace
from ledgislate.adapters.git.discovery import discover
from ledgislate.adapters.git.integration import (capture_artifact, capture_branch,
                                                 capture_integration)
from ledgislate.adapters.git.staged import StagedCommitAdapter, capture_staged
from ledgislate.domain.errors import UnsupportedCapability
from ledgislate.domain.repositories import Registrations, register
from ledgislate.services.adapters import AdapterRegistry, capture_candidate
from ledgislate.storage.files import create_root
from test_candidate_discovery import GitFixture, ident
from test_storage_files import listing as full_listing


def listing(path):
    """Refs, index, configuration and files; the object store is excluded because
    integration capture writes merge trees there (and refreshes existing ones)."""
    return [row for row in full_listing(path) if not row[0].startswith(".git/objects")]


class CandidateSequence(GitFixture):
    def test_capture_and_materialization_across_kinds(self):
        path = self.repo()
        (path / "src").mkdir()
        (path / "src" / "app.py").write_text("staged\n")
        self.git(path, "add", ".")
        self.git(path, "commit", "--quiet", "-m", "app")
        self.git(path, "checkout", "--quiet", "-b", "feature")
        (path / "src" / "feature.py").write_text("feature\n")
        self.git(path, "add", ".")
        self.git(path, "commit", "--quiet", "-m", "feature")
        self.git(path, "checkout", "--quiet", "main")
        (path / "src" / "app.py").write_text("staged v2\n")
        self.git(path, "add", ".")
        (path / "src" / "app.py").write_text("unstaged v3\n")
        (path / "notes.txt").write_text("untracked\n")
        linked = self.base / "linked"
        self.git(path, "worktree", "add", "--quiet", "-b", "other", str(linked))
        before = listing(path)
        store = create_root(self.base / "state")

        # Identities: one repository, two worktrees.
        registrations, repository, first = register(
            Registrations(), discover(path).observed, repository_id=ident("repository", 1),
            worktree_id=ident("worktree", 1))
        _, same, second = register(registrations, discover(linked).observed,
                                   repository_id=ident("repository", 2),
                                   worktree_id=ident("worktree", 2))
        self.assertEqual(same.id, repository.id)
        self.assertNotEqual(first.id, second.id)

        # Every kind captures a distinct identity from the same repository state.
        registry = AdapterRegistry((StagedCommitAdapter(),))
        staged = capture_candidate(registry, ident("candidate", 1), "git.commit",
                                   (("path", str(path)),))
        workspace = capture_workspace(ident("candidate", 2), path, untracked=True, store=store)
        branch = capture_branch(ident("candidate", 3), path, "feature")
        integration = capture_integration(ident("candidate", 4), path, "feature", "main", "merge")
        fileset = capture_fileset(ident("candidate", 5), path, ("src",), store=store)
        wheel = self.base / "dist.whl"
        wheel.write_bytes(b"wheel")
        artifact = capture_artifact(ident("candidate", 6), store, (("dist.whl", str(wheel)),),
                                    receipt=(("built_from", str(staged.id)),))
        kinds = [c.kind for c in (staged, workspace, branch, integration, fileset, artifact)]
        self.assertEqual(kinds, ["git.commit", "git.workspace", "git.branch", "git.integration",
                                 "fileset", "artifact"])
        everything = (staged, workspace, branch, integration, fileset, artifact)
        # The merge here equals the feature tree, so those two inventories match;
        # the candidates still differ by kind and integration context.
        self.assertEqual(branch.content_id, integration.content_id)
        self.assertNotEqual(branch.context, integration.context)
        self.assertEqual(len({(c.kind, c.content_id, c.context) for c in everything}), 6)
        self.assertEqual(len({c.content_id for c in everything}), 5)
        app = lambda c: next(e.identity for e in c.inventory.entries if e.path == b"src/app.py")
        self.assertNotEqual(app(staged), app(workspace))  # Staged versus on-disk bytes.
        self.assertIn(b"notes.txt", [e.path for e in workspace.inventory.entries])
        self.assertEqual(listing(path), before)

        # Materialization reproduces exactly the captured bytes, privately.
        out = materialize(staged, self.base / "exec-staged", repository=path)
        self.assertEqual((self.base / "exec-staged" / "src" / "app.py").read_text(), "staged v2\n")
        materialize(workspace, self.base / "exec-workspace", store=store)
        self.assertEqual((self.base / "exec-workspace" / "src" / "app.py").read_text(),
                         "unstaged v3\n")
        self.assertEqual(out.profile, "raw")
        self.assertEqual(listing(path), before)

        # Unsupported cases are visible, not approximated.
        with self.assertRaises(UnsupportedCapability):
            materialize(capture_fileset(ident("candidate", 7), path, ("src",)),
                        self.base / "exec-observed")
        with self.assertRaises(UnsupportedCapability):
            capture_candidate(registry, ident("candidate", 8), "git.branch",
                              (("path", str(path)),))
        self.assertFalse((self.base / "exec-observed").exists())
        self.assertEqual(dict(workspace.provenance.facts)["untracked"], "true")
        self.assertEqual(staged.provenance.consistency, "immutable")
        self.assertEqual(capture_fileset(ident("candidate", 9), path, ("src",))
                         .provenance.consistency, "observation")
        self.assertTrue(os.path.isdir(self.base / "exec-staged"))


if __name__ == "__main__":
    unittest.main()
