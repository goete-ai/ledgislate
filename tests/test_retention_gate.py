"""G16.1: staged retention and safe evidence reclamation, through the public boundary.

One repository, real Git, a wrapped commit and real processes. A finalized
case holds a JUnit report and a review message (both carrying a secret
canary), a pinned integration log and older log captures whose bytes a
younger open case shares. A three-stage policy (lossless pack, declared lossy
derivatives, payload deletion) is driven only through `maintenance plan
--at` with an injected clock:

1. before the first stage nothing is due;
2. lossless stage: packing is killed after its locators are published and an
   exact retry recovers it; originals stay exact and every case stays ready;
3. lossy stage: the due derivative is listed, never made implicitly; it is
   then derived explicitly;
4. deletion stage: deletion is killed after its tombstones and an exact retry
   finishes it. The report becomes derivative-only, the message is deleted
   and its canary is gone from every file and pack member, while the pinned
   log and the shared blob held by the open case survive;
5. availability, historical clearance and present reuse eligibility stay
   distinct: history is unchanged, the derivative never counts as original,
   and only gates whose original evidence remains are currently clear;
6. releasing the pin lets the last stage proceed; the root stays reachable.

Members' focused modules (16.01-16.06) run beside this one.
"""

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.identity import parse_id
from ledgislate.domain.retention import DAY
from ledgislate.storage.evidence import read_capture_metadata
from ledgislate.storage.inspection import inspect
from ledgislate.storage.references import require
from ledgislate.storage.representations import read_object, representation
from ledgislate.storage.snapshots import snapshot
from ledgislate.wiring import main
from test_git_commit_wrapper import RUNTIME
from test_retention_holds import HoldsFixture

CANARY = "CANARY-g161-4c1d-never-retain"
STAGES = """
[retention]
clock = "utc"
[[retention.stages]]
after_days = 7
operation = "lossless-pack"
[[retention.stages]]
after_days = 30
operation = "retain-declared-derivatives"
[[retention.stages]]
after_days = 180
operation = "delete-payloads"
"""
REPORT = ("<testsuite name='unit' tests='2' failures='0' errors='0' skipped='0'>"
          "<testcase classname='app' name='ok'/>"
          f"<testcase classname='app' name='{CANARY}'/></testsuite>").encode()


def killed_at(module, function):
    """A CLI process that dies abruptly the first time `module.function` runs."""
    return ("import os, sys\n"
            f"import {module} as target\n"
            "def die(*args, **kwargs):\n"
            "    os._exit(9)\n"
            f"target.{function} = die\n"
            "from ledgislate.wiring import main\n"
            "sys.exit(main(sys.argv[1:]))\n")


class RetentionSequence(HoldsFixture):
    def setUp(self):
        super().setUp()
        config = self.state / "ledgislate.toml"
        config.write_text(config.read_text().split("[retention]")[0] + STAGES)

    # --- helpers -------------------------------------------------------------

    def gate_capture(self, case, gate):
        stored = self.stored_case(case)
        selected = {g.id: g.selected for g in stored.qualification.gates}[gate]
        return next(r for r in stored.evidence if r.result_id == selected).evidence[0].capture

    def availability(self, capture):
        ledger, root = self.ledger()
        return inspect(root, parse_id(capture, "capture")).availability

    def object_of(self, capture):
        ledger, root = self.ledger()
        return read_capture_metadata(root, parse_id(capture, "capture")).object

    def plan(self, days):
        plan = self.cli("maintenance", "plan", "--at", str(self.finalized_at + days * DAY)
                        )["result"]
        path = self.base / f"plan-{days}.json"
        path.write_text(json.dumps(plan))
        return plan, path

    def apply(self, path):
        return self.cli("maintenance", "apply", "--plan", str(path))["result"]

    def killed_apply(self, path, module, function):
        completed = subprocess.run(
            [sys.executable, "-B", "-c", killed_at(module, function), "maintenance", "apply",
             "--plan", str(path), "--state-root", str(self.state), "--json"],
            capture_output=True, text=True, timeout=120, env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(completed.returncode, 9, (completed.stdout, completed.stderr))
        self.assertEqual(len(list((self.state / "maintenance").iterdir())), 1)  # The intent.

    def readiness(self, case):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            status = main(["check", "--qualification", case, "--state-root", str(self.state),
                           "--json"])
        envelope = json.loads(out.getvalue())
        self.assertIn(status, (0, 1), envelope)  # Ready, or not ready yet.
        rows = envelope["result"]["gates"]
        return {row["gate"]: row["ready"] for row in rows}

    def reachable(self):
        ledger, root = self.ledger()
        self.assertEqual(snapshot(root).problems, ())

    def assert_canary_absent(self):
        needle = CANARY.encode()
        for path in self.state.rglob("*"):
            if not path.is_file():
                continue
            data = path.read_bytes()
            self.assertNotIn(needle, data, str(path))
            if path.suffix == ".pack":
                rest = data
                while rest:
                    try:
                        inflater = zlib.decompressobj()
                        self.assertNotIn(needle, inflater.decompress(rest), str(path))
                        rest = inflater.unused_data
                    except zlib.error:
                        break

    # --- the sequence ----------------------------------------------------------

    def test_every_stage_with_holds_shared_blobs_and_crash_recovery(self):
        # A finalized case: report, canary message and a pinned integration log,
        # beside older captures of the shared log bytes.
        report, integration = self.base / "junit.xml", self.base / "integration.log"
        report.write_bytes(REPORT)
        integration.write_text("integration: 4 passed, kept for audit\n")
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(report),
                 "--request-id", "unit-report")
        self.cli("done", *self.here(), "--gate", "test/integration", "--file", str(integration),
                 "--request-id", "integration-log")
        self.cli("done", *self.here(), "--gate", "review/diff", "--message",
                 "reviewed; token " + CANARY, "--request-id", "review")
        first = self.case
        self.assertEqual(self.wrapper("-m", "first")[0]["result"]["ledger_outcome"],
                         "finalized")
        self.finalized_at = int(dict(self.stored().actions[0].receipt)["finalized_at"])
        unit, review, audit = (self.gate_capture(first, g)
                               for g in ("test/unit", "review/diff", "test/integration"))
        shared = sorted(self.captures_of(first) - {unit, review, audit})
        self.assertTrue(shared)  # The fixture's earlier log captures.
        self.assertEqual({self.object_of(c) for c in shared},
                         {self.object_of(shared[0])})
        self.cli("retention", "pin", "--capture", audit, "--reason", "audit hold")
        history = self.stored_case(first)
        # A younger open case records the very same log bytes.
        (self.repo_path / "src/app.py").write_text("second change\n")
        self.git(self.repo_path, "add", "src/app.py")
        second = self.cli("begin", *self.here(), "--profile", "commit",
                          "--request-id", "begin-2")["result"]["qualification"]
        self.case = second
        for gate in ("test/unit", "test/integration", "review/diff"):
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", "second-" + gate)
        self.assertTrue(all(self.readiness(second).values()))

        # 1. Before the first stage nothing is due.
        early, _ = self.plan(1)
        self.assertEqual((early["delete"], early["pack"], early["derive"]), ([], [], []))

        # 2. Lossless stage, killed after locators are published, then retried.
        lossless, path = self.plan(10)
        originals = {c: self.object_of(c) for c in (unit, review, audit)}
        self.assertTrue({str(o) for o in originals.values()} <= set(lossless["pack"]))
        self.assertEqual(lossless["delete"], [])
        before = {c: read_object(self.ledger()[1], o) for c, o in originals.items()}
        self.killed_apply(path, "ledgislate.storage.representations", "_remove_loose")
        ledger, root = self.ledger()
        for capture, digest in originals.items():
            self.assertEqual(read_object(root, digest), before[capture])  # Never lost.
        packed = self.apply(path)
        self.assertEqual(len(packed["recovered_packs"]["finished"]), 1)
        self.assertTrue({str(o) for o in originals.values()} <= set(packed["packed"]))
        for capture, digest in originals.items():
            self.assertEqual(representation(root, digest), "packed")
            self.assertEqual(read_object(root, digest), before[capture])
            self.assertEqual(self.availability(capture), "owned_original")
        self.assertTrue(all(self.readiness(first).values()))
        self.assertTrue(all(self.readiness(second).values()))
        self.reachable()

        # 3. Lossy stage: listed, never applied implicitly; then derived explicitly.
        lossy, path = self.plan(40)
        self.assertIn(str(originals[unit]), lossy["derive"])
        self.assertEqual(lossy["delete"], [])
        self.assertEqual(self.apply(path)["derive_explicitly"], lossy["derive"])
        self.assertFalse((self.state / "derivations").exists())
        derived = self.cli("retention", "derive", "--capture", unit, "--transformation",
                           "junit-summary.v1", "--request-id", "summary")["result"]
        self.assertEqual(derived["document"]["facts"]["tests"], 2)
        self.assertNotIn(CANARY, json.dumps(derived["document"]))

        # 4. Deletion stage, killed after its tombstones, then retried exactly.
        deletion, path = self.plan(200)
        self.assertTrue({unit, review} <= set(deletion["delete"]))
        self.assertNotIn(audit, deletion["delete"])  # Pinned.
        self.assertFalse(set(shared) & set(deletion["delete"]))  # Held by the open case.
        self.killed_apply(path, "ledgislate.storage.deletion", "sync_directory")
        self.assertEqual(self.availability(review), "deleted_by_policy")
        applied = self.apply(path)
        self.assertEqual(applied["publication"]["state"], "published")
        self.assertEqual(sorted(applied["deleted"]), sorted(deletion["delete"]))
        self.assertEqual(self.apply(path)["publication"]["state"], "replayed")
        self.assertFalse((self.state / "maintenance").exists()
                         and any((self.state / "maintenance").iterdir()))
        self.assert_canary_absent()

        # 5. Availability, historical clearance and present reuse stay distinct.
        self.assertEqual(self.availability(unit), "derivative_only")
        self.assertEqual(self.availability(review), "deleted_by_policy")
        self.assertEqual(self.availability(audit), "owned_original")
        for capture in shared:
            self.assertEqual(self.availability(capture), "owned_original")
        self.assertEqual(self.availability(derived["derivative"]), "owned_original")
        self.assertEqual(ledger.evidence_status(root, (derived["derivative"],)),
                         {derived["derivative"]: "derivative"})
        with self.assertRaisesRegex(InvalidRequest, "cannot substitute for original"):
            require(root, parse_id(derived["derivative"], "capture"), verified=True)
        after = self.stored_case(first)  # Historical clearance is untouched.
        self.assertEqual((after.state, after.qualification.results, after.evidence,
                          after.actions), (history.state, history.qualification.results,
                                           history.evidence, history.actions))
        ready = self.readiness(first)  # Present eligibility follows retained originals.
        self.assertEqual(ready, {"test/unit": False, "review/diff": False,
                                 "test/integration": True})
        self.assertTrue(all(self.readiness(second).values()))
        self.assertEqual(self.plan(200)[0]["delete"], [])
        self.reachable()

        # 6. Releasing the pin lets the deletion stage reach the audit log.
        self.cli("retention", "unpin", "--capture", audit)
        last, path = self.plan(200)
        self.assertEqual(last["delete"], [audit])
        self.apply(path)
        self.assertEqual(self.availability(audit), "deleted_by_policy")
        self.assertEqual(self.readiness(first)["test/integration"], False)
        for capture in shared:
            self.assertEqual(self.availability(capture), "owned_original")
        self.assertTrue(all(self.readiness(second).values()))
        self.reachable()


if __name__ == "__main__":
    unittest.main()
