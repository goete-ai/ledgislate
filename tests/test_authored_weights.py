"""Authored weights are validated estimates and never result-contract revisions."""

from dataclasses import FrozenInstanceError, replace
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.catalogue import (AuthoredWeight, CatalogueError, parse_catalogue,
                                         replace_definition)
from ledgislate.domain.codec import decode, encode
from ledgislate.domain.contracts import (Candidate, Gate, Projection, Qualification, Result,
                                         evaluate, record, reset)
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.policy import compare_policies
from ledgislate.services.authoring import Change, propose_changes, propose_import
from ledgislate.services.policy import capture_policy, create_qualification, propose_refresh


def gate(identity="unit", **metadata):
    return (f"- [ ] **{identity} — Check {identity}**\n\n"
            f"<!-- gate: {json.dumps({'id': identity, **metadata})} -->\n\n"
            f"Run the full {identity} obligation.\n\n").encode("utf-8")


def source(**metadata):
    return gate(**metadata) + (
        b"## Profile commit \xe2\x80\x94 Qualify commit\n\n"
        b'<!-- profile: {"id":"commit","action":"git.commit","gates":["unit"]} -->\n')


def passed(catalogue):
    projection = Projection((("source", "same-bytes"),))
    value = create_qualification(Qualification(
        "qualification", Candidate("candidate", "content"), "unfrozen",
        (Gate("unit", 4, projection),)), catalogue, "commit")
    return record(value, Result("result:unit", "unit", "candidate", 4, "passed",
                                projection, contract=value.policy.gates[0].contract))


class AuthoredGrammar(unittest.TestCase):
    def test_absence_differs_from_explicit_zero_and_defaults_to_fallback(self):
        self.assertIsNone(parse_catalogue(source()).gates[0].weight)
        self.assertEqual(parse_catalogue(source(weight={"duration_ms": 0})).gates[0].weight,
                         AuthoredWeight(0, "fallback"))

    def test_modes_retain_exact_integer_estimate_in_immutable_value(self):
        for mode in ("fallback", "override"):
            with self.subTest(mode=mode):
                authored = parse_catalogue(source(
                    weight={"duration_ms": 12345, "mode": mode})).gates[0].weight
                self.assertEqual((authored.duration_ms, authored.mode), (12345, mode))
                with self.assertRaises(FrozenInstanceError):
                    authored.duration_ms = 1

    def test_malformed_authored_weights_reject_at_metadata_location(self):
        cases = (
            None, True, 0, "1s", [], {},
            {"duration_ms": -1}, {"duration_ms": True}, {"duration_ms": 1.25},
            {"duration_ms": "1000"}, {"duration_ms": None},
            {"duration_ms": 1, "mode": None}, {"duration_ms": 1, "mode": False},
            {"duration_ms": 1, "mode": []}, {"duration_ms": 1, "mode": "measured"},
            {"duration_ms": 1, "source": "measured"},
            {"duration_ms": 1, "run_ids": ["run:asserted"]},
            {"duration_ms": 1, "unexpected": "field"},
        )
        for weight in cases:
            with self.subTest(weight=weight):
                authored = source(weight=weight)
                with self.assertRaises(CatalogueError) as caught:
                    parse_catalogue(authored)
                self.assertEqual(caught.exception.offset, authored.index(b"<!-- gate:"))

    def test_nonfinite_and_duplicate_nested_fields_cannot_enter_estimates(self):
        for raw in (b'{"duration_ms":NaN}', b'{"duration_ms":Infinity}',
                    b'{"duration_ms":1e999}', b'{"duration_ms":1,"duration_ms":2}',
                    b'{"duration_ms":1,"mode":"fallback","mode":"override"}'):
            with self.subTest(raw=raw):
                authored = gate().replace(b'{"id": "unit"}',
                                          b'{"id":"unit","weight":' + raw + b'}')
                with self.assertRaises(CatalogueError):
                    parse_catalogue(authored)

    def test_direct_values_cannot_bypass_duration_or_mode_validation(self):
        for duration in (-1, True, False, 1.0, None, "5"):
            with self.subTest(duration=duration), self.assertRaises(InvalidRequest):
                AuthoredWeight(duration)
        for mode in (None, True, [], "measured", ""):
            with self.subTest(mode=mode), self.assertRaises(InvalidRequest):
                AuthoredWeight(1, mode)

    def test_localized_estimate_edit_preserves_other_weight_and_bytes(self):
        raw = (gate(weight={"duration_ms": 12})
               + gate("other", weight={"duration_ms": 90, "mode": "override"}))
        document = parse_catalogue(raw)
        span = document.gates[0].metadata_span
        edited = replace_definition(document, "gate", "unit", metadata={
            "id": "unit", "weight": {"duration_ms": 35, "mode": "override"}})
        new_span = edited.gates[0].metadata_span
        self.assertEqual(edited.source[:new_span.start], raw[:span.start])
        self.assertEqual(edited.source[new_span.end:], raw[span.end:])
        self.assertEqual(edited.gates[1].weight, AuthoredWeight(90, "override"))
        self.assertEqual(edited.gates[0].weight, AuthoredWeight(35, "override"))

    def test_authored_import_stays_authored_and_never_accepts_measurement_metadata(self):
        imported = gate("external", weight={"duration_ms": 800})
        proposal = propose_import(source(), imported, (("gate", "external"),))
        self.assertEqual(proposal.after.gates[1].weight, AuthoredWeight(800))
        for field in ("measured", "runs", "provenance"):
            with self.subTest(field=field), self.assertRaises(CatalogueError):
                propose_import(source(), gate("external", weight={
                    "duration_ms": 800, field: "claimed"}), (("gate", "external"),))


class AuthoredPolicy(unittest.TestCase):
    def test_every_matrix_instance_captures_the_authored_definition_estimate(self):
        snapshot = capture_policy(source(matrix={"os": ["windows", "linux"]},
                                         weight={"duration_ms": 501}), "commit")
        self.assertEqual([(g.instance_id, g.dimensions, g.weight) for g in snapshot.gates], [
            ("unit[os=linux]", (("os", "linux"),), AuthoredWeight(501)),
            ("unit[os=windows]", (("os", "windows"),), AuthoredWeight(501)),
        ])

    def test_adding_editing_mode_changing_and_removing_weights_are_nonsemantic(self):
        sources = (source(), source(weight={"duration_ms": 0}),
                   source(weight={"duration_ms": 4300}),
                   source(weight={"duration_ms": 4300, "mode": "override"}), source())
        snapshots = [capture_policy(raw, "commit") for raw in sources]
        for before, after in zip(snapshots, snapshots[1:]):
            with self.subTest(before=before.gates[0].weight, after=after.gates[0].weight):
                self.assertEqual(before.id, after.id)
                self.assertEqual(before.contracts, after.contracts)
                self.assertEqual(before.population, after.population)
                self.assertEqual(before.graph, after.graph)
                self.assertNotEqual(before.presentation_id, after.presentation_id)
                change = compare_policies(before, after)
                self.assertEqual(change.kind, "presentation")
                self.assertEqual(change.changed[0].aspects, ("weight",))
                self.assertFalse(change.changed[0].recertify)
                self.assertEqual(change.narrowings, ())

    def test_no_weight_retains_legacy_presentation_identity(self):
        snapshot = capture_policy(source(), "commit")
        legacy = json.dumps(["ledgislate.policy-presentation.v1", {
            "profile": "Qualify commit", "titles": [["unit", "Check unit"]]}],
            sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        self.assertEqual(snapshot.presentation_id,
                         "sha256:" + hashlib.sha256(legacy).hexdigest())

    def test_default_and_explicit_fallback_have_the_same_policy_meaning(self):
        before = capture_policy(source(weight={"duration_ms": 34}), "commit")
        after = capture_policy(source(weight={"duration_ms": 34, "mode": "fallback"}),
                               "commit")
        self.assertEqual((before.id, before.presentation_id), (after.id, after.presentation_id))
        self.assertEqual(compare_policies(before, after).kind, "identical")

    def test_identity_checks_bind_estimates_and_their_precedence_mode(self):
        snapshot = capture_policy(source(weight={"duration_ms": 200}), "commit")
        for weight in (None, AuthoredWeight(300), AuthoredWeight(200, "override")):
            with self.subTest(weight=weight), self.assertRaisesRegex(
                    InvalidRequest, "identity differs"):
                replace(snapshot, gates=(replace(snapshot.gates[0], weight=weight),))
        with self.assertRaisesRegex(InvalidRequest, "AuthoredWeight"):
            replace(snapshot.gates[0], weight={"duration_ms": 200})

    def test_codec_preserves_authored_weight_and_admits_old_snapshots_without_it(self):
        snapshot = capture_policy(source(weight={"duration_ms": 123, "mode": "override"}),
                                  "commit")
        self.assertEqual(decode(encode(snapshot)), snapshot)
        legacy = capture_policy(source(), "commit")
        data = encode(legacy)
        del data["gates"][0]["weight"]
        self.assertEqual(decode(data), legacy)
        data = encode(snapshot)
        data["gates"][0]["weight"]["duration_ms"] = -1
        with self.assertRaisesRegex(InvalidRequest, "nonnegative integer"):
            decode(data)

    def test_authoring_proposal_reports_weight_without_recertification(self):
        proposal = propose_changes(source(), (Change("edit", "gate", "unit", metadata={
            "id": "unit", "weight": {"duration_ms": 890}}),))
        change = proposal.preview[0].change
        self.assertEqual((proposal.preview[0].status, change.kind), ("changed", "presentation"))
        self.assertEqual(change.changed[0].aspects, ("weight",))
        self.assertFalse(change.changed[0].recertify)

    def test_refresh_preserves_applicability_readiness_epochs_history_and_reset(self):
        before = passed(source())
        after = propose_refresh(before, source(weight={"duration_ms": 750, "mode": "override"}),
                                reason="estimate revised", expected_revision=before.revision,
                                expected_policy_id=before.policy_id)
        self.assertEqual(after.policy_id, before.policy_id)
        self.assertEqual(after.gates, before.gates)
        self.assertEqual(after.results, before.results)
        self.assertEqual(after.reset_events, before.reset_events)
        self.assertEqual(evaluate(after), evaluate(before))
        self.assertTrue(evaluate(after).ready)
        self.assertEqual(after.policy_events[0].retained, (("unit", "result:unit"),))
        self.assertEqual(after.policy_events[0].recertify, ())
        self.assertIsNone(after.policy_events[0].previous.gates[0].weight)
        self.assertEqual(after.policy.gates[0].weight, AuthoredWeight(750, "override"))
        reset_before = reset(before, ("unit",), reason="rerun", expected_revision=before.revision)
        reset_after = reset(after, ("unit",), reason="rerun", expected_revision=after.revision)
        self.assertEqual(reset_before.gates, reset_after.gates)
        self.assertEqual(evaluate(reset_before), evaluate(reset_after))
        self.assertEqual(reset_after.gates[0].epoch, 5)
        self.assertFalse(evaluate(reset_after).ready)

    def test_weight_does_not_make_an_unsatisfied_gate_ready(self):
        projection = Projection((("source", "same-bytes"),))
        value = create_qualification(Qualification(
            "qualification", Candidate("candidate", "content"), "unfrozen",
            (Gate("unit", 0, projection),)), source(weight={"duration_ms": 0}), "commit")
        self.assertFalse(evaluate(value).ready)
        self.assertIsNone(evaluate(value).gates[0].outcome)
        self.assertEqual(evaluate(value).gates[0].applicability, "missing")


if __name__ == "__main__":
    unittest.main()
