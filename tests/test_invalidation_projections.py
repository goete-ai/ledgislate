"""Gate input projections compared with an independent enumerating oracle."""

import random
import re
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.candidates import Inventory, InventoryEntry
from ledgislate.domain.catalogue import InputContract
from ledgislate.domain.contracts import Selection
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.fingerprints import ProjectionCache, project
from ledgislate.domain.selectors import InputSet, parse_selector

SETS = {
    "source": InputSet("source", (parse_selector("src/**"),), (parse_selector("**/*.md"),)),
    "shared": InputSet("shared", (parse_selector("test/support/**"),
                                  parse_selector({"literal": "pyproject.toml"}))),
    "unit": InputSet("unit", (parse_selector("test/unit/**"),)),
    "integration": InputSet("integration", (parse_selector("test/integration/**"),)),
    "git": InputSet("git", (parse_selector({"literal": ".gitattributes"}),)),
}
UNIT = InputContract("declared", ("source", "shared", "unit"))
INTEGRATION = InputContract("declared", ("source", "shared", "integration"))


def oracle_selected(paths, names, global_names=("git",)):
    """Independent selection using regular expressions written for these sets."""
    rules = {"source": (r"^src/.+$", r"\.md$"), "shared": (r"^(test/support/.+|pyproject\.toml)$",
                                                           None),
             "unit": (r"^test/unit/.+$", None), "integration": (r"^test/integration/.+$", None)}
    chosen = set()
    for path in paths:
        text = path.decode()
        for name in names:
            include, exclude = rules[name]
            if re.search(include, text) and not (exclude and re.search(exclude, text)):
                chosen.add(path)
        if "git" in global_names and text == ".gitattributes":
            chosen.add(path)
    return chosen


def inv(files):
    return Inventory(tuple(InventoryEntry(p, "file", "100644", "sha1:" + h * 40)
                           for p, h in sorted(files.items())), True)


BASE = {b"src/a.py": "a", b"src/README.md": "b", b"test/support/fix.py": "c",
        b"pyproject.toml": "d", b"test/unit/t.py": "e", b"test/integration/t.py": "f",
        b"doc/x.md": "1", b".gitattributes": "2"}


def unit(files, **options):
    return project(inv(files), "contract-u", UNIT, sets=SETS, global_sets=("git",), **options)


class Projections(unittest.TestCase):
    def test_selected_paths_match_the_independent_oracle_under_random_mutations(self):
        rng = random.Random(20261003)
        files = dict(BASE)
        pool = [b"src/b.py", b"src/deep/c.py", b"test/unit/u2.py", b"test/integration/i2.py",
                b"doc/y.md", b"test/support/s.py", b"src/NOTES.md", b"other.cfg"]
        for _ in range(200):
            path = rng.choice(list(files) + pool)
            action = rng.choice(("add", "edit", "delete"))
            if action == "delete":
                files.pop(path, None)
            else:
                files[path] = rng.choice("0123456789abcdef")
            for contract, names in ((UNIT, ("source", "shared", "unit")),
                                    (INTEGRATION, ("source", "shared", "integration"))):
                result = project(inv(files), "c", contract, sets=SETS, global_sets=("git",))
                selected = {bytes.fromhex(k[5:]) for k, _ in result.entries
                            if k.startswith("path:")}
                self.assertEqual(selected, oracle_selected(files, names))

    def test_unselected_changes_leave_the_projection_unchanged(self):
        before = unit(BASE)
        for path in (b"test/integration/t.py", b"doc/x.md", b"src/README.md"):
            changed = dict(BASE, **{}) | {path: "9"}
            self.assertEqual(unit(changed), before, path)
        self.assertNotEqual(inv(dict(BASE) | {b"doc/x.md": "9"}).content_id, inv(BASE).content_id)
        for path in (b"src/a.py", b"test/unit/t.py", b"pyproject.toml", b".gitattributes"):
            self.assertNotEqual(unit(dict(BASE) | {path: "9"}), before, path)

    def test_additions_under_empty_globs_and_absent_literals_change_the_projection(self):
        empty = {k: v for k, v in BASE.items() if not k.startswith(b"test/unit/")}
        self.assertIn(("set:unit", project(inv(empty), "c", UNIT, sets=SETS).entries[-1][1]),
                      project(inv(empty), "c", UNIT, sets=SETS).entries)
        self.assertNotEqual(unit(empty), unit(empty | {b"test/unit/new.py": "a"}))
        no_toml = {k: v for k, v in BASE.items() if k != b"pyproject.toml"}
        entries = dict(unit(no_toml).entries)
        self.assertEqual(entries[f"absent:{b'pyproject.toml'.hex()}"], "absent")
        self.assertNotEqual(unit(no_toml), unit(BASE))

    def test_type_and_mode_changes_change_the_projection(self):
        base = inv(BASE)
        changed = Inventory(tuple(InventoryEntry(e.path, e.type, "100755", e.identity)
                                  if e.path == b"src/a.py" else e for e in base.entries), True)
        self.assertNotEqual(project(changed, "c", UNIT, sets=SETS),
                            project(base, "c", UNIT, sets=SETS))

    def test_context_consumed_results_contract_and_completeness(self):
        contract = InputContract("declared", ("source",), context=("python",))
        complete = project(inv(BASE), "c", contract, sets=SETS, context=(("python", "3.14"),))
        self.assertTrue(complete.complete)
        self.assertNotEqual(project(inv(BASE), "c", contract, sets=SETS,
                                    context=(("python", "3.11"),)), complete)
        self.assertFalse(project(inv(BASE), "c", contract, sets=SETS).complete)
        consumed = project(inv(BASE), "c", contract, sets=SETS, context=(("python", "3.14"),),
                           consumed=(Selection("build", "build-1", 0),))
        self.assertIn(("consumes:build", "build-1@0"), consumed.entries)
        self.assertNotEqual(project(inv(BASE), "other", contract, sets=SETS,
                                    context=(("python", "3.14"),)), complete)
        partial = Inventory(inv(BASE).entries, False, ("drift",))
        self.assertFalse(project(partial, "c", UNIT, sets=SETS).complete)

    def test_whole_candidate_and_artifact_modes(self):
        whole = project(inv(BASE), "c", InputContract(), sets=SETS, candidate_content="sha256:x")
        self.assertEqual(whole.entries, (("candidate", "sha256:x"), ("contract", "c")))
        with self.assertRaises(InvalidRequest):
            project(inv(BASE), "c", InputContract(), sets=SETS)
        artifact = project(inv(BASE), "c", InputContract("artifact", artifacts=("wheel",)),
                           sets=SETS, context=(("wheel", "sha256:w"),))
        self.assertIn(("context:wheel", "sha256:w"), artifact.entries)
        with self.assertRaisesRegex(InvalidRequest, "undefined input set"):
            project(inv(BASE), "c", InputContract("declared", ("missing",)), sets=SETS)

    def test_cache_keys_on_exact_inputs_only(self):
        cache = ProjectionCache({})
        first = cache.get(inv(BASE), "c", UNIT, sets=SETS)
        self.assertIs(cache.get(inv(BASE), "c", UNIT, sets=SETS), first)
        other = cache.get(inv(BASE | {b"src/a.py": "f"}), "c", UNIT, sets=SETS)
        self.assertIsNot(other, first)
        self.assertNotEqual(other, first)
        self.assertEqual(len(cache.entries), 2)
        cache.get(inv(BASE), "c", UNIT, sets=SETS, context=(("x", "1"),))
        self.assertEqual(len(cache.entries), 3)


if __name__ == "__main__":
    unittest.main()
