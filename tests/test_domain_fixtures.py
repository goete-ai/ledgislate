"""Production domain evaluation of the independent I01--I40 fixture tables.

The fixture adapter admits synthetic inventories using the delivered selector
model. It supplies projections to the production domain; it is not a production
selector, filesystem capture, Git integration test, or canonical encoding test.
Expected states come only from the separately authored JSON fixture tables.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from ledgislate.domain.contracts import (
    Candidate,
    Gate,
    Projection,
    Qualification,
    Result,
    Selection,
    evaluate,
)
from spec.reference_model import set_matches


CASES = json.loads(
    (ROOT / "spec/invalidation-cases.json").read_text(encoding="utf-8")
)["cases"]

# This explicit mapping detects removal, renumbering, or reassignment of a
# delivered case. New cases must receive new IDs rather than reusing these IDs.
DELIVERED_CASES = (
    ("I01", "No semantic change"),
    ("I02", "Integration-only edit retains unit"),
    ("I03", "Unit-only edit retains integration"),
    ("I04", "Shared source edit invalidates both"),
    ("I05", "Shared fixtures invalidate both"),
    ("I06", "Lockfile invalidates both"),
    ("I07", "Explicit irrelevant documentation does not affect test inputs"),
    ("I08", "Unknown root config is not ignored"),
    ("I09", "New integration file changes population"),
    ("I10", "Deleted integration file changes population"),
    ("I11", "Cross-directory byte-equal rename affects both sets"),
    ("I12", "Within-integration rename preserves unit"),
    ("I13", "Executable mode matters"),
    ("I14", "Type and link target matter"),
    ("I15", "New shared runner matches formerly empty population"),
    ("I16", "Global materialization inputs invalidate all"),
    ("I17", "Incomplete inventories are not unchanged"),
    ("I18", "Declared runtime change invalidates both"),
    ("I19", "Missing material context is unknown"),
    ("I20", "Rule contract change invalidates only corresponding gate"),
    ("I21", "Pre-reset unit result cannot clear new epoch"),
    ("I22", "Cleared selection is missing, not reused"),
    ("I23", "All old results fail after all-gate epoch reset"),
    ("I24", "Selected failure never falls back to old pass"),
    ("I25", "Unavailable required evidence cannot clear gate"),
    ("I26", "Exact content return has equal projection without other barriers"),
    ("I27", "Exact content equality cannot defeat reset"),
    ("I28", "New nested integration dotfile is included"),
    ("I29", "Similar sibling directory is unknown, not integration"),
    ("I30", "New root-level source member is included"),
    ("I31", "Explicit excluded and classified data can be irrelevant"),
    ("I32", "Global sets survive narrow local gate inputs"),
    ("I33", "Whole-candidate review does not swallow unknown classification"),
    ("I34", "Consumed result reset stales package but not unit"),
    (
        "I35",
        "Readiness-only prerequisite blocks use without changing unit applicability",
    ),
    (
        "I36",
        "Replacement prerequisite identity stales dependent even with identical bytes",
    ),
    ("I37", "Deleting a global file invalidates all"),
    ("I38", "Interrupted result is not a pass"),
    ("I39", "Irrelevant classification does not suppress a relevant match"),
    ("I40", "Documentation classification preserves tests but not full review"),
)


def _symbol(value: object) -> str:
    """Encode synthetic fixture values, not Ledgislate's future wire format."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def admit_fixture(case: dict) -> Qualification:
    """Translate fixture inputs only; never inspect expected states/readiness."""
    policy = case["policy"]
    input_sets = policy["sets"]
    before, after = case["before"], case["after"]
    changed = {
        path for path in before.keys() | after.keys()
        if before.get(path) != after.get(path)
    }
    classified = tuple(input_sets.values()) + tuple(policy.get("irrelevant", ()))
    unknown = tuple(sorted(
        path for path in changed
        if not any(set_matches(definition, path) for definition in classified)
    ))

    def projection(gate: dict, inventory: dict, context: dict) -> Projection:
        names = set(gate.get("sets", ())) | set(policy.get("global_sets", ()))
        if names - input_sets.keys():
            raise ValueError("Fixture names an unknown input set")
        entries = [
            ("path:" + path, _symbol(value))
            for path, value in inventory.items()
            if gate["mode"] == "candidate"
            or any(set_matches(input_sets[name], path) for name in names)
        ]
        context_keys = gate.get("context_keys", ())
        entries.extend(
            ("context:" + key, _symbol(context[key]))
            for key in context_keys if key in context
        )
        return Projection(
            entries=tuple(sorted(entries)),
            complete=all(key in context for key in context_keys),
        )

    gates, results, unavailable = [], [], []
    original_candidate = case["id"] + ":original-candidate"
    for gate_id, definition in case["gates"].items():
        selected = definition.get("selected")
        consumes = tuple(
            Selection(edge["gate"], edge["result_id"], edge["epoch"])
            for edge in definition.get("consumes", ())
        )
        gates.append(Gate(
            id=gate_id,
            epoch=definition["epoch"],
            projection=projection(definition, after, case.get("after_context", {})),
            required=definition.get("required", True),
            contract=definition.get("contract", "v1"),
            selected=None if selected is None else selected["id"],
            requires=tuple(definition.get("requires", ())),
            consumes=tuple(edge.gate_id for edge in consumes),
            after=tuple(definition.get("after", ())),
        ))
        if selected is not None:
            results.append(Result(
                id=selected["id"],
                gate_id=gate_id,
                candidate_id=original_candidate,
                epoch=selected["epoch"],
                outcome=selected["outcome"],
                projection=projection(
                    definition, before, case.get("before_context", {}),
                ),
                contract=selected.get("contract", "v1"),
                origin="assertion",
                consumed=consumes,
            ))
            if not selected.get("evidence_available", True):
                unavailable.append(selected["id"])

    # Even unchanged bytes have a distinct current occurrence. Equivalence must
    # preserve each original result's candidate identity instead of relabeling it.
    return Qualification(
        id=case["id"] + ":qualification",
        candidate=Candidate(
            id=case["id"] + ":current-candidate",
            content_id=hashlib.sha256(_symbol(after).encode("utf-8")).hexdigest(),
            complete=case.get("complete", True),
            unknown_inputs=unknown,
        ),
        policy_id="fixture-policy",
        gates=tuple(gates),
        results=tuple(results),
        unavailable=tuple(unavailable),
    )


class FixtureVocabulary(unittest.TestCase):
    def test_delivered_ids_and_meanings_remain_stable(self):
        self.assertEqual(
            tuple((case["id"], case["summary"]) for case in CASES),
            DELIVERED_CASES,
        )

    def test_admission_does_not_consume_expected_outputs(self):
        inputs = copy.deepcopy(CASES[1])
        inputs.pop("expected_states")
        inputs.pop("expected_ready", None)
        evaluation = evaluate(admit_fixture(inputs))
        self.assertEqual(
            {gate.gate_id: gate.state for gate in evaluation.gates},
            {"test/unit": "current", "test/integration": "stale"},
        )

    def test_current_clearance_keeps_original_candidate_provenance(self):
        qualification = admit_fixture(CASES[0])
        self.assertTrue(evaluate(qualification).ready)
        self.assertEqual(
            {result.candidate_id for result in qualification.results},
            {"I01:original-candidate"},
        )
        self.assertEqual(qualification.candidate.id, "I01:current-candidate")

    def test_current_clearance_is_separate_from_recorded_success(self):
        qualification = admit_fixture(CASES[1])
        evaluation = evaluate(qualification)
        integration = next(
            gate for gate in evaluation.gates if gate.gate_id == "test/integration"
        )
        self.assertEqual(integration.outcome, "passed")
        self.assertEqual(integration.applicability, "stale")
        self.assertFalse(integration.ready)


class ProductionInvalidationCases(unittest.TestCase):
    """All independent delivered expected outcomes exercised against src/."""


for _case in CASES:
    def test(self, case=_case):
        fixture_before = copy.deepcopy(case)
        qualification = admit_fixture(case)
        snapshot = copy.deepcopy(qualification)
        actual = evaluate(qualification)
        self.assertEqual(
            {gate.gate_id: gate.state for gate in actual.gates},
            case["expected_states"],
            case["summary"],
        )
        expected_ready = case.get("expected_ready", {
            gate_id: state == "current"
            for gate_id, state in case["expected_states"].items()
        })
        self.assertEqual(
            {gate.gate_id: gate.ready for gate in actual.gates}, expected_ready,
        )
        self.assertEqual(actual.ready, all(
            expected_ready[gate_id]
            for gate_id, gate in case["gates"].items()
            if gate.get("required", True)
        ))
        self.assertEqual(qualification, snapshot, "Domain evaluation mutated inputs")
        self.assertEqual(case, fixture_before, "Fixture admission mutated inputs")

    test.__doc__ = _case["summary"]
    setattr(ProductionInvalidationCases, "test_" + _case["id"], test)


if __name__ == "__main__":
    unittest.main()
