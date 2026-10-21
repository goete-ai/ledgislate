"""Versioned per-gate content normalizers (24.02)."""

from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain import normalizers as registry
from ledgislate.domain.candidates import Inventory, InventoryEntry
from ledgislate.domain.catalogue import CatalogueError, InputContract, InputNormalization
from ledgislate.domain.fingerprints import project
from ledgislate.domain.identity import parse_id
from ledgislate.domain.selectors import InputSet, parse_selector
from ledgislate.services import normalizers
from ledgislate.services.normalizers import normalize
from ledgislate.services.policy import capture_policy
from ledgislate.wiring import FileLedger
from test_cli_recording import WAIVABLE, RecordingFixture
from test_cli_workspace import GATES

UNIT_INPUTS = '"inputs":{"mode":"declared","sets":["source","shared","unit"]}'
NORMALIZING = UNIT_INPUTS[:-1] + (
    ',"normalize":[{"include":["src/**"],"normalizer":"python-comments@1"},'
    '{"include":["test/unit/**"],"normalizer":"whitespace@1"}]}')
SOURCE = b'"""Module docstring.\n\n>>> double(2)\n4\n"""\n\n\ndef double(x):\n    return x * 2\n'


def py(data: bytes) -> str | None:
    return normalize("python-comments@1", data)


class Whitespace(unittest.TestCase):
    def test_line_endings_and_trailing_whitespace_are_ignored(self):
        base = normalize("whitespace@1", b"a = 1\nb = 2\n")
        self.assertEqual(normalize("whitespace@1", b"a = 1  \r\nb = 2\t\r\n"), base)
        self.assertEqual(normalize("whitespace@1", b"a = 1\rb = 2\r"), base)
        self.assertNotEqual(normalize("whitespace@1", b"a = 1\nb = 3\n"), base)
        self.assertNotEqual(normalize("whitespace@1", b"a  = 1\nb = 2\n"), base)  # Inner space.
        self.assertNotEqual(normalize("whitespace@1", b"a = 1\n\nb = 2\n"), base)  # A new line.

    def test_binary_and_oversized_files_keep_their_raw_identity(self):
        self.assertIsNone(normalize("whitespace@1", b"\x00\x01binary"))
        self.assertIsNone(normalize("whitespace@1", b"x" * (normalizers.MAX_BYTES + 1)))
        self.assertIsNone(normalize("whitespace@1", None))
        self.assertTrue(normalize("whitespace@1", b"").startswith("whitespace@1=sha256:"))


class PythonComments(unittest.TestCase):
    def test_comment_only_edits_are_ignored(self):
        base = py(SOURCE)
        edited = SOURCE.replace(b"    return x * 2\n", b"    return x * 2  # doubled\n")
        self.assertEqual(py(edited), base)
        commented = SOURCE.replace(b"\n\n\ndef", b"\n# helper\n\ndef")
        self.assertEqual(py(commented), base)  # A blank line became a comment line.
        self.assertEqual(py(commented.replace(b"# helper", b"# a better helper")), base)

    def test_line_moves_and_code_changes_count(self):
        base = py(SOURCE)
        self.assertNotEqual(py(SOURCE.replace(b"def double", b"# new line\ndef double")), base)
        self.assertNotEqual(py(SOURCE.replace(b"x * 2", b"x * 3")), base)
        mixed = SOURCE.replace(b"    return x * 2\n", b"    return x * 3  # tripled\n")
        self.assertNotEqual(py(mixed), base)

    def test_significant_comment_like_content_counts(self):
        cases = {
            "docstring": (SOURCE, SOURCE.replace(b"Module docstring", b"Module text")),
            "doctest": (SOURCE, SOURCE.replace(b"4\n", b"5\n", 1)),
            "type pragma": (b"x = f()  # type: ignore\n", b"x = f()  # type: ignore[attr]\n"),
            "noqa": (b"import os  # noqa\n", b"import os  # noqa: F401\n"),
            "pragma": (b"if x:  # pragma: no cover\n    pass\n", b"if x:\n    pass\n"),
            "shebang": (b"#!/usr/bin/env python3\nx = 1\n", b"#!/usr/bin/python\nx = 1\n"),
            "encoding": (b"# -*- coding: utf-8 -*-\nx = 1\n", b"# -*- coding: latin-1 -*-\nx = 1\n"),
            "doctest comment": (b"x = 1  # >>> x\n", b"x = 1  # >>> y\n"),
            "byte-order mark": (b"x = 1\n", b"\xef\xbb\xbfx = 1\n"),
        }
        for name, (before, after) in cases.items():
            with self.subTest(name=name):
                self.assertIsNotNone(py(before))
                self.assertNotEqual(py(before), py(after))

    def test_unparsable_files_keep_their_raw_identity(self):
        for data in (b'x = """unterminated\n', b"def f(:\n\tpass\n  pass\n",
                     b"x = 1\x00\n", b"# coding: unknown-codec\nx = 1\n",
                     b"x = '\xff'\n"):
            with self.subTest(data=data):
                self.assertIsNone(py(data))


class Contracts(unittest.TestCase):
    def test_normalizers_are_part_of_the_frozen_contract(self):
        plain = {g.instance_id: g for g in capture_policy(GATES.encode(), "commit").gates}
        normal = {g.instance_id: g for g in capture_policy(
            GATES.replace(UNIT_INPUTS, NORMALIZING).encode(), "commit").gates}
        self.assertNotEqual(plain["test/unit"].contract, normal["test/unit"].contract)
        self.assertEqual(plain["test/integration"].contract, normal["test/integration"].contract)
        self.assertEqual([r.normalizer for r in normal["test/unit"].inputs.normalize],
                         ["python-comments@1", "whitespace@1"])
        self.assertEqual(len(plain["test/unit"].aspects()["inputs"]), 4)

    def test_unknown_or_misplaced_normalizers_are_refused(self):
        for replacement, message in (
                (UNIT_INPUTS[:-1] + ',"normalize":[{"include":["src/**"],"normalizer":"rot13@1"}]}',
                 "unknown normalizer"),
                (UNIT_INPUTS[:-1] + ',"normalize":[]}', "nonempty array"),
                (UNIT_INPUTS[:-1] + ',"normalize":[{"include":["src/**"]}]}', "normalizer")):
            with self.subTest(message=message):
                with self.assertRaisesRegex(CatalogueError, message):
                    capture_policy(GATES.replace(UNIT_INPUTS, replacement).encode(), "commit")
        with self.assertRaisesRegex(Exception, "only valid in declared mode"):
            InputContract("candidate", normalize=(
                InputNormalization((parse_selector("src/**"),), "whitespace@1"),))
        self.assertEqual(set(normalizers.NORMALIZERS), registry.NAMES)

    def test_projection_uses_the_normalized_identity_for_named_paths_only(self):
        inventory = Inventory((InventoryEntry(b"src/a.py", "file", "100644", "sha1:" + "a" * 40),
                               InventoryEntry(b"src/b.txt", "file", "100644",
                                              "sha1:" + "b" * 40)), True)
        inputs = InputContract("declared", ("source",), normalize=(
            InputNormalization((parse_selector("src/*.py"),), "python-comments@1"),))
        sets = {"source": InputSet("source", (parse_selector("src/**"),))}
        normalized = {("python-comments@1", "sha1:" + "a" * 40): "python-comments@1=sha256:n"}
        entries = dict(project(inventory, "v1", inputs, sets=sets, normalized=normalized).entries)
        self.assertEqual(entries["path:" + b"src/a.py".hex()],
                         "file:100644:python-comments@1=sha256:n")
        self.assertEqual(entries["path:" + b"src/b.txt".hex()], "file:100644:sha1:" + "b" * 40)
        raw = dict(project(inventory, "v1", inputs, sets=sets).entries)
        self.assertEqual(raw["path:" + b"src/a.py".hex()], "file:100644:sha1:" + "a" * 40)


class EndToEnd(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.write("src/app.py", SOURCE)
        self.write("test/unit/t.py", b"def test():\n    assert True\n")
        self.write("test/unit/data.bin", b"\x00\x01\x02")
        (self.state / "GATES.md").write_text(WAIVABLE.replace(UNIT_INPUTS, NORMALIZING))
        self.case = self.cli("begin", *self.here(), "--profile", "commit",
                             "--request-id", "normalizing")["result"]["qualification"]
        for gate in ("test/unit", "test/integration"):
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok",
                     "--request-id", f"pass-{gate}")
        self.engine = FileLedger()
        self.root = self.engine.admit_root(str(self.state))
        self.serial = 0

    def write(self, path, data: bytes):
        target = self.repo_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        self.git(self.repo_path, "add", path)

    def refresh(self):
        self.serial += 1
        self.cli("refresh", *self.here(), "--request-id", f"r{self.serial}")
        return {g["gate"]: g["applicability"]
                for g in self.cli("check", *self.here(), expect=1)["result"]["gates"]}

    def test_comment_and_whitespace_edits_keep_the_gate_current(self):
        self.write("src/app.py", SOURCE.replace(b"x * 2\n", b"x * 2  # doubled\n"))
        self.write("test/unit/t.py", b"def test():   \r\n    assert True\r\n")
        impact = {g["gate"]: g for g in self.cli("impact", *self.here())["result"]["gates"]}
        unit = impact["test/unit"]
        self.assertEqual(unit["decision"], "retained")
        self.assertEqual(unit["ignored"], [
            {"path": "src/app.py", "normalizer": "python-comments@1"},
            {"path": "test/unit/t.py", "normalizer": "whitespace@1"}])
        self.assertIn("src/app.py changed only in content ignored by python-comments@1",
                      unit["explanation"])
        self.assertEqual(impact["test/integration"]["decision"], "stale")
        states = self.refresh()
        self.assertEqual((states["test/unit"], states["test/integration"]), ("current", "stale"))
        # The raw identity is still what the candidate records.
        case = self.engine.load_cases(self.root).get(parse_id(self.case, "qualification"))
        first, latest = case.candidates[0].inventory, case.candidates[-1].inventory
        identity = {e.path: e.identity for e in latest.entries}
        self.assertNotEqual(identity[b"src/app.py"],
                            {e.path: e.identity for e in first.entries}[b"src/app.py"])

    def test_significant_edits_parse_failures_and_binaries_stale(self):
        for path, data in (("src/app.py", SOURCE.replace(b"Module docstring", b"Changed doc")),
                           ("src/app.py", b'x = """unterminated\n'),
                           ("src/app.py", SOURCE.replace(b"x * 2\n", b"x * 3  # tripled\n")),
                           ("test/unit/data.bin", b"\x00\x01\x02 ")):
            with self.subTest(path=path, data=data[:20]):
                self.write(path, data)
                self.assertEqual(self.refresh()["test/unit"], "stale")
                # An exact revert restores the recorded identity.
                self.write("src/app.py", SOURCE)
                self.write("test/unit/data.bin", b"\x00\x01\x02")
                self.assertEqual(self.refresh()["test/unit"], "current")

    def test_a_normalizer_upgrade_is_a_policy_revision(self):
        upgraded = dict(normalizers.NORMALIZERS, **{"whitespace@2": normalizers.whitespace_v1})
        with mock.patch.object(registry, "NAMES", frozenset(upgraded)), \
                mock.patch.dict(normalizers.NORMALIZERS, upgraded):
            (self.state / "GATES.md").write_text(WAIVABLE.replace(UNIT_INPUTS, NORMALIZING.replace(
                "whitespace@1", "whitespace@2")))
            dry = self.cli("policy", "refresh", *self.here(), "--reason", "upgrade",
                           "--dry-run")["result"]
            self.assertEqual([(c["gate"], c["aspects"], c["recertify"])
                              for c in dry["change"]["changed"]],
                             [("test/unit", ["inputs"], True)])
            self.cli("policy", "refresh", *self.here(), "--reason", "upgrade",
                     "--expect-revision", str(dry["expected_revision"]), "--expect-policy",
                     dry["expected_policy"], "--request-id", "upgrade")
            states = {g["gate"]: g["applicability"]
                      for g in self.cli("check", *self.here(), expect=1)["result"]["gates"]}
            self.assertEqual((states["test/unit"], states["test/integration"]),
                             ("stale", "current"))


if __name__ == "__main__":
    unittest.main()
