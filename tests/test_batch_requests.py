"""Strict declarative batch requests through `apply`, stdin and the Python API."""

import json
from pathlib import Path
import subprocess
import sys
import os
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from ledgislate.domain.errors import InvalidRequest
from ledgislate.services.batches import parse_request
from test_cli_recording import RecordingFixture

GATES3 = ("review/diff", "test/integration", "test/unit")
Q = "qual_" + "1" * 32


def request(*operations, expected=None, **extra):
    return {"schema": 1, "request_id": "r1", "expected": {Q: 3} if expected is None else expected,
            "operations": list(operations), **extra}


def reset(gates=("unit",), **extra):
    return {"op": "reset", "qualification": Q, "gates": list(gates), "reason": "requalify",
            **extra}


class Parsing(unittest.TestCase):
    def parse(self, value):
        return parse_request(value if isinstance(value, bytes) else json.dumps(value).encode())

    def test_positive_fixtures(self):
        parsed = self.parse(request(reset(expected_epochs={"unit": 0}),
                                    {"op": "record", "qualification": Q, "gate": "unit",
                                     "outcome": "passed", "actor": "réviewer ✓",
                                     "evidence": [{"capture": "cap_" + "2" * 32,
                                                   "kind": "message"}]}))
        self.assertEqual([o.kind for o in parsed.operations], ["reset", "record"])
        self.assertEqual(dict(parsed.operations[1].fields)["actor"], "réviewer ✓")
        # Unicode is kept exactly, not normalized.
        decomposed = self.parse(request(reset(), request_id="café"))
        composed = self.parse(request(reset(), request_id="café"))
        self.assertNotEqual(decomposed.request_id, composed.request_id)

    def test_negative_fixtures(self):
        cases = {
            "duplicate key": b'{"schema":1,"schema":1,"request_id":"r","expected":{},"operations":[]}',
            "not json": b"{schema: 1}",
            "not utf-8": b'{"request_id":"\xff"}',
            "lone surrogate": json.dumps(request(reset(), request_id="\ud800")).encode(),
            "schema 2": json.dumps({**request(reset()), "schema": 2}).encode(),
            "schema missing": json.dumps({k: v for k, v in request(reset()).items()
                                          if k != "schema"}).encode(),
            "unknown top field": json.dumps(request(reset(), state_root="/elsewhere")).encode(),
            "unknown op field": json.dumps(request(reset(select="all"))).encode(),
            "empty operations": json.dumps(request()).encode(),
            "operations missing": json.dumps({k: v for k, v in request(reset()).items()
                                              if k != "operations"}).encode(),
            "wildcard gate": json.dumps(request(reset(gates=("test/*",)))).encode(),
            "all gate": json.dumps(request(reset(gates=("all",)))).encode(),
            "duplicate gate": json.dumps(request(reset(gates=("unit", "unit")))).encode(),
            "empty gates": json.dumps(request(reset(gates=()))).encode(),
            "epoch for another gate": json.dumps(request(reset(
                expected_epochs={"other": 0}))).encode(),
            "unnamed case": json.dumps(request(reset(), expected={})).encode(),
            "unused expected": json.dumps(request(reset(), expected={
                Q: 3, "qual_" + "9" * 32: 1})).encode(),
            "bad revision": json.dumps(request(reset(), expected={Q: "3"})).encode(),
            "bad outcome": json.dumps(request({"op": "record", "qualification": Q,
                                               "gate": "unit", "outcome": "ok"})).encode(),
            "duplicate capture": json.dumps(request({
                "op": "record", "qualification": Q, "gate": "unit", "outcome": "passed",
                "evidence": [{"capture": "cap_" + "2" * 32, "kind": "file"}] * 2})).encode(),
            "unknown op": json.dumps(request({"op": "delete", "qualification": Q})).encode(),
            "blank request id": json.dumps(request(reset(), request_id=" ")).encode(),
        }
        for name, raw in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(InvalidRequest):
                    parse_request(raw)
        with self.assertRaisesRegex(InvalidRequest, "unsupported request schema 2"):
            parse_request(cases["schema 2"])
        with self.assertRaisesRegex(InvalidRequest, "operations is empty"):
            parse_request(cases["empty operations"])


class Applying(RecordingFixture):
    def setUp(self):
        super().setUp()
        for gate in GATES3:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", f"pass-{gate}")
        self.other = self.cli("begin", *self.here(), "--profile", "commit", "--no-select",
                              "--request-id", "second")["result"]["qualification"]

    def revision(self, case):
        return api.Ledger.open(str(self.state)).qualification(case).snapshot().revision

    def write(self, value, name="request.json"):
        path = self.base / name
        path.write_text(json.dumps(value))
        return str(path)

    def test_cross_case_request_preview_apply_and_repeat(self):
        staged = api.Ledger.open(str(self.state)).capture_file(str(self.log))
        evidence = [{"capture": staged.capture, "kind": staged.kind}]
        body = {"schema": 1, "request_id": "bulk-1",
                "expected": {self.case: self.revision(self.case),
                             self.other: self.revision(self.other)},
                "operations": [
                    {"op": "reset", "qualification": self.case, "gates": ["test/unit"],
                     "reason": "runner fixed", "expected_epochs": {"test/unit": 0}},
                    {"op": "record", "qualification": self.case, "gate": "test/unit",
                     "outcome": "passed", "evidence": evidence},
                    {"op": "record", "qualification": self.other, "gate": "test/unit",
                     "outcome": "failed"}]}
        path = self.write(body)
        before = sorted(p.name for p in (self.state / "generations").iterdir())
        preview = self.cli("apply", "--request", path, "--preview")["result"]
        self.assertEqual((preview["applied"], [e["operation"] for e in preview["effects"]]),
                         (False, ["reset", "record", "record"]))
        self.assertEqual(sorted(p.name for p in (self.state / "generations").iterdir()), before)
        applied = self.cli("apply", "--request", path, "--expected-preview",
                           preview["fingerprint"])
        self.assertEqual((applied["result"]["state"], applied["publication"]["state"]),
                         ("published", "published"))
        self.assertEqual(applied["result"]["effects"], preview["effects"])
        again = self.cli("apply", "--request", path)
        self.assertEqual((again["result"]["state"], again["result"]["fingerprint"],
                          again["result"]["effects"]),
                         ("replayed", applied["result"]["fingerprint"],
                          applied["result"]["effects"]))
        # The same request through the Python API is the same operation.
        ledger = api.Ledger.open(str(self.state))
        batch = ledger.batch(request_id="bulk-1", expected=body["expected"])
        batch.reset(qualification=self.case, gates=["test/unit"], reason="runner fixed",
                    expected_epochs={"test/unit": 0})
        batch.record(qualification=self.case, gate="test/unit", outcome="passed",
                     evidence=[staged])
        batch.record(qualification=self.other, gate="test/unit", outcome="failed")
        self.assertEqual(batch.request()["operations"][0], body["operations"][0])
        receipt = batch.apply()
        self.assertEqual((receipt.state, receipt.fingerprint),
                         ("replayed", applied["result"]["fingerprint"]))
        changed = dict(body, operations=body["operations"][:1],
                       expected={self.case: body["expected"][self.case]})
        self.assertEqual(self.cli("apply", "--request", self.write(changed, "changed.json"),
                                  expect=2)["error"]["code"], "conflict")

    def test_failing_operation_publishes_nothing(self):
        body = {"schema": 1, "request_id": "atomic",
                "expected": {self.case: self.revision(self.case)},
                "operations": [
                    {"op": "reset", "qualification": self.case, "gates": ["test/unit"],
                     "reason": "first"},
                    {"op": "record", "qualification": self.case, "gate": "no/such",
                     "outcome": "passed"}]}
        before = self.revision(self.case)
        self.assertEqual(self.cli("apply", "--request", self.write(body), expect=2)
                         ["error"]["code"], "invalid_request")
        self.assertEqual(self.revision(self.case), before)
        stale = dict(body, request_id="stale", expected={self.case: before - 1},
                     operations=body["operations"][:1])
        self.assertEqual(self.cli("apply", "--request", self.write(stale), expect=2)
                         ["error"]["code"], "conflict")

    def test_selectors_resolve_before_application(self):
        self.cli("reset", *self.here(), "--gate", "test/integration", "--reason", "flaky",
                 "--request-id", "r")
        resolved = self.cli("request", "resolve", *self.here(), "--select", "missing",
                            "--reason", "requalify missing", "--request-id", "res-1")["result"]
        self.assertEqual(resolved["matched"], 1)
        operation = resolved["request"]["operations"][0]
        self.assertEqual((operation["gates"], operation["expected_epochs"]),
                         (["test/integration"], {"test/integration": 1}))
        # Resolution wrote nothing; the exact request is applied separately.
        self.assertEqual(self.revision(self.case),
                         resolved["request"]["expected"][self.case])
        applied = self.cli("apply", "--request", self.write(resolved["request"]))["result"]
        self.assertEqual(applied["effects"][0]["facts"], [["test/integration", "1->2"]])
        nothing = self.cli("request", "resolve", *self.here(), "--select", "failed",
                           "--reason", "x", "--request-id", "res-2")["result"]
        self.assertEqual((nothing["matched"], nothing["request"]["operations"]), (0, []))
        self.assertEqual(self.cli("apply", "--request", self.write(nothing["request"]),
                                  expect=2)["error"]["code"], "invalid_request")

    def test_standard_input_transport(self):
        body = {"schema": 1, "request_id": "stdin-1",
                "expected": {self.case: self.revision(self.case)},
                "operations": [{"op": "reset", "qualification": self.case,
                                "gates": ["review/diff"], "reason": "re-review"}]}
        environment = {k: v for k, v in os.environ.items() if k != "LEDGISLATE_STATE_ROOT"}
        environment["PYTHONPATH"] = str(ROOT / "src")
        result = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "apply", "--request", "-",
             "--state-root", str(self.state), "--json"], input=json.dumps(body).encode(),
            capture_output=True, timeout=60, env=environment, cwd=self.base)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["result"]["state"], "published")


if __name__ == "__main__":
    unittest.main()
