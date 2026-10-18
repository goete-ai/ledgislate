"""The self-hosted evidence store tool against small real repositories."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from test_candidate_discovery import GitFixture

TOOL = str(ROOT / "tools" / "evidence_store.py")


class EvidenceStore(GitFixture):
    def setUp(self):
        super().setUp()
        self.repo_path = self.repo()
        self.source = self.repo_path / "verification"
        (self.source / "01.01" / "attempt-001").mkdir(parents=True)
        (self.source / "01.01" / "attempt-001" / "report.json").write_text('{"passed": true}')
        (self.source / "01.01" / "completion.md").write_text("done\n")
        (self.source / "README.md").write_text("evidence\n")
        self.git(self.repo_path, "add", ".")
        self.git(self.repo_path, "commit", "--quiet", "-m", "evidence")
        self.store = self.base / "store"

    def tool(self, *argv, expect=0):
        result = subprocess.run([sys.executable, "-B", TOOL, *argv], capture_output=True,
                                text=True, timeout=120,
                                env={**self.env, "LEDGISLATE_EVIDENCE_ROOT": str(self.store)})
        self.assertEqual(result.returncode, expect, result.stderr)
        return result.stdout

    def test_import_verify_record_show_check_and_backup(self):
        rows = [json.loads(line) for line in self.tool("import", "--source",
                                                       str(self.source)).splitlines()]
        self.assertEqual([(r["task"], r["kind"], r["origin"], r["replayed"]) for r in rows],
                         [("01.01", "directory", "imported_report", False),
                          ("README", "file", "imported_report", False)])
        again = [json.loads(line) for line in self.tool("import", "--source",
                                                        str(self.source)).splitlines()]
        self.assertTrue(all(r["replayed"] for r in again))
        report = json.loads(self.tool("verify", "--source", str(self.source)))
        self.assertEqual((report["tracked_files"], report["matching"], report["missing"],
                          report["different"]), (3, 3, [], []))
        new_work = self.base / "run-001"
        new_work.mkdir()
        (new_work / "report.json").write_text('{"passed": true, "tests": 4}')
        recorded = json.loads(self.tool("record", "02.01", str(new_work)))
        self.assertEqual((recorded["task"], recorded["origin"]), ("02.01", "development_evidence"))
        shown = json.loads(self.tool("show", "02.01"))
        self.assertEqual([r["capture"] for r in shown], [recorded["capture"]])
        self.assertTrue(json.loads(self.tool("record", "02.01", str(new_work)))["replayed"])
        (new_work / "attempt-002.json").write_text('{"passed": true}')
        grown = json.loads(self.tool("record", "02.01", str(new_work)))
        self.assertNotEqual(grown["object"], recorded["object"])
        self.assertEqual(len(json.loads(self.tool("show", "02.01"))), 2)
        self.tool("show", "99.99", expect=1)
        check = json.loads(self.tool("check"))
        self.assertEqual((check["coherent"], check["evidence_records"]), (True, 4))
        copy = json.loads(self.tool("backup", str(self.base / "backup")))
        self.assertTrue(Path(copy["backup"], "root.json").exists())
        self.assertTrue(Path(copy["backup"], "BACKUP.json").exists())
        # The backup restores into a new store that keeps every record and payload.
        restored = self.base / "restored store"
        result = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "restore", "--backup", copy["backup"],
             "--state-root", str(restored), "--json"], capture_output=True, text=True,
            timeout=120, env={**self.env, "PYTHONPATH": str(ROOT / "src")})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.store = restored
        self.assertEqual(json.loads(self.tool("check"))["evidence_records"], 4)
        self.assertEqual([r["capture"] for r in json.loads(self.tool("show", "02.01"))],
                         [r["capture"] for r in shown] + [grown["capture"]])
        verified = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "verify", "--payloads", "--state-root",
             str(restored), "--json"], capture_output=True, text=True, timeout=120,
            env={**self.env, "PYTHONPATH": str(ROOT / "src")})
        self.assertEqual(verified.returncode, 0, verified.stdout)

    def test_verify_detects_changed_and_missing_tracked_evidence(self):
        self.tool("import", "--source", str(self.source))
        (self.source / "01.01" / "completion.md").write_text("rewritten\n")
        (self.source / "late.txt").write_text("added after import\n")
        self.git(self.repo_path, "add", ".")
        report = json.loads(self.tool("verify", "--source", str(self.source), expect=1))
        self.assertEqual(report["different"], ["verification/01.01/completion.md"])
        self.assertEqual(report["missing"], ["verification/late.txt"])

    def test_store_inside_the_checkout_is_refused(self):
        inside = ROOT / ".self-store-test"
        result = subprocess.run([sys.executable, "-B", TOOL, "import", "--source",
                                 str(self.source)], capture_output=True, text=True, timeout=60,
                                env={**self.env, "LEDGISLATE_EVIDENCE_ROOT": str(inside)})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("inside source root", result.stderr)
        self.assertFalse(inside.exists())


if __name__ == "__main__":
    unittest.main()
