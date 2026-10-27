"""Materialization of captured candidates into private directories.

Every row compares the receipt and the written tree with the captured
inventory, and checks that the source checkout is unchanged.
"""

import hashlib
import os
from pathlib import Path
import stat
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.files import materialize as module
from ledgislate.adapters.files.materialize import materialize
from ledgislate.adapters.files.workspace import capture_fileset
from ledgislate.adapters.git.staged import capture_staged
from ledgislate.domain.errors import InvalidRequest, UnsupportedCapability
from ledgislate.storage.files import create_root
from test_candidate_discovery import GitFixture, ident
from test_storage_files import listing

CID = ident("candidate", 1)


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


class Materialize(GitFixture):
    def staged_repo(self):
        path = self.repo()
        (path / "pkg").mkdir()
        (path / "pkg" / "mod.py").write_bytes(b"print('staged')\n")
        (path / "run.sh").write_bytes(b"#!/bin/sh\n")
        os.chmod(path / "run.sh", 0o755)
        os.symlink("pkg/mod.py", path / "alias")
        self.git(path, "add", ".")
        (path / "pkg" / "mod.py").write_bytes(b"print('unstaged edit')\n")
        return path

    def test_staged_candidate_materializes_exact_bytes_modes_and_links(self):
        path = self.staged_repo()
        candidate = capture_staged(CID, path)
        before = listing(path)
        out = self.base / "exec"
        receipt = materialize(candidate, out, repository=path)
        self.assertEqual(listing(path), before)
        self.assertEqual((out / "pkg" / "mod.py").read_bytes(), b"print('staged')\n")
        self.assertEqual(os.readlink(out / "alias"), "pkg/mod.py")
        self.assertTrue(os.stat(out / "run.sh").st_mode & stat.S_IXUSR)
        self.assertFalse(os.stat(out / "pkg" / "mod.py").st_mode & stat.S_IXUSR)
        self.assertEqual(stat.S_IMODE(os.stat(out).st_mode), 0o700)
        self.assertEqual([(p, t, m) for p, t, m, _ in receipt.entries],
                         [(e.path, e.type, e.mode) for e in candidate.inventory.entries])
        self.assertEqual(dict((p, d) for p, _, _, d in receipt.entries)[b"pkg/mod.py"],
                         sha(b"print('staged')\n"))
        self.assertEqual(sorted(os.path.relpath(os.path.join(f, n), out)
                                for f, _, files in os.walk(out) for n in files),
                         ["alias", "file.txt", "pkg/mod.py", "run.sh"])
        self.assertEqual((receipt.profile, receipt.candidate), ("raw", str(CID)))

    def test_snapshot_fileset_materializes_from_the_store(self):
        work = self.base / "work"
        (work / "src").mkdir(parents=True)
        (work / "src" / "a.py").write_bytes(b"a\n")
        os.symlink("a.py", work / "src" / "link")
        store = create_root(self.base / "state")
        candidate = capture_fileset(CID, work, ("src",), store=store)
        (work / "src" / "a.py").write_bytes(b"changed after capture\n")
        out = self.base / "exec"
        receipt = materialize(candidate, out, store=store)
        self.assertEqual((out / "src" / "a.py").read_bytes(), b"a\n")
        self.assertEqual(os.readlink(out / "src" / "link"), "a.py")
        self.assertEqual(len(receipt.entries), 2)

    def test_path_lookups_do_not_grow_with_the_candidate(self):
        """Each path's entry is found by an index, not a scan of the inventory (30.03)."""

        class Counted(tuple):
            walks = 0

            def __iter__(self):
                type(self).walks += 1
                return super().__iter__()

        store = create_root(self.base / "state")
        walks = []
        for count in (1000, 4000, 12000):
            work = self.base / f"work-{count}"
            (work / "src").mkdir(parents=True)
            for index in range(count):
                (work / "src" / f"f{index:05d}").write_bytes(b"%d" % (index % 7))
            candidate = capture_fileset(CID, work, ("src",), store=store)
            object.__setattr__(candidate.inventory, "entries",
                               Counted(candidate.inventory.entries))
            Counted.walks = 0
            receipt = materialize(candidate, self.base / f"exec-{count}", store=store)
            self.assertEqual(len(receipt.entries), count)
            self.assertEqual((self.base / f"exec-{count}" / "src" / "f00008").read_bytes(), b"1")
            walks.append(Counted.walks)
        # A fixed number of passes over the inventory; before 30.03, one per path.
        self.assertEqual(walks, [walks[0]] * 3)
        self.assertLess(walks[0], 10)

    def test_observed_or_incomplete_candidates_cannot_be_materialized(self):
        work = self.base / "work"
        work.mkdir()
        (work / "a").write_bytes(b"a")
        with self.assertRaisesRegex(UnsupportedCapability, "observed, not retained"):
            materialize(capture_fileset(CID, work, ("a",)), self.base / "out")
        path = self.repo("lost")
        (path / "lost.txt").write_text("x\n")
        self.git(path, "add", "lost.txt")
        blob = self.git(path, "rev-parse", ":lost.txt")
        os.unlink(path / ".git" / "objects" / blob[:2] / blob[2:])
        with self.assertRaisesRegex(UnsupportedCapability, "incomplete candidate"):
            materialize(capture_staged(CID, path), self.base / "out", repository=path)
        self.assertFalse((self.base / "out").exists())

    def test_filters_text_conversion_lfs_and_submodules_refuse(self):
        cases = {
            "filter": (b"*.bin filter=lfs diff=lfs merge=lfs -text\n", "filter=lfs"),
            "eol": (b"*.txt eol=crlf\n", "eol=crlf"),
            "text": (b"*.txt text\n", "text=set"),
        }
        for name, (attributes, message) in cases.items():
            path = self.repo(f"attr-{name}")
            (path / ".gitattributes").write_bytes(attributes)
            (path / "data.bin").write_bytes(b"\x00\x01")
            self.git(path, "add", ".")
            with self.subTest(name=name):
                with self.assertRaisesRegex(UnsupportedCapability, message):
                    materialize(capture_staged(CID, path), self.base / f"out-{name}",
                                repository=path)
                self.assertFalse((self.base / f"out-{name}").exists())
        path = self.repo("pointer")
        (path / "big.bin").write_bytes(
            b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"0" * 64 + b"\nsize 9\n")
        self.git(path, "add", ".")
        with self.assertRaisesRegex(UnsupportedCapability, "Git LFS pointer"):
            materialize(capture_staged(CID, path), self.base / "out-lfs", repository=path)
        path = self.repo("super")
        inner = self.repo("inner")
        self.git(path, "update-index", "--add", "--cacheinfo",
                 "160000," + self.git(inner, "rev-parse", "HEAD") + ",vendor")
        with self.assertRaisesRegex(UnsupportedCapability, "submodule content"):
            materialize(capture_staged(CID, path), self.base / "out-sub", repository=path)

    def test_captured_attributes_cannot_be_hidden_by_later_worktree_or_index_edits(self):
        for restage in (False, True):
            with self.subTest(restage=restage):
                path = self.repo(f"captured-attributes-{restage}")
                attributes = path / ".gitattributes"
                attributes.write_bytes(b"payload.bin filter=captured\n")
                (path / "payload.bin").write_bytes(b"\x00captured payload\n")
                self.git(path, "add", ".")
                candidate = capture_staged(CID, path)
                attributes.write_bytes(b"payload.bin -filter -text\n")
                if restage:
                    self.git(path, "add", ".gitattributes")
                index = path / ".git" / "index"
                before = (listing(path), index.read_bytes(), attributes.read_bytes())
                out = self.base / f"captured-out-{restage}"
                with self.assertRaisesRegex(UnsupportedCapability, "filter=captured"):
                    materialize(candidate, out, repository=path)
                self.assertFalse(out.exists())
                self.assertEqual((listing(path), index.read_bytes(), attributes.read_bytes()), before)

    def test_later_attributes_do_not_replace_the_captured_raw_contract(self):
        path = self.repo("later-attributes")
        attributes = path / ".gitattributes"
        captured_attributes = b"payload.bin -filter -text\n"
        attributes.write_bytes(captured_attributes)
        (path / "payload.bin").write_bytes(b"\x00captured payload\n")
        self.git(path, "add", ".")
        candidate = capture_staged(CID, path)
        attributes.write_bytes(b"payload.bin filter=later text eol=crlf\n")
        self.git(path, "add", ".gitattributes")
        index = path / ".git" / "index"
        before = (listing(path), index.read_bytes(), attributes.read_bytes())
        out = self.base / "earlier-raw"
        receipt = materialize(candidate, out, repository=path)
        self.assertEqual((out / ".gitattributes").read_bytes(), captured_attributes)
        self.assertEqual((out / "payload.bin").read_bytes(), b"\x00captured payload\n")
        self.assertEqual(receipt.candidate, str(candidate.id))
        self.assertEqual((listing(path), index.read_bytes(), attributes.read_bytes()), before)

    def test_captured_attribute_macros_and_nested_overrides_use_git_semantics(self):
        cases = (
            ("macro", b"[attr]converted filter=macro\n*.bin converted\n", b"",
             "payload.bin", "filter=macro"),
            ("nested", b"*.bin -text\n", b"*.bin text eol=crlf\n",
             "nested/payload.bin", "text=set"),
            ("override", b"[attr]converted filter=macro\n*.bin converted\n",
             b"*.bin -filter\n", "nested/payload.bin", None),
        )
        for name, root_attributes, nested_attributes, payload, refused in cases:
            with self.subTest(name=name):
                path = self.repo(f"attribute-{name}")
                attributes = path / ".gitattributes"
                attributes.write_bytes(root_attributes)
                target = path / payload
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"payload\n")
                declared = [attributes]
                if nested_attributes:
                    nested = path / "nested" / ".gitattributes"
                    nested.write_bytes(nested_attributes)
                    declared.append(nested)
                self.git(path, "add", ".")
                candidate = capture_staged(CID, path)
                for declaration in declared:
                    declaration.write_bytes(b"* -filter -text -eol -ident -working-tree-encoding\n")
                self.git(path, "add", *[str(p.relative_to(path)) for p in declared])
                index = path / ".git" / "index"
                before = (listing(path), index.read_bytes(), tuple(p.read_bytes() for p in declared))
                out = self.base / f"attribute-out-{name}"
                if refused is not None:
                    with self.assertRaisesRegex(UnsupportedCapability, refused):
                        materialize(candidate, out, repository=path)
                    self.assertFalse(out.exists())
                else:
                    materialize(candidate, out, repository=path)
                    self.assertEqual((out / payload).read_bytes(), b"payload\n")
                    self.assertEqual((out / ".gitattributes").read_bytes(), root_attributes)
                    self.assertEqual((out / "nested" / ".gitattributes").read_bytes(), nested_attributes)
                self.assertEqual((listing(path), index.read_bytes(),
                                  tuple(p.read_bytes() for p in declared)), before)

    def test_path_collisions_and_destinations_refuse(self):
        path = self.staged_repo()
        candidate = capture_staged(CID, path)
        original = module.colliding
        module.colliding = lambda paths: ((b"run.sh", b"RUN.sh"),)
        try:
            with self.assertRaisesRegex(UnsupportedCapability, "collide"):
                materialize(candidate, self.base / "out", repository=path)
        finally:
            module.colliding = original
        with self.assertRaisesRegex(InvalidRequest, "never writes into the source checkout"):
            materialize(candidate, path / "build", repository=path)
        (self.base / "exists").mkdir()
        with self.assertRaises(FileExistsError):
            materialize(candidate, self.base / "exists", repository=path)
        for arguments in (("relative",), (self.base / "o",)):
            with self.assertRaises(InvalidRequest):
                materialize(candidate, *arguments)
        with self.assertRaises(UnsupportedCapability):
            materialize(candidate, self.base / "o2", repository=path, profile="checkout")

    def test_content_not_matching_its_identity_is_refused(self):
        path = self.staged_repo()
        candidate = capture_staged(CID, path)
        original = module._GitBlobs.chunks
        # Since 30.10 blobs stream from one Git session: forge what it yields.
        module._GitBlobs.chunks = lambda session, oid: iter((b"forged",))
        try:
            with self.assertRaisesRegex(UnsupportedCapability, "does not match its identity"):
                materialize(candidate, self.base / "out", repository=path)
        finally:
            module._GitBlobs.chunks = original
        self.assertFalse((self.base / "out").exists())


if __name__ == "__main__":
    unittest.main()
