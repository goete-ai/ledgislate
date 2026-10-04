"""Staged commit capture against real repositories.

The expected tree identity is what real `git write-tree` produces, run on a
copy of the index so the real index is never touched. Every capture compares
the real index bytes, its timestamps and the working tree before and after.
"""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.git.staged import StagedCommitAdapter, capture_staged
from ledgislate.domain.errors import Conflict, UnsupportedCapability
from ledgislate.services.adapters import AdapterRegistry, capture_candidate
from test_candidate_discovery import GitFixture, ident
from test_storage_files import listing

CID = ident("candidate", 1)


class Staged(GitFixture):
    def capture(self, path, **options):
        index = Path(options.get("index_file") or path / ".git" / "index")
        before = (listing(path), index.read_bytes(), os.stat(index).st_mtime_ns)
        captured = capture_staged(CID, path, **options)
        after = (listing(path), index.read_bytes(), os.stat(index).st_mtime_ns)
        changed = [("removed", row) for row in sorted(set(before[0]) - set(after[0]))] + [
            ("added", row) for row in sorted(set(after[0]) - set(before[0]))]
        self.assertEqual(changed, [])
        self.assertEqual(after, before)
        return captured

    def write_tree(self, path, index=None):
        """Real Git's tree for this index, computed on a disposable copy."""
        copy = self.base / f"index-copy-{next(self.numbers)}"
        shutil.copyfile(index or path / ".git" / "index", copy)
        return self.git(path, "write-tree", env={"GIT_INDEX_FILE": str(copy)})

    def rows(self, captured):
        return [(e.path, e.type, e.mode) for e in captured.inventory.entries]

    def test_partial_staging_is_exact_and_matches_git_write_tree(self):
        path = self.repo()
        (path / "file.txt").write_text("staged\n")
        self.git(path, "add", "file.txt")
        (path / "file.txt").write_text("staged\nplus unstaged\n")
        (path / "untracked.txt").write_text("never staged\n")
        (path / "dir" / "deep").mkdir(parents=True)
        (path / "dir" / "deep" / "x.py").write_text("x\n")
        (path / "dir" / "y.py").write_text("y\n")
        self.git(path, "add", "dir")
        captured = self.capture(path)
        context = dict(captured.context)
        self.assertEqual(context["tree"], "sha1:" + self.write_tree(path))
        self.assertEqual(context["parents"], "sha1:" + self.git(path, "rev-parse", "HEAD"))
        staged_blob = self.git(path, "rev-parse", ":file.txt")
        self.assertEqual(dict((e.path, e.identity) for e in captured.inventory.entries)
                         [b"file.txt"], "sha1:" + staged_blob)
        self.assertEqual([e.path for e in captured.inventory.entries],
                         [b"dir/deep/x.py", b"dir/y.py", b"file.txt"])
        self.assertTrue(captured.inventory.complete)
        self.assertEqual((captured.kind, captured.provenance.adapter,
                          captured.provenance.consistency), ("git.commit", "git.staged",
                                                             "immutable"))

    def test_deletions_mode_and_type_changes(self):
        path = self.repo()
        (path / "gone.txt").write_text("x\n")
        (path / "tool").write_text("#!/bin/sh\n")
        (path / "kind").write_text("regular\n")
        self.git(path, "add", ".")
        self.git(path, "commit", "--quiet", "-m", "more")
        self.git(path, "rm", "--quiet", "gone.txt")
        os.chmod(path / "tool", 0o755)
        self.git(path, "add", "tool")
        os.unlink(path / "kind")
        os.symlink("file.txt", path / "kind")
        self.git(path, "add", "kind")
        captured = self.capture(path)
        self.assertEqual(self.rows(captured), [(b"file.txt", "file", "100644"),
                                               (b"kind", "symlink", "120000"),
                                               (b"tool", "file", "100755")])
        self.assertEqual(dict(captured.context)["tree"], "sha1:" + self.write_tree(path))

    def test_intent_to_add_is_excluded_like_git_and_reported(self):
        path = self.repo()
        (path / "later.txt").write_text("not yet\n")
        self.git(path, "add", "--intent-to-add", "later.txt")
        captured = self.capture(path)
        self.assertEqual([e.path for e in captured.inventory.entries], [b"file.txt"])
        self.assertEqual(dict(captured.context)["tree"], "sha1:" + self.write_tree(path))
        self.assertEqual(dict(captured.provenance.facts)["intent_to_add"], b"later.txt".hex())

    def test_skip_worktree_and_sparse_checkout_entries_stay_in_the_commit(self):
        path = self.repo()
        (path / "a").mkdir()
        (path / "b").mkdir()
        (path / "a" / "one").write_text("1\n")
        (path / "b" / "two").write_text("2\n")
        self.git(path, "add", ".")
        self.git(path, "commit", "--quiet", "-m", "dirs")
        self.git(path, "sparse-checkout", "set", "--cone", "a")
        self.assertFalse((path / "b" / "two").exists())
        captured = self.capture(path)
        self.assertIn(b"b/two", [e.path for e in captured.inventory.entries])
        self.assertEqual(dict(captured.context)["tree"], "sha1:" + self.write_tree(path))
        self.assertGreater(int(dict(captured.provenance.facts)["skip_worktree_entries"]), 0)
        self.git(path, "sparse-checkout", "set", "--sparse-index", "--cone", "a")
        self.assertIn("040000", self.git(path, "ls-files", "--sparse", "--stage"))
        sparse = self.capture(path)
        self.assertEqual(self.rows(sparse), self.rows(captured))
        self.assertEqual(sparse.inventory.entries, captured.inventory.entries)
        self.assertEqual(dict(sparse.context)["tree"], dict(captured.context)["tree"])

    def test_unmerged_entries_refuse_capture_and_change_nothing(self):
        path = self.repo()
        self.git(path, "checkout", "--quiet", "-b", "other")
        (path / "file.txt").write_text("other\n")
        self.git(path, "commit", "--quiet", "-am", "other")
        self.git(path, "checkout", "--quiet", "main")
        (path / "file.txt").write_text("main\n")
        self.git(path, "commit", "--quiet", "-am", "main")
        subprocess.run(["git", "merge", "other"], cwd=path, env=self.env, capture_output=True)
        index = (path / ".git" / "index").read_bytes()
        with self.assertRaisesRegex(Conflict, "unmerged entries.*file.txt"):
            capture_staged(CID, path)
        self.assertEqual((path / ".git" / "index").read_bytes(), index)
        self.assertIn("<<<<<<<", (path / "file.txt").read_text())

    def test_resolved_merge_records_both_parents(self):
        path = self.repo()
        self.git(path, "checkout", "--quiet", "-b", "other")
        (path / "other.txt").write_text("o\n")
        self.git(path, "add", "other.txt")
        self.git(path, "commit", "--quiet", "-m", "other")
        self.git(path, "checkout", "--quiet", "main")
        self.git(path, "merge", "--quiet", "--no-commit", "--no-ff", "other")
        parents = dict(self.capture(path).context)["parents"].split()
        self.assertEqual(parents, ["sha1:" + self.git(path, "rev-parse", "HEAD"),
                                   "sha1:" + self.git(path, "rev-parse", "MERGE_HEAD")])

    def test_unborn_repository_and_alternate_index(self):
        path = self.repo("fresh", commit=False)
        (path / "a.txt").write_text("a\n")
        self.git(path, "add", "a.txt")
        captured = self.capture(path)
        self.assertEqual(dict(captured.context)["parents"], "")
        self.assertEqual(dict(captured.context)["tree"], "sha1:" + self.write_tree(path))
        alternate = self.base / "alternate"
        self.git(path, "read-tree", "--empty", env={"GIT_INDEX_FILE": str(alternate)})
        (path / "b.txt").write_text("b\n")
        self.git(path, "add", "b.txt", env={"GIT_INDEX_FILE": str(alternate)})
        other = self.capture(path, index_file=alternate)
        self.assertEqual([e.path for e in other.inventory.entries], [b"b.txt"])
        self.assertEqual(dict(other.context)["tree"],
                         "sha1:" + self.write_tree(path, alternate))
        self.assertEqual(dict(other.provenance.facts)["index"], str(alternate))

    def test_unavailable_objects_make_the_inventory_incomplete_without_fetching(self):
        path = self.repo()
        (path / "lost.txt").write_text("will be lost\n")
        self.git(path, "add", "lost.txt")
        blob = self.git(path, "rev-parse", ":lost.txt")
        os.unlink(path / ".git" / "objects" / blob[:2] / blob[2:])
        captured = self.capture(path)
        self.assertFalse(captured.inventory.complete)
        self.assertEqual(captured.inventory.unknown,
                         (f"object sha1:{blob} is not in the local object store",))
        self.assertEqual(dict(captured.context)["tree"], "sha1:" + self.git(
            path, "write-tree", "--missing-ok",
            env={"GIT_INDEX_FILE": str(self.copy_index(path))}))
        self.assertFalse((path / ".git" / "objects" / blob[:2] / blob[2:]).exists())
        self.assertFalse(captured.admitted().complete)

    def copy_index(self, path):
        copy = self.base / f"index-copy-{next(self.numbers)}"
        shutil.copyfile(path / ".git" / "index", copy)
        return copy

    def test_paths_with_newlines_and_non_utf8_bytes(self):
        path = self.repo()
        (path / "odd\nname.txt").write_text("newline\n")
        self.git(path, "add", "--all")
        # This filesystem refuses non-UTF-8 names, so stage one directly by object.
        blob = self.git(path, "hash-object", "-w", "file.txt")
        subprocess.run(["git", "update-index", "-z", "--index-info"], cwd=path, env=self.env,
                       input=b"100644 " + blob.encode() + b"\todd\nname \xff.txt\0",
                       check=True)
        captured = self.capture(path)
        self.assertIn(b"odd\nname.txt", [e.path for e in captured.inventory.entries])
        self.assertIn(b"odd\nname \xff.txt", [e.path for e in captured.inventory.entries])
        self.assertEqual(dict(captured.context)["tree"], "sha1:" + self.write_tree(path))

    def test_submodule_gitlink_is_recorded_not_fetched(self):
        path = self.repo()
        inner = self.repo("inner")
        commit = self.git(inner, "rev-parse", "HEAD")
        self.git(path, "update-index", "--add", "--cacheinfo", f"160000,{commit},vendor")
        captured = self.capture(path)
        entry = next(e for e in captured.inventory.entries if e.path == b"vendor")
        self.assertEqual((entry.type, entry.mode, entry.identity),
                         ("gitlink", "160000", f"sha1:{commit}"))
        self.assertTrue(captured.inventory.complete)
        self.assertEqual(dict(captured.context)["tree"], "sha1:" + self.write_tree(path))

    def test_sha256_repository(self):
        path = self.repo("sha256", options=("--object-format=sha256",))
        (path / "x").write_text("x\n")
        self.git(path, "add", "x")
        captured = self.capture(path)
        self.assertEqual(dict(captured.context)["tree"], "sha256:" + self.write_tree(path))
        self.assertTrue(all(e.identity.startswith("sha256:") for e in captured.inventory.entries))

    def test_adapter_through_the_registry_and_its_refusals(self):
        path = self.repo()
        registry = AdapterRegistry((StagedCommitAdapter(),))
        captured = capture_candidate(registry, CID, "git.commit", (("path", str(path)),))
        self.assertEqual(captured.id, CID)
        with self.assertRaises(UnsupportedCapability):
            capture_candidate(registry, CID, "git.workspace", (("path", str(path)),))
        bare = self.base / "bare.git"
        self.git(self.base, "init", "--quiet", "--bare", str(bare))
        with self.assertRaisesRegex(UnsupportedCapability, "bare repository"):
            capture_staged(CID, bare)


if __name__ == "__main__":
    unittest.main()
