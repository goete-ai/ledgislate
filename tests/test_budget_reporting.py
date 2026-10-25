"""An over-budget store is reported after writes and in status (29.03)."""

import contextlib
import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.storage.representations import read_object
from ledgislate.domain.identity import parse_digest
from ledgislate.wiring import main
from test_budget_accounting import AUTOMATIC, Sentinels
from test_evidence_budget import BUDGET
from test_retention_maintenance import MaintenanceFixture


class Reporting(MaintenanceFixture):
    def setUp(self):
        super().setUp()
        self.second_case()  # An open case to write into.

    def configure(self, limit, template=BUDGET):
        config = self.state / "ledgislate.toml"
        config.write_text(config.read_text().split("[retention]")[0]
                          + template.format(limit=limit))

    def human(self, *argv):
        """A command without --json: its exit status, stdout and stderr."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(self.state)])
        return status, out.getvalue(), err.getvalue()

    def envelope(self, *argv):
        """A --json command's full envelope, and its stderr."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(self.state), "--json"])
        self.assertEqual(status, 0, err.getvalue())
        return json.loads(out.getvalue()), err.getvalue()

    def write(self, index, mode="json"):
        argv = ("done", *self.here(), "--gate", "test/unit", "--message",
                f"evidence {index}", "--request-id", f"write-{index}")
        return self.envelope(*argv) if mode == "json" else self.human(*argv)

    def budget(self):
        return self.cli("status", *self.here())["result"].get("budget")

    def manifests(self):
        ledger, root = self.ledger()
        found = set()
        for path in (self.state / "objects" / "sha256").iterdir():
            if path.name.startswith(".tmp-"):
                continue
            data = read_object(root, parse_digest(f"sha256:{path.name}"))
            if data is not None and data.startswith(b'{"empty_directories":'):
                found.add(path.name)
        return found

    def test_without_a_budget_nothing_is_reported(self):
        envelope, stderr = self.write(1)
        self.assertNotIn("budget", envelope)
        self.assertEqual(stderr, "")
        self.assertIsNone(self.budget())

    def test_status_shows_the_budget_below_at_and_over(self):
        self.configure(10**12)
        below = self.budget()
        self.assertEqual((below["status"], below["over_bytes"], below["automatic"]),
                         ("below", 0, False))
        # The figure is the plan's stored total.
        self.assertEqual(below["stored_bytes"], self.plan(1)[0]["budget"]["stored_bytes"])
        self.configure(below["stored_bytes"])
        self.assertEqual(self.budget()["status"], "at")
        self.configure(below["stored_bytes"] - 1)
        over = self.budget()
        self.assertEqual((over["status"], over["over_bytes"]), ("over", 1))
        self.assertNotIn("last_automatic", over)

    def test_a_write_within_budget_reports_nothing_new(self):
        self.configure(10**12)
        envelope, stderr = self.write(1)
        self.assertNotIn("budget", envelope)
        status, _, stderr = self.write(2, mode="human")
        self.assertEqual((status, stderr), (0, ""))

    def test_a_write_over_budget_without_automatic_maintenance(self):
        self.configure(1)
        envelope, stderr = self.write(1)
        self.assertEqual((envelope["ok"], envelope["outcome"]), (True, "succeeded"))
        self.assertEqual(envelope["publication"]["state"], "published")
        budget = envelope["budget"]
        self.assertEqual((budget["status"], budget["max_bytes"], budget["automatic"],
                          budget["inspect"]), ("over", 1, False, "ledgislate maintenance plan"))
        self.assertEqual(budget["over_bytes"], budget["stored_bytes"] - 1)
        self.assertEqual(budget["stored_bytes"], self.budget()["stored_bytes"])
        self.assertEqual(stderr, "")  # --json keeps successful stderr empty.
        status, stdout, stderr = self.write(2, mode="human")
        self.assertEqual(status, 0)
        self.assertIn('request_id: "write-2"', stdout)
        self.assertRegex(stderr, r"^ledgislate: warning: stored evidence is \d+ bytes, \d+ "
                                 r"over the 1-byte retention budget; see 'ledgislate "
                                 r"maintenance plan'\n$")
        # Reads, previews and maintenance itself never report it.
        self.assertNotIn("budget", self.envelope("status", *self.here())[0])
        self.assertNotIn("budget", self.envelope("maintenance", "plan")[0])
        # A replayed write publishes nothing and reports nothing.
        self.assertNotIn("budget", self.write(1)[0])

    def test_an_unreachable_budget_with_automatic_maintenance(self):
        """A pinned store that can never meet its budget, even when nothing is reclaimed."""
        for capture in sorted(self.captures_of(self.first)):
            self.cli("retention", "pin", "--capture", capture, "--reason", "baseline")
        self.configure(1, AUTOMATIC)
        # The first run may still pack held evidence (lossless); the shortfall stays.
        status, _, stderr = self.write(1, mode="human")
        self.assertEqual(status, 0)
        self.assertIn("-byte shortfall remains, kept by held: ", stderr)
        # Then nothing is left to reclaim, and that is reported too.
        status, _, stderr = self.write(2, mode="human")
        self.assertEqual(status, 0)
        self.assertIn("ledgislate: warning: automatic maintenance could reclaim nothing: a ",
                      stderr)
        self.assertIn("-byte shortfall remains, kept by held: ", stderr)
        self.assertIn("pin:baseline", stderr)
        self.assertIn("see 'ledgislate retention holds'", stderr)
        envelope, stderr = self.write(3)
        self.assertEqual((envelope["budget"]["status"], envelope["budget"]["automatic"]),
                         ("over", True))
        self.assertEqual(stderr, "")
        budget = self.budget()
        last = budget["last_automatic"]
        self.assertEqual((budget["status"], last["state"], last["status"]),
                         ("over", "completed", "shortfall"))
        self.assertGreater(last["shortfall_bytes"], 0)
        self.assertTrue(any("pin:baseline" in g["reason"] for g in last["held_by"]))
        self.assertTrue(all(g["objects"] > 0 and g["bytes"] > 0 for g in last["held_by"]))

    def test_the_check_reads_and_compresses_no_payloads(self):
        self.configure(1)
        before = {p.name for p in (self.state / "objects" / "sha256").iterdir()}
        allowed = self.manifests()
        with Sentinels(self.state) as seen:
            envelope, _ = self.write(1)
            self.budget()
        self.assertEqual(envelope["budget"]["status"], "over")
        old = [n for n in seen.reads if n in before and n not in allowed]
        self.assertEqual((old, seen.compressed), ([], 0))


if __name__ == "__main__":
    unittest.main()
