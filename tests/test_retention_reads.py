"""Task 16.01: a retention policy is never applied by ordinary reads.

Even a policy that would delete payloads immediately leaves every state-root
byte unchanged when cases are checked, listed or inspected; only explicit
maintenance (16.03-16.06) may apply retention stages.
"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]


from test_cli_recording import RecordingFixture
from test_cli_workspace import POLICY
from test_storage_files import listing


class ReadsNeverApply(RecordingFixture):
    def test_an_aggressive_policy_changes_nothing_on_ordinary_reads(self):
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "unit")
        base = POLICY.split("[retention]")[0]
        (self.state / "ledgislate.toml").write_text(
            base + "[retention]\nclock = \"utc\"\n[[retention.stages]]\nafter_days = 0\n"
                   "operation = \"delete-payloads\"\n")
        before = listing(self.state)
        self.cli("check", *self.here(), expect=1)
        self.cli("status", *self.here())
        evidence = self.cli("evidence", *self.here())["result"]
        self.assertEqual(listing(self.state), before)  # Not one byte changed or removed.
        self.assertIn("owned_original", str(evidence))


if __name__ == "__main__":
    unittest.main()
