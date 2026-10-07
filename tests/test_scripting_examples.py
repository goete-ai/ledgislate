"""Strict validation of the executable example request subset.

These are specification fixtures. Installed executions of the exact copied
examples, including their state and provenance guarantees, live in
``test_scripting_installed.py`` and ``scripting_examples_worker.py``.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from spec.request_validation import validate

QUALIFICATION = "qual_" + "1" * 32
CANDIDATE = "cand_" + "3" * 32
DIGEST = "sha256:" + "4" * 64


def import_request():
    """A public schema-1 request, independent of example implementation code."""
    return {
        "schema": 1,
        "request_id": "import-fixture-1",
        "expected": {QUALIFICATION: {
            "candidate_id": CANDIDATE,
            "candidate_epoch": 0,
            "policy_revision": "policy-example-1",
            "policy_epoch": 0,
            "population_revision": DIGEST,
            "gates": {"test/unit": {"epoch": 1, "revision": DIGEST}},
        }},
        "operations": [{
            "op": "record",
            "qualification": QUALIFICATION,
            "gate": "test/unit",
            "outcome": "passed",
            "actor": "example-import",
            "evidence": [
                {"file": "/tmp/ledgislate-example/report.log"},
                {"message": "External ticket: synthetic-ticket-unit; synthetic assertion."},
            ],
            "import": {"run": "synthetic-run-1", "epoch": 1,
                       "candidate": CANDIDATE},
        }],
    }


class RequestValidation(unittest.TestCase):
    def setUp(self):
        self.request = json.loads((ROOT / "examples/reset-request.json").read_text())

    def test_delivered_request(self):
        validate(self.request)

    def test_import_request_uses_executable_protocol(self):
        validate(import_request())

    def test_validation_does_not_mutate_inputs(self):
        for request in (self.request, import_request()):
            before = copy.deepcopy(request)
            validate(request)
            self.assertEqual(request, before)

    def test_schema_boolean_rejected(self):
        self.request["schema"] = True
        with self.assertRaises(ValueError):
            validate(self.request)

    def test_unknown_root_field(self):
        self.request["force"] = True
        with self.assertRaises(ValueError):
            validate(self.request)

    def test_empty_operation_list(self):
        self.request["operations"] = []
        with self.assertRaises(ValueError):
            validate(self.request)

    def test_unbound_qualification(self):
        self.request["operations"][0]["qualification"] = "qual_" + "2" * 32
        with self.assertRaises(ValueError):
            validate(self.request)

    def test_nonstring_qualification(self):
        self.request["operations"][0]["qualification"] = []
        with self.assertRaises(ValueError):
            validate(self.request)

    def test_unused_expected_qualification(self):
        self.request["expected"]["qual_" + "2" * 32] = 0
        with self.assertRaises(ValueError):
            validate(self.request)

    def test_blank_request_id(self):
        self.request["request_id"] = " "
        with self.assertRaises(ValueError):
            validate(self.request)

    def test_epoch_target_mismatch(self):
        self.request["operations"][0]["expected_epochs"]["test/unit"] = 1
        with self.assertRaises(ValueError):
            validate(self.request)

    def test_epoch_boolean_rejected(self):
        self.request["operations"][0]["expected_epochs"]["test/integration"] = True
        with self.assertRaises(ValueError):
            validate(self.request)

    def test_duplicate_target_rejected(self):
        self.request["operations"][0]["gates"] *= 2
        with self.assertRaises(ValueError):
            validate(self.request)

    def test_unknown_operation_rejected(self):
        self.request["operations"][0]["op"] = "invented"
        with self.assertRaises(ValueError):
            validate(self.request)

    def test_provenance_upgrade_rejected(self):
        request = import_request()
        request["operations"][0]["provenance"] = "captured_execution"
        with self.assertRaises(ValueError):
            validate(request)

    def test_report_relabel_rejected(self):
        request = import_request()
        request["operations"][0]["import"]["candidate"] = "cand_" + "9" * 32
        with self.assertRaises(ValueError):
            validate(request)

    def test_import_candidate_must_be_known(self):
        request = import_request()
        del request["operations"][0]["import"]["candidate"]
        with self.assertRaises(ValueError):
            validate(request)

    def test_import_epoch_matches_granular_binding(self):
        request = import_request()
        request["operations"][0]["import"]["epoch"] = 0
        with self.assertRaises(ValueError):
            validate(request)

    def test_empty_evidence_rejected(self):
        request = import_request()
        request["operations"][0]["evidence"] = []
        with self.assertRaises(ValueError):
            validate(request)

    def test_import_run_and_epoch_are_not_inferred(self):
        for field, value in (("run", " "), ("epoch", True), ("epoch", -1)):
            with self.subTest(field=field, value=value):
                request = import_request()
                request["operations"][0]["import"][field] = value
                with self.assertRaises(ValueError):
                    validate(request)

    def test_granular_epoch_boolean_rejected(self):
        request = import_request()
        request["expected"][QUALIFICATION]["gates"]["test/unit"]["epoch"] = True
        with self.assertRaises(ValueError):
            validate(request)

    def test_unknown_evidence_fields_rejected(self):
        request = import_request()
        request["operations"][0]["evidence"][0]["kind"] = "execution"
        with self.assertRaises(ValueError):
            validate(request)


if __name__ == "__main__":
    unittest.main()
