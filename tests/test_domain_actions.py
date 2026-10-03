"""Production action-domain checks with independently supplied verifier facts.

The verifier below is a test port over immutable synthetic external facts. These
tests exercise production qualification decisions, not Git/artifact inspection,
locking, publication, or durable reconciliation.
"""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ledgislate.domain.actions import (  # noqa: E402
    ActionDescriptor, FinalizedAction, Observation, ObservationOrder,
    OutcomeClaim, OutcomeVerification, finalize_action, observe_action,
    prepare_action, validate_preparation,
)
from ledgislate.domain.contracts import (  # noqa: E402
    Candidate, Gate, Projection, Qualification, Result, evaluate, record, reset,
)
from ledgislate.domain.errors import Conflict, InvalidRequest, NotReady  # noqa: E402


def qualified():
    """Hand-authored independent gate/result/candidate facts, not model output."""
    projection = Projection((("source:unit", "unit-bytes-v1"),))
    result = Result("result-1", "unit", "candidate-original", 3, "passed", projection,
                    origin="direct-execution")
    return Qualification("qualification-1", Candidate("candidate-final", "content-v1"),
                         "policy-1", (Gate("unit", 3, projection, selected=result.id),),
                         (result,), revision=7)


def descriptor(candidate="candidate-final"):
    return ActionDescriptor("publish-artifact", candidate, "artifact-fixture-v1",
                            expected_external_state=(("destination", "absent"),),
                            parameters=(("destination", "release/output"),),
                            context=(("repository", "repository-1"),))


class FixtureVerifier:
    """Test double returning authored observations and recording invocations."""

    def __init__(self, verification):
        self.verification = verification
        self.calls = []

    def verify(self, prepared, claim):
        self.calls.append((prepared, claim))
        return self.verification


def verified(prepared, **changes):
    return replace(OutcomeVerification(
        prepared.id, prepared.descriptor, "artifact-observed", "succeeded", True,
        (("manifest", "content-v1"), ("destination", "release/output")),
        "Test port inspected fixture manifest and destination"), **changes)


class ActionContracts(unittest.TestCase):
    def setUp(self):
        self.qualification = qualified()
        self.prepared = prepare_action(self.qualification, "action-1", descriptor())
        self.claim = OutcomeClaim("artifact-observed")

    def observation(self, *, qualification=None, verification=None, order=None):
        current = self.qualification if qualification is None else qualification
        verifier = FixtureVerifier(verified(self.prepared) if verification is None else verification)
        return observe_action(
            self.prepared, self.claim, current, verifier=verifier,
            order=ObservationOrder(current.id, current.revision) if order is None else order)

    def assert_cannot_finalize(self, observation, state):
        self.assertEqual(observation.state, state)
        with self.assertRaises(NotReady):
            finalize_action(observation)

    def test_pass_current_and_finalized_are_distinct_facts(self):
        result = self.qualification.results[0]
        self.assertEqual(result.outcome, "passed")
        self.assertTrue(evaluate(self.qualification).ready)
        self.assertFalse(hasattr(self.prepared, "external_outcome"))
        observation = self.observation()
        self.assertEqual(observation.state, "observed")
        receipt = finalize_action(observation)
        self.assertEqual(receipt.state, "finalized")
        self.assertEqual(receipt.observation.external_outcome, "succeeded")
        self.assertEqual(result.candidate_id, "candidate-original")
        self.assertEqual(receipt.observation.prepared.qualification.candidate.id,
                         "candidate-final")
        self.assertEqual(result.origin, "direct-execution")

    def test_preparation_requires_complete_current_clearance(self):
        result = self.qualification.results[0]
        gate = self.qualification.gates[0]
        cases = (
            replace(self.qualification, candidate=replace(self.qualification.candidate,
                                                         complete=False)),
            replace(self.qualification, candidate=replace(self.qualification.candidate,
                                                         unknown_inputs=("unclassified",))),
            replace(self.qualification, gates=(replace(gate, selected=None),)),
            replace(self.qualification, gates=(replace(gate, epoch=4),)),
            replace(self.qualification, results=(replace(result, outcome="failed"),)),
            replace(self.qualification, unavailable=(result.id,)),
            replace(self.qualification, withdrawn=(result.id,)),
            replace(self.qualification, gates=(replace(gate, projection=Projection(
                (("source:unit", "unit-bytes-v2"),))),)),
        )
        for unready in cases:
            with self.subTest(unready=unready):
                with self.assertRaises(NotReady):
                    prepare_action(unready, "action-unready", descriptor())
        with self.assertRaises(Conflict):
            prepare_action(replace(self.qualification, closed=True), "action-closed", descriptor())

    def test_equal_content_does_not_allow_candidate_identity_substitution(self):
        same_content = replace(self.qualification.candidate, id="other-candidate")
        other = replace(self.qualification, candidate=same_content)
        self.assertTrue(evaluate(other).ready)
        with self.assertRaises(Conflict):
            prepare_action(other, "action-other", descriptor())

    def test_explicit_empty_profile_still_requires_complete_action_candidate(self):
        empty = Qualification("empty", Candidate("candidate-final", "content-v1"),
                              "policy-empty", (), allow_empty=True)
        self.assertTrue(evaluate(empty).ready)
        prepare_action(empty, "action-empty", descriptor())
        incomplete = replace(empty, candidate=replace(empty.candidate, complete=False))
        with self.assertRaises(NotReady):
            prepare_action(incomplete, "action-incomplete", descriptor())

    def test_preparation_freezes_policy_vector_inputs_population_and_revision(self):
        gate = self.qualification.gates[0]
        replacement = replace(self.qualification.results[0], id="replacement-result")
        changed = (
            replace(self.qualification, policy_id="policy-2"),
            replace(self.qualification, candidate=replace(self.qualification.candidate,
                                                         id="different-candidate")),
            replace(self.qualification, candidate=replace(self.qualification.candidate,
                                                         content_id="different-content")),
            replace(self.qualification, gates=(replace(gate, selected=replacement.id),),
                    results=self.qualification.results + (replacement,)),
            replace(self.qualification, gates=(replace(gate, epoch=4),)),
            replace(self.qualification, gates=(replace(gate, contract="v2"),)),
            replace(self.qualification, gates=(replace(gate, projection=Projection()),)),
            replace(self.qualification, gates=(gate, Gate("optional", 0, Projection(),
                                                         required=False))),
            replace(self.qualification, revision=8),
            replace(self.qualification, unavailable=("result-1",)),
        )
        validate_preparation(self.prepared, self.qualification)
        for current in changed:
            with self.subTest(current=current):
                with self.assertRaises(Conflict):
                    validate_preparation(self.prepared, current)
                observation = self.observation(qualification=current)
                self.assertEqual(observation.external_outcome, "succeeded")
                self.assert_cannot_finalize(observation, "observed-unqualified")

    def test_reset_before_observation_preserves_success_without_qualification(self):
        current = reset(self.qualification, ("unit",), reason="New clearance required",
                        expected_revision=self.qualification.revision)
        with self.assertRaises(Conflict):
            validate_preparation(self.prepared, current)
        observation = self.observation(qualification=current)
        self.assertEqual(observation.external_outcome, "succeeded")
        self.assertEqual(observation.verification.outcome_id, "artifact-observed")
        self.assert_cannot_finalize(observation, "observed-unqualified")
        self.assertEqual(current.results, self.qualification.results)

    def test_unknown_and_overlapping_observation_order_cannot_qualify(self):
        cases = (("unknown", "unresolved"), ("overlapping", "observed-unqualified"))
        for status, state in cases:
            with self.subTest(status=status):
                observation = self.observation(order=ObservationOrder(
                    self.qualification.id, self.qualification.revision, status))
                self.assertEqual(observation.external_outcome, "succeeded")
                self.assert_cannot_finalize(observation, state)

    def test_order_witness_must_bind_exact_qualification_revision(self):
        for order in (ObservationOrder("other-qualification", 7),
                      ObservationOrder(self.qualification.id, 6),
                      ObservationOrder(self.qualification.id, 8)):
            with self.subTest(order=order):
                self.assert_cannot_finalize(self.observation(order=order), "unresolved")

    def test_verified_observation_before_later_reset_can_finalize(self):
        observation = self.observation()
        reset_state = reset(self.qualification, ("unit",), reason="Later reset",
                            expected_revision=7)
        self.assertFalse(evaluate(reset_state).ready)
        receipt = finalize_action(observation)
        self.assertEqual(receipt.observation.qualification_at_observation.revision, 7)
        self.assertEqual(receipt.observation.prepared.qualification.gates[0].epoch, 3)
        self.assertEqual(reset_state.gates[0].epoch, 4)
        self.assertEqual(finalize_action(observation), receipt)

    def test_unverified_outcome_cannot_finalize(self):
        observation = self.observation(verification=verified(
            self.prepared, matches=False,
            reason="Actual manifest differs from prepared candidate"))
        self.assertEqual(observation.external_outcome, "succeeded")
        self.assert_cannot_finalize(observation, "observed-unqualified")

    def test_verifier_cannot_substitute_action_descriptor_or_outcome(self):
        changes = (
            {"action_id": "other-action"},
            {"outcome_id": "other-outcome"},
            {"descriptor": replace(descriptor(), candidate_id="other-candidate")},
            {"descriptor": replace(descriptor(), verification_contract="other-contract")},
            {"descriptor": replace(descriptor(), parameters=(("destination", "elsewhere"),))},
            {"descriptor": replace(descriptor(), expected_external_state=(("destination", "exists"),))},
            {"descriptor": replace(descriptor(), context=(("repository", "other-repository"),))},
        )
        for values in changes:
            with self.subTest(values=values):
                observation = self.observation(verification=verified(self.prepared, **values))
                self.assertEqual(observation.external_outcome, "succeeded")
                self.assert_cannot_finalize(observation, "observed-unqualified")

    def test_missing_observation_is_not_verified_abort(self):
        observation = self.observation(verification=verified(
            self.prepared, external_outcome="unknown", matches=False, facts=(),
            reason="The external result could not be inspected"))
        self.assert_cannot_finalize(observation, "unresolved")
        failure = self.observation(verification=verified(
            self.prepared, external_outcome="failed",
            facts=(("destination", "verified absent"),),
            reason="Verified requested artifact was not published"))
        self.assert_cannot_finalize(failure, "aborted")
        unbound_failure = self.observation(verification=verified(
            self.prepared, external_outcome="failed", outcome_id="other-outcome",
            reason="Failure belongs to another outcome"))
        self.assert_cannot_finalize(unbound_failure, "unresolved")

    def test_no_op_is_recorded_without_consuming_qualification(self):
        observation = self.observation(verification=verified(
            self.prepared, external_outcome="no_op", facts=(("operation", "no-op"),),
            reason="Verifier established no new publication"))
        self.assertEqual(observation.external_outcome, "no_op")
        self.assert_cannot_finalize(observation, "observed-unqualified")

    def test_explicit_verifier_is_called_once_and_no_external_retry_occurs(self):
        verifier = FixtureVerifier(verified(self.prepared))
        observation = observe_action(self.prepared, self.claim, self.qualification,
                                     verifier=verifier, order=ObservationOrder(
                                         self.qualification.id, self.qualification.revision))
        self.assertEqual(verifier.calls, [(self.prepared, self.claim)])
        finalize_action(observation)
        finalize_action(observation)
        self.assertEqual(len(verifier.calls), 1)
        with self.assertRaises(InvalidRequest):
            observe_action(self.prepared, self.claim, self.qualification,
                           verifier=None, order=ObservationOrder(self.qualification.id, 7))
        with self.assertRaises(InvalidRequest):
            finalize_action(self.claim)

    def test_verifier_errors_do_not_manufacture_failure_or_rerun(self):
        class FailingVerifier:
            calls = 0

            def verify(self, prepared, claim):
                self.calls += 1
                raise OSError("Simulated external inspection outage")

        verifier = FailingVerifier()
        with self.assertRaisesRegex(OSError, "inspection outage"):
            observe_action(self.prepared, self.claim, self.qualification, verifier=verifier,
                           order=ObservationOrder(self.qualification.id, 7))
        self.assertEqual(verifier.calls, 1)

    def test_frozen_receipt_preserves_original_result_and_qualification(self):
        observation = self.observation()
        receipt = finalize_action(observation)
        frozen = repr(receipt)
        successor = reset(self.qualification, ("unit",), reason="New independent clearance",
                          expected_revision=7)
        new_candidate = Candidate("candidate-rewritten", "same-bytes-new-identity")
        successor = replace(successor, candidate=new_candidate, policy_id="policy-edited")
        successor = record(successor, Result("result-2", "unit", new_candidate.id, 4,
                                             "passed", successor.gates[0].projection,
                                             origin="new-assertion"))
        successor = replace(successor, unavailable=("result-1",))
        self.assertTrue(evaluate(successor).ready)
        self.assertEqual(repr(receipt), frozen)
        original = receipt.observation.prepared.qualification
        self.assertEqual(original.policy_id, "policy-1")
        self.assertEqual(original.candidate.id, "candidate-final")
        self.assertEqual(original.gates[0].selected, "result-1")
        self.assertEqual(original.results[0].candidate_id, "candidate-original")
        self.assertEqual(original.results[0].origin, "direct-execution")
        self.assertEqual(original.unavailable, ())
        for value, attribute, replacement in (
                (receipt, "observation", None), (observation, "verification", None),
                (original, "policy_id", "rewritten"),
                (original.results[0], "origin", "fabricated-run"),
                (observation.verification, "facts", ())):
            with self.subTest(attribute=attribute):
                with self.assertRaises(FrozenInstanceError):
                    setattr(value, attribute, replacement)

    def test_direct_or_malformed_observation_cannot_bypass_verification(self):
        with self.assertRaises(InvalidRequest):
            Observation(self.prepared, self.claim, self.qualification,
                        verified(self.prepared), ObservationOrder(self.qualification.id, 7))
        for invalid_output in (None, True, "artifact-observed", self.claim):
            with self.subTest(invalid_output=invalid_output):
                with self.assertRaises(InvalidRequest):
                    observe_action(self.prepared, self.claim, self.qualification,
                                   verifier=FixtureVerifier(invalid_output),
                                   order=ObservationOrder(self.qualification.id, 7))
        observation = self.observation()
        for changes in ({"claim": OutcomeClaim("uninspected-outcome")},
                        {"order": ObservationOrder(self.qualification.id, 0)},
                        {"qualification_at_observation": replace(self.qualification,
                                                                 policy_id="other-policy")}):
            with self.subTest(changes=changes):
                with self.assertRaises(InvalidRequest):
                    replace(observation, **changes)
        unverified = self.observation(verification=verified(self.prepared, matches=False))
        with self.assertRaises(InvalidRequest):
            replace(unverified, verification=replace(unverified.verification, matches=True))

    def test_finalization_rechecks_observation_instead_of_trusting_cached_state(self):
        observation = self.observation()
        # Bypass the dataclass solely to simulate a malformed reconstructed value.
        # Ordinary callers cannot assign this field on an immutable observation.
        object.__setattr__(observation, "claim", OutcomeClaim("fabricated-outcome"))
        with self.assertRaises(InvalidRequest):
            finalize_action(observation)

    def test_nested_mutable_data_and_malformed_contract_values_are_rejected(self):
        for changes in (
                {"kind": " "}, {"candidate_id": ""}, {"verification_contract": ""},
                {"parameters": []}, {"parameters": (("key", []),)},
                {"context": (("same", "a"), ("same", "b"))},
                {"expected_external_state": (("", "invalid key"),)}):
            with self.subTest(changes=changes):
                with self.assertRaises(InvalidRequest):
                    replace(descriptor(), **changes)
        for changes in ({"external_outcome": "made-up"}, {"matches": 1},
                        {"facts": ()}, {"facts": (("key", {}),)}, {"reason": ""},
                        {"external_outcome": "unknown", "matches": True}):
            with self.subTest(changes=changes):
                with self.assertRaises(InvalidRequest):
                    verified(self.prepared, **changes)
        for revision in (True, -1, "7"):
            with self.subTest(revision=revision):
                with self.assertRaises(InvalidRequest):
                    ObservationOrder(self.qualification.id, revision)
        with self.assertRaises(InvalidRequest):
            ObservationOrder(self.qualification.id, 7, "timestamp-says-earlier")
        with self.assertRaises(InvalidRequest):
            OutcomeClaim("artifact", (("assertion", []),))
        with self.assertRaises(InvalidRequest):
            FinalizedAction(None)


if __name__ == "__main__":
    unittest.main()
