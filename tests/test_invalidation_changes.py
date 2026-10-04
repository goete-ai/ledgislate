"""Typed inventory changes, including real Git inventories with missing objects."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.git.integration import capture_branch
from ledgislate.adapters.git.staged import capture_staged
from ledgislate.domain.candidates import Inventory, InventoryEntry
from ledgislate.domain.changes import diff
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.selectors import InputSet, parse_selector, select
from test_candidate_discovery import GitFixture, ident


def entry(path, identity="a", mode="100644", kind="file"):
    return InventoryEntry(path, kind, mode, "sha1:" + identity * 40)


def rows(result):
    return [(c.path, c.kind, c.rename_of) for c in result.changes]


UNIT = InputSet("unit", (parse_selector("test/unit/**"),))
INTEGRATION = InputSet("integration", (parse_selector("test/integration/**"),))


class Changes(unittest.TestCase):
    def test_every_change_kind_is_reported(self):
        before = Inventory((entry(b"same"), entry(b"edit"), entry(b"gone"), entry(b"tool"),
                            entry(b"link"), InventoryEntry(b"opt.cfg", "absent", "000000")), True)
        after = Inventory((entry(b"same"), entry(b"edit", "b"), entry(b"new", "c"),
                           entry(b"tool", mode="100755"),
                           entry(b"link", mode="120000", kind="symlink"),
                           entry(b"opt.cfg", "d")), True)
        self.assertEqual(rows(diff(before, after)), [
            (b"edit", "modified", None), (b"gone", "deleted", None),
            (b"link", "type_changed", None), (b"new", "added", None),
            (b"opt.cfg", "added", None), (b"tool", "mode_changed", None)])

    def test_byte_equal_rename_is_deletion_plus_addition_with_an_explanation(self):
        before = Inventory((entry(b"test/unit/t.py", "e"),), True)
        after = Inventory((entry(b"test/integration/t.py", "e"),), True)
        result = diff(before, after)
        self.assertEqual(rows(result), [(b"test/integration/t.py", "added", b"test/unit/t.py"),
                                        (b"test/unit/t.py", "deleted", None)])
        # The rename crosses the unit/integration boundary: both gates see it.
        self.assertEqual(select(result.paths, (UNIT,)), {b"test/unit/t.py"})
        self.assertEqual(select(result.paths, (INTEGRATION,)), {b"test/integration/t.py"})

    def test_copies_and_files_matching_a_formerly_empty_glob_are_additions(self):
        before = Inventory((entry(b"src/a.py", "f"),), True)
        after = Inventory((entry(b"src/a.py", "f"), entry(b"src/copy.py", "f"),
                           entry(b"test/unit/new.py", "9")), True)
        result = diff(before, after)
        self.assertEqual([c.kind for c in result.changes], ["added", "added"])
        self.assertEqual(select(result.paths, (UNIT,)), {b"test/unit/new.py"})

    def test_incomplete_inventories_are_unknown_never_an_empty_diff(self):
        complete = Inventory((entry(b"a"),), True)
        partial = Inventory((entry(b"a"),), False, ("object sha1:x is not local",))
        result = diff(complete, partial)
        self.assertEqual((result.changes, result.complete, result.unknown),
                         ((), False, ("after: object sha1:x is not local",)))
        self.assertFalse(diff(partial, complete).complete)
        with self.assertRaises(InvalidRequest):
            diff(complete, (entry(b"a"),))


class GitInventories(GitFixture):
    def test_binary_files_and_shallow_or_missing_objects(self):
        path = self.repo()
        (path / "blob.bin").write_bytes(bytes(range(256)))
        self.git(path, "add", ".")
        first = capture_staged(ident("candidate", 1), path)
        (path / "blob.bin").write_bytes(bytes(range(255, -1, -1)))
        self.git(path, "add", ".")
        second = capture_staged(ident("candidate", 2), path)
        self.assertEqual(rows(diff(first.inventory, second.inventory)),
                         [(b"blob.bin", "modified", None)])
        (path / "lost.txt").write_text("x\n")
        self.git(path, "add", "lost.txt")
        blob = self.git(path, "rev-parse", ":lost.txt")
        (path / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
        third = capture_staged(ident("candidate", 3), path)
        result = diff(second.inventory, third.inventory)
        self.assertFalse(result.complete)
        self.assertIn(blob, result.unknown[0])

    def test_shallow_clone_branch_inventory_compares_by_tree_identity(self):
        origin = self.repo("origin")
        for number in range(3):
            (origin / f"f{number}.txt").write_text(f"{number}\n")
            self.git(origin, "add", ".")
            self.git(origin, "commit", "--quiet", "-m", f"c{number}")
        shallow = self.base / "shallow"
        self.git(self.base, "clone", "--quiet", "--depth", "1", f"file://{origin}", str(shallow))
        head = capture_branch(ident("candidate", 4), shallow, "HEAD")
        full = capture_branch(ident("candidate", 5), origin, "main")
        self.assertEqual(diff(head.inventory, full.inventory).changes, ())


if __name__ == "__main__":
    unittest.main()
