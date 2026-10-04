"""Impact explanations, previews and rule tests, read-only on real captures."""

import os
from pathlib import Path
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.git.staged import capture_staged
from ledgislate.domain.candidates import Inventory, InventoryEntry
from ledgislate.domain.catalogue import InputContract
from ledgislate.domain.errors import InvalidRequest
from ledgislate.services.impact import RuleCase, explain, preview, rule_test
from ledgislate.services.invalidation import refresh_with_policy
from test_candidate_discovery import ident
from test_invalidation_refresh import CASE, POLICY, WitnessFixture
from test_storage_files import listing


class Impact(WitnessFixture):
    def observe(self, name, text="edited\n"):
        (self.path / name).parent.mkdir(parents=True, exist_ok=True)
        (self.path / name).write_text(text)
        self.git(self.path, "add", name)
        return self.capture()

    def test_explanations_say_why_unit_stayed_current_and_integration_did_not(self):
        observed = self.observe("test/integration/test_sync.py")
        rows = {row.gate: row for row in explain(self.book, CASE, observed, POLICY)}
        self.assertEqual(rows["test/unit"].decision, "retained")
        self.assertEqual(rows["test/unit"].text(),
                         "test/unit: retained; none of its declared inputs changed")
        integration = rows["test/integration"]
        self.assertEqual(integration.decision, "stale")
        self.assertEqual(integration.changed_inputs, ("path:test/integration/test_sync.py",))
        self.assertEqual(integration.matched, (("test/integration/test_sync.py",
                                                ("integration",)),))
        self.assertIn("changed inputs path:test/integration/test_sync.py", integration.text())
        self.assertEqual(rows["review/diff"].changed_inputs, ("candidate",))

    def test_unknown_changes_are_explained(self):
        observed = self.observe("new-test-config.ini")
        rows = {row.gate: row for row in explain(self.book, CASE, observed, POLICY)}
        self.assertEqual(rows["test/unit"].decision, "unknown")
        self.assertEqual(rows["test/unit"].unknown_paths, ("new-test-config.ini",))
        self.assertIn("unclassified changes new-test-config.ini", rows["test/unit"].text())

    def test_preview_reflects_disk_without_writing_or_refreshing(self):
        before_book = self.book
        observed = self.observe("src/app.py")
        state_root = listing(self.path)
        index = (self.path / ".git" / "index").read_bytes()
        mtime = os.stat(self.path / ".git" / "index").st_mtime_ns
        decisions = preview(self.book, CASE, observed, POLICY)
        self.assertEqual(decisions, {"review/diff": "stale", "test/integration": "stale",
                                     "test/unit": "stale"})
        self.assertIs(self.book, before_book)
        self.assertEqual(len(self.book.get(CASE).candidates), 1)
        self.assertEqual((listing(self.path), (self.path / ".git" / "index").read_bytes(),
                          os.stat(self.path / ".git" / "index").st_mtime_ns),
                         (state_root, index, mtime))
        refreshed = refresh_with_policy(self.book, CASE, observed, POLICY,
                                        expected_revision=self.book.get(CASE).qualification.revision)
        self.assertEqual(len(refreshed.get(CASE).candidates), 2)

    def test_stale_disk_observation_is_seen_on_the_next_command(self):
        first = self.observe("test/unit/test_app.py")
        self.assertEqual(preview(self.book, CASE, first, POLICY)["test/unit"], "stale")
        reverted = self.observe("test/unit/test_app.py", "test/unit/test_app.py\n")
        self.assertEqual(preview(self.book, CASE, reverted, POLICY)["test/unit"], "retained")


def inv(*paths):
    return Inventory(tuple(InventoryEntry(p, "file", "100644", "sha1:" + h * 40)
                           for p, h in paths), True)


class RuleTests(unittest.TestCase):
    GATES = {"unit": (InputContract("declared", ("source", "shared", "unit")), True),
             "integration": (InputContract("declared", ("source", "shared", "integration")), True)}
    BASE = ((b"src/a.py", "a"), (b"test/unit/t.py", "b"), (b"test/integration/t.py", "c"))

    def test_fixtures_report_mismatches_against_independent_expectations(self):
        cases = (
            RuleCase("integration edit", inv(*self.BASE),
                     inv((b"src/a.py", "a"), (b"test/unit/t.py", "b"),
                         (b"test/integration/t.py", "9")),
                     (("unit", "unaffected"), ("integration", "affected"))),
            RuleCase("cross-directory rename", inv(*self.BASE),
                     inv((b"src/a.py", "a"), (b"test/integration/t2.py", "b"),
                         (b"test/integration/t.py", "c")),
                     (("unit", "affected"), ("integration", "affected"))),
            RuleCase("wrong expectation", inv(*self.BASE),
                     inv(*self.BASE, (b"setup.cfg", "d")),
                     (("unit", "unaffected"), ("integration", "unaffected"))),
        )
        report = dict(rule_test(POLICY, self.GATES, cases))
        self.assertEqual(report["integration edit"], ())
        self.assertEqual(report["cross-directory rename"], ())
        self.assertEqual(report["wrong expectation"],
                         ("integration: expected unaffected, got unknown",
                          "unit: expected unaffected, got unknown"))
        with self.assertRaisesRegex(InvalidRequest, "every gate"):
            rule_test(POLICY, self.GATES, (RuleCase("partial", inv(), inv(), (("unit", "x"),)),))


if __name__ == "__main__":
    unittest.main()
