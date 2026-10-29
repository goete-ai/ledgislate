"""The self-hosted evidence store tool against small real repositories."""

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from test_candidate_discovery import GitFixture

TOOL = str(ROOT / "tools" / "evidence_store.py")
# Read before fixtures sanitize the environment: a platform row runs from a
# snapshot without history and names the checkout holding it.
HISTORY = os.environ.get("LEDGISLATE_GIT_HISTORY", str(ROOT))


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
        # Two imports and two runs, each held by a closed case (27.06).
        self.assertEqual((check["coherent"], check["legacy_records"], check["runs"]),
                         (True, 0, 4))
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
        self.assertEqual(json.loads(self.tool("check"))["runs"], 4)
        self.assertEqual([r["capture"] for r in json.loads(self.tool("show", "02.01"))],
                         [r["capture"] for r in shown] + [grown["capture"]])
        verified = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "verify", "--payloads", "--state-root",
             str(restored), "--json"], capture_output=True, text=True, timeout=120,
            env={**self.env, "PYTHONPATH": str(ROOT / "src")})
        self.assertEqual(verified.returncode, 0, verified.stdout)

    def legacy_store(self):
        """A store as the pre-27.06 helper left it: one case-less published record."""
        from ledgislate.domain.identity import TypedID, canonical_json, digest_bytes
        from ledgislate.domain.records import Envelope, Record, RecordRef
        from ledgislate.storage.evidence import capture_directory
        from ledgislate.storage.files import create_root
        from ledgislate.storage.ids import random_id
        from ledgislate.storage.publication import Batch
        from ledgislate.storage.recovery import submit
        import hashlib
        root = create_root(self.store)
        run = self.base / f"old run for {self.store.name}"
        run.mkdir()
        (run / "report.json").write_text('{"passed": true}')
        capture = capture_directory(root, random_id("capture"), run)
        body = {"task": "05.01", "capture": str(capture.id), "kind": "directory",
                "object": str(capture.object), "size": capture.size,
                "origin": "development_evidence", "source": str(run), "note": "old"}
        operation = TypedID("operation", hashlib.sha256(b"legacy").hexdigest()[:32])
        request = canonical_json(body)
        submit(root, operation, request, lambda head: Batch(Envelope(
            1, operation, digest_bytes(request), TypedID("generation", "a" * 32), None, None,
            (Record("representation", f"evidence:05.01:{capture.object}", body,
                    (RecordRef("object", str(capture.object), capture.object),)),))))
        return capture

    def test_records_from_before_27_06_are_adopted_and_become_reclaimable(self):
        capture = self.legacy_store()
        self.assertEqual(json.loads(self.tool("check"))["legacy_records"], 1)
        adopted = json.loads(self.tool("adopt"))
        self.assertEqual([(a["capture"], a["replayed"]) for a in adopted],
                         [(str(capture.id), False)])
        self.assertTrue(json.loads(self.tool("adopt"))[0]["replayed"])  # Idempotent.
        [row] = json.loads(self.tool("show", "05.01"))
        self.assertEqual((row["capture"], row["state"], row["outcome"], row["origin"]),
                         (str(capture.id), "abandoned", "not_run", "adopted"))
        # With the self-hosting retention policy the adopted evidence ages out.
        (self.store / "ledgislate.toml").write_text(
            (ROOT / "tools" / "self" / "ledgislate.toml").read_text())
        env = {**self.env, "PYTHONPATH": str(ROOT / "src")}

        def ledgislate(*argv):
            done = subprocess.run([sys.executable, "-B", "-m", "ledgislate", *argv,
                                   "--state-root", str(self.store), "--json"],
                                  capture_output=True, text=True, timeout=120, env=env)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            return json.loads(done.stdout)["result"]

        import time
        plan = ledgislate("maintenance", "plan", "--at", str(int(time.time()) + 400 * 86400))
        # The adopted capture, and the adoption's own summary, both age out.
        self.assertIn(str(capture.id), plan["delete"])
        self.assertEqual(len(plan["delete"]), 2)
        path = self.base / "plan.json"
        path.write_text(json.dumps(plan))
        ledgislate("maintenance", "apply", "--plan", str(path))
        self.assertEqual(ledgislate("verify", "--payloads")["problems"], [])

    def test_an_interrupted_adoption_resumes_without_duplicates(self):
        """Stopped before the batch, after it publishes but before closing, and after closing."""
        from ledgislate.domain.identity import parse_id
        from ledgislate.wiring import FileLedger
        for step, before in (("apply", True), ("close", True), ("close", False)):
            with self.subTest(step=step, before=before):
                self.store = self.base / f"store {step} {before}"
                capture = self.legacy_store()
                script = (
                    "import os, sys\n"
                    f"sys.path.insert(0, {str(ROOT / 'tools')!r})\n"
                    "sys.argv = ['evidence_store.py', 'adopt']\n"
                    "import evidence_store as tool\n"
                    "real = tool.cli\n"
                    "def cli(*argv):\n"
                    f"    if argv[0] == {step!r} and {before}:\n"
                    "        os._exit(9)\n"
                    "    result = real(*argv)\n"
                    f"    if argv[0] == {step!r} and not {before}:\n"
                    "        os._exit(9)\n"
                    "    return result\n"
                    "tool.cli = cli\n"
                    "raise SystemExit(tool.main())\n")
                died = subprocess.run([sys.executable, "-B", "-c", script], capture_output=True,
                                      text=True, timeout=120,
                                      env={**self.env, "LEDGISLATE_EVIDENCE_ROOT": str(self.store)})
                self.assertEqual(died.returncode, 9, died.stderr)
                staged = sorted(p.name for p in (self.store / "staging").glob("*.json"))
                resumed = json.loads(self.tool("adopt"))
                self.assertEqual([a["capture"] for a in resumed], [str(capture.id)])
                again = json.loads(self.tool("adopt"))
                self.assertTrue(again[0]["replayed"])
                engine = FileLedger()
                book = engine.load_cases(engine.admit_root(str(self.store)))
                cases = [c for c in book.cases if c.context == "none:legacy-05.01"]
                self.assertEqual(len(cases), 1)
                [case] = cases
                self.assertEqual(case.state, "abandoned")
                gates = sorted(r.gate_id for r in case.qualification.results)
                self.assertEqual(gates, ["run/captures", "run/summary"])
                self.assertEqual(case.qualification.id, resumed[0]["qualification"])
                # Resuming after the batch published captures nothing new.
                after = sorted(p.name for p in (self.store / "staging").glob("*.json"))
                if step == "close":
                    self.assertEqual(after, staged)
                [row] = json.loads(self.tool("show", "05.01"))
                self.assertEqual((row["capture"], row["state"]), (str(capture.id), "abandoned"))

    def run_dir(self, name="run"):
        path = self.base / name
        path.mkdir(exist_ok=True)
        (path / "report.json").write_text('{"tests": 4}')
        return path

    def record(self, *argv, expect=0):
        out = self.tool("record", "29.02", *argv, expect=expect)
        return json.loads(out) if expect == 0 else out

    def outcomes(self):
        return sorted((r["qualification"], r["outcome"])
                      for r in json.loads(self.tool("show", "29.02")))

    def test_a_changed_outcome_or_note_is_a_new_run(self):
        """The reviewed defect: identical content recorded passed, then failed (29.02)."""
        path = str(self.run_dir())
        passed = self.record(path)
        failed = self.record(path, "--outcome", "failed")
        self.assertFalse(failed["replayed"])
        self.assertNotEqual(failed["qualification"], passed["qualification"])
        self.assertEqual(failed["outcome"], "failed")
        self.assertEqual(self.outcomes(), sorted([(passed["qualification"], "passed"),
                                                  (failed["qualification"], "failed")]))
        # The same capture object: identical content, stored once.
        self.assertEqual(failed["object"], passed["object"])
        noted = self.record(path, "--outcome", "failed", "--note", "flaky on retry")
        self.assertNotIn(noted["qualification"],
                         (passed["qualification"], failed["qualification"]))
        # Every identical assertion replays its own run.
        for argv, earlier in (((), passed), (("--outcome", "failed"), failed),
                              (("--outcome", "failed", "--note", "flaky on retry"), noted)):
            again = self.record(path, *argv)
            self.assertTrue(again["replayed"])
            self.assertEqual(again["qualification"], earlier["qualification"])
        self.assertEqual(len(self.outcomes()), 3)

    def test_a_run_recorded_before_29_02_replays_only_the_same_assertion(self):
        import shutil
        import tarfile
        import io
        old = self.base / "before 29.02"
        old.mkdir()
        archive = subprocess.run(["git", "-C", HISTORY, "archive", "591c0e2", "src",
                                  "tools"], capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
            bundle.extractall(old, filter="data")
        path = str(self.run_dir())
        before = subprocess.run(
            [sys.executable, "-B", str(old / "tools" / "evidence_store.py"), "record", "29.02",
             path], capture_output=True, text=True, timeout=120,
            env={**self.env, "LEDGISLATE_EVIDENCE_ROOT": str(self.store)})
        self.assertEqual(before.returncode, 0, before.stderr)
        earlier = json.loads(before.stdout)
        shutil.rmtree(old)
        same = self.record(path)
        self.assertTrue(same["replayed"])
        self.assertEqual(same["qualification"], earlier["qualification"])
        changed = self.record(path, "--outcome", "failed")
        self.assertFalse(changed["replayed"])
        self.assertNotEqual(changed["qualification"], earlier["qualification"])
        self.assertEqual(self.outcomes(), sorted([(earlier["qualification"], "passed"),
                                                  (changed["qualification"], "failed")]))

    def test_an_explicit_run_id_is_the_identity(self):
        path = self.run_dir()
        first = self.record(str(path), "--run", "ci-41")
        self.assertEqual(first["run"], "ci-41")
        self.assertTrue(self.record(str(path), "--run", "ci-41")["replayed"])
        # The same run ID with any other assertion is refused, never replayed.
        refused = self.tool("record", "29.02", str(path), "--run", "ci-41", "--outcome",
                            "failed", expect=1)
        self.assertEqual(refused, "")
        (path / "report.json").write_text('{"tests": 5}')
        self.tool("record", "29.02", str(path), "--run", "ci-41", expect=1)
        other = self.record(str(path), "--run", "ci-42", "--outcome", "failed")
        self.assertNotEqual(other["qualification"], first["qualification"])
        self.assertEqual(self.outcomes(), sorted([(first["qualification"], "passed"),
                                                  (other["qualification"], "failed")]))

    def test_an_interrupted_record_retried_with_another_outcome(self):
        path = str(self.run_dir())
        script = (
            "import os, sys\n"
            f"sys.path.insert(0, {str(ROOT / 'tools')!r})\n"
            f"sys.argv = ['evidence_store.py', 'record', '29.02', {path!r}]\n"
            "import evidence_store as tool\n"
            "real = tool.cli\n"
            "def cli(*argv):\n"
            "    if argv[0] == 'close':\n"
            "        os._exit(9)\n"
            "    return real(*argv)\n"
            "tool.cli = cli\n"
            "raise SystemExit(tool.main())\n")
        died = subprocess.run([sys.executable, "-B", "-c", script], capture_output=True,
                              text=True, timeout=120,
                              env={**self.env, "LEDGISLATE_EVIDENCE_ROOT": str(self.store)})
        self.assertEqual(died.returncode, 9, died.stderr)
        # The retry asserts a failure: a new run, never the interrupted pass.
        failed = self.record(path, "--outcome", "failed")
        self.assertEqual((failed["outcome"], failed["replayed"]), ("failed", False))
        # Retrying the original assertion resumes and closes its own run.
        passed = self.record(path)
        self.assertFalse(passed["replayed"])
        self.assertTrue(self.record(path)["replayed"])
        states = sorted((r["outcome"], r["state"]) for r in json.loads(self.tool("show",
                                                                                 "29.02")))
        self.assertEqual(states, [("failed", "abandoned"), ("passed", "abandoned")])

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
