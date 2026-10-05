"""Executable required-ownership checks and retained copied-input controls."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from tools.architecture.requirements import check_requirements


ROOT = Path(__file__).resolve().parents[1]


class RequirementOwnership(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ledgislate-requirements-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "source"
        self.root.mkdir()
        (self.root / "spec").mkdir()
        shutil.copy2(ROOT / "TASKS.md", self.root / "TASKS.md")
        shutil.copy2(ROOT / "spec/requirements.json", self.root / "spec/requirements.json")
        for directory in ("doc", "tests"):
            shutil.copytree(ROOT / directory, self.root / directory,
                            ignore=shutil.ignore_patterns("__pycache__"))
        artifacts = os.environ.get("LEDGISLATE_CHECK_ARTIFACTS")
        self.outputs = (Path(artifacts) if artifacts else Path(self.temporary.name) / "artifacts") / self.id()
        self.outputs.mkdir(parents=True)

    def reject(self, mutate, diagnostic, *, name="mutation", changed="spec/requirements.json"):
        """Actually change a copied crosswalk and retain both inputs and rejection."""
        output = self.outputs / name
        output.mkdir()
        baseline = check_requirements(self.root)
        before = (self.root / changed).read_bytes()
        data = json.loads((self.root / "spec/requirements.json").read_text(encoding="utf-8"))
        mutate(data)
        (self.root / "spec/requirements.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                                                           encoding="utf-8")
        after = (self.root / changed).read_bytes()
        (output / "before.input").write_bytes(before)
        (output / "after.input").write_bytes(after)
        observation = {
            "call": "tools.architecture.requirements.check_requirements(root)",
            "root": str(self.root), "changed_path": changed,
            "before_sha256": hashlib.sha256(before).hexdigest(),
            "after_sha256": hashlib.sha256(after).hexdigest(),
            "baseline": baseline, "expected_diagnostic": diagnostic,
        }
        try:
            actual = check_requirements(self.root)
        except ValueError as error:
            observation.update(outcome="rejected", error=str(error))
        else:
            observation.update(outcome="accepted", report=actual)
        (output / "observation.json").write_text(json.dumps(observation, indent=2) + "\n", encoding="utf-8")
        self.assertEqual(observation["outcome"], "rejected", observation)
        self.assertRegex(observation["error"], diagnostic)

    def test_all_required_capabilities_have_explicit_owners_and_scoped_tests(self):
        report = check_requirements(self.root)
        self.assertTrue(report["ok"])
        self.assertEqual(report["required_ids"], [f"R{number:02}" for number in range(1, 37)])
        self.assertEqual(report["requirements"], 36)
        self.assertEqual(report["production_status"], "pending")
        self.assertEqual(report["first_class_capabilities"], {
            "reset": ["R10", "R11"], "selective_invalidation": ["R12", "R13", "R14"],
            "bulk_scripting": ["R18", "R19"],
            "evidence_lifecycle": ["R07", "R08", "R27", "R28", "R36"],
        })
        self.assertIn("G09.1", report["verification_tasks"])
        self.assertIn("G16.1", report["verification_tasks"])
        self.assertIn("20.01", report["verification_tasks"])
        self.assertGreater(len(report["test_references"]), 10)
        json.dumps(report)

    def test_missing_implementation_owner_is_rejected(self):
        self.reject(lambda data: data["requirements"][9].update(implementation_tasks=[]),
                    "R10/implementation_tasks: expected a nonempty list")

    def test_missing_verification_owner_is_rejected(self):
        self.reject(lambda data: data["requirements"][18].update(verification_tasks=[]),
                    "R19/verification_tasks: expected a nonempty list")

    def test_blank_verification_obligation_is_rejected(self):
        self.reject(lambda data: data["requirements"][26].update(planned_verification=" "),
                    "R27/planned_verification: expected nonblank")

    def test_deleted_required_capability_is_rejected(self):
        self.reject(lambda data: data["requirements"].pop(11), "Requirement identity/order mismatch")

    def test_stable_required_capability_cannot_be_renamed_away(self):
        self.reject(lambda data: data["requirements"][11].update(requirement="Optional future improvements"),
                    "R12: stable required capability definition changed")

    def test_required_bulk_scripting_cannot_be_marked_optional(self):
        self.reject(lambda data: data["requirements"][18].update(required=False),
                    "R19: required capability cannot be optional")

    def test_unknown_implementation_owner_is_rejected(self):
        self.reject(lambda data: data["requirements"][0].update(implementation_tasks=["99.99"]),
                    "R01/implementation_tasks: unknown task 99.99")

    def test_unknown_verification_owner_is_rejected(self):
        self.reject(lambda data: data["requirements"][0].update(verification_tasks=["G99.1"]),
                    "R01/verification_tasks: unknown task G99.1")

    def test_sequence_gate_cannot_replace_concrete_implementation_owner(self):
        self.reject(lambda data: data["requirements"][0].update(implementation_tasks=["G01.1"]),
                    "implementation owner must be a concrete task")

    def test_replaced_requirement_id_is_rejected(self):
        self.reject(lambda data: data["requirements"][0].update(id="R99"), "Requirement identity/order mismatch")

    def test_duplicate_requirement_id_is_rejected(self):
        self.reject(lambda data: data["requirements"][1].update(id="R01"), "Requirement identity/order mismatch")

    def test_markdown_owner_drift_is_rejected(self):
        def mutate(data):
            path = self.root / "doc/requirements.md"
            text = path.read_text(encoding="utf-8")
            old = "| R01 | Readable catalogue and native implementation tracker | 01.01, 01.02, 01.05 |"
            self.assertIn(old, text)
            path.write_text(text.replace(old, old.replace("01.01, 01.02, 01.05", "None"), 1), encoding="utf-8")
        self.reject(mutate, "Requirement document drift at row 1: expected R01", changed="doc/requirements.md")

    def test_markdown_verification_drift_is_rejected(self):
        self.reject(lambda data: data["requirements"][0].update(planned_verification="A different obligation"),
                    "Requirement document drift at row 1: expected R01")

    def test_future_test_filename_cannot_masquerade_as_delivered_reference(self):
        self.reject(lambda data: data["requirements"][0].update(test_references=[{
            "id": "tests/test_future_parser.py::Parser.test_parse", "scope": "Not delivered"}]),
            "missing or escaping file tests/test_future_parser.py")

    def test_unknown_delivered_test_method_is_rejected(self):
        self.reject(lambda data: data["requirements"][0].update(test_references=[{
            "id": "tests/test_bootstrap.py::Bootstrap.test_not_present", "scope": "Not delivered"}]),
            "unresolved or ambiguous delivered test")

    def test_missing_scope_for_delivered_test_is_rejected(self):
        self.reject(lambda data: data["requirements"][2]["test_references"][0].update(scope=""),
                    "R03/test_references/scope: expected nonblank")

    def test_missing_design_document_is_rejected(self):
        self.reject(lambda data: data["requirements"][0].update(documents=["missing-design.md"]),
                    "missing or escaping file doc/missing-design.md")

    def test_escaping_design_document_is_rejected(self):
        self.reject(lambda data: data["requirements"][0].update(documents=["../README.md"]),
                    "unsafe relative path")

    def test_scoped_test_reference_cannot_claim_complete_product(self):
        self.reject(lambda data: data["requirements"][17].update(production_status="complete"),
                    "full-product implementation must remain pending")

    def test_unknown_schema_is_rejected(self):
        self.reject(lambda data: data.update(schema=99), "unsupported schema")

    def test_unknown_requirement_field_is_rejected(self):
        self.reject(lambda data: data["requirements"][0].update(optional=True), "missing or unknown requirement fields")

    def test_checker_does_not_consult_or_write_native_task_state(self):
        # TASKS.md supplies structural definitions. Deliberately invalid state
        # proves this checker neither reads a competing status nor repairs it.
        state = self.root / "task-state.json"
        state.write_bytes(b"not JSON and not tracker state\n")
        before = {path.name: path.read_bytes() for path in (state, self.root / "TASKS.md")}
        self.assertTrue(check_requirements(self.root)["ok"])
        self.assertEqual(before, {name: (self.root / name).read_bytes() for name in before})

    def test_resolving_delivered_references_does_not_execute_test_source(self):
        path = self.root / "tests/test_bootstrap.py"
        with path.open("a", encoding="utf-8") as stream:
            stream.write("\nraise RuntimeError('static test-reference inspection executed source')\n")
        self.assertTrue(check_requirements(self.root)["ok"])
