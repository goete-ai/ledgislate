"""Independent case accounting detects disappearance before worker discovery."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from tools.foundations.inventory import expected_ids, INSTALLED_MODULES, SOURCE_MODULES


ROOT = Path(__file__).resolve().parents[1]


class FoundationInventory(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-inventory-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "tests").mkdir()

    def module(self, source):
        path = self.root / "tests/test_bootstrap.py"
        path.write_text(source, encoding="utf-8")
        return path

    def fixtures(self):
        shutil.copyfile(ROOT / "tests/test_domain_fixtures.py", self.root / "tests/test_domain_fixtures.py")
        (self.root / "spec").mkdir()
        path = self.root / "spec/invalidation-cases.json"
        shutil.copyfile(ROOT / "spec/invalidation-cases.json", path)
        return path

    def test_complete_source_and_installed_inventory_have_explicit_modules(self):
        self.assertEqual(len(SOURCE_MODULES), 18)
        self.assertEqual(len(INSTALLED_MODULES), 6)
        source = expected_ids(ROOT, SOURCE_MODULES)
        installed = expected_ids(ROOT, INSTALLED_MODULES)
        self.assertTrue(set(installed) < set(source))
        self.assertEqual(len(source), len(set(source)))
        generated = [item for item in source if ".ProductionInvalidationCases." in item]
        self.assertEqual(generated, [f"test_domain_fixtures.ProductionInvalidationCases.test_I{n:02d}"
                                     for n in range(1, 41)])

    def test_inventory_reads_without_executing_imports_or_module_code(self):
        self.module("raise RuntimeError('must not execute')\nimport unavailable_module\n"
                    "class Example(unittest.TestCase):\n    def test_one(self): pass\n")
        self.assertEqual(expected_ids(self.root, ("test_bootstrap",)), ("test_bootstrap.Example.test_one",))

    def test_removed_method_changes_the_pre_execution_inventory(self):
        path = self.module("class Example(unittest.TestCase):\n"
                           "    def test_one(self): pass\n    def test_two(self): pass\n")
        before = expected_ids(self.root, ("test_bootstrap",))
        path.write_text(path.read_text().replace("    def test_two(self): pass\n", ""), encoding="utf-8")
        after = expected_ids(self.root, ("test_bootstrap",))
        self.assertEqual(set(before) - set(after), {"test_bootstrap.Example.test_two"})

    def test_missing_and_duplicate_fixture_ids_are_rejected(self):
        path = self.fixtures()
        original = json.loads(path.read_text())
        for cases in (original["cases"][:-1], original["cases"][:-1] + [original["cases"][0]]):
            with self.subTest(ids=[case["id"] for case in cases]):
                path.write_text(json.dumps({"cases": cases}), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "fixture IDs"):
                    expected_ids(self.root, ("test_domain_fixtures",))

    def test_missing_module_and_empty_or_duplicate_request_are_rejected(self):
        for modules in ((), ("test_bootstrap", "test_bootstrap"), ("unknown_module",), ("test_bootstrap",)):
            with self.subTest(modules=modules), self.assertRaises(ValueError):
                expected_ids(self.root, modules)

    def test_empty_duplicate_or_unsupported_discovery_is_rejected(self):
        sources = (
            "class Example(unittest.TestCase): pass\n",
            "class Example(unittest.TestCase):\n    def test_one(self): pass\n    def test_one(self): pass\n",
            "class Example(unittest.TestCase):\n    def test_one(self): pass\n"
            "class Example(unittest.TestCase):\n    def test_two(self): pass\n",
            "class Example(OtherTests):\n    def test_one(self): pass\n",
            "class Example(unittest.TestCase):\n    if True:\n        def test_one(self): pass\n",
            "def load_tests(*args): pass\n",
        )
        for source in sources:
            with self.subTest(source=source):
                self.module(source)
                with self.assertRaises(ValueError):
                    expected_ids(self.root, ("test_bootstrap",))

    def test_missing_generated_fixture_class_is_rejected(self):
        self.fixtures()
        (self.root / "tests/test_domain_fixtures.py").write_text(
            "class Example(unittest.TestCase):\n    def test_one(self): pass\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "missing generated"):
            expected_ids(self.root, ("test_domain_fixtures",))
