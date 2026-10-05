"""Action intents, result descriptors and every state-machine transition.

The expected transitions below are an independent, hand-written model of the
lifecycle in doc/actions.md, compared against every (state, event) pair.
"""

from dataclasses import replace
import itertools
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from ledgislate.domain.action_states import (ActionIntent, ActionRecord, ResultDescriptor,
                                             STATES, STATE_MACHINE_VERSION, TERMINAL,
                                             finalize, intent_of, observe, prepare_record,
                                             result_descriptor, transition)
from ledgislate.domain.actions import (ObservationOrder, OutcomeClaim, observe_action,
                                       prepare_action)
from ledgislate.domain.contracts import evaluate
from ledgislate.domain.errors import Conflict, InvalidRequest, NotReady
from test_domain_actions import FixtureVerifier, descriptor, qualified, verified

EVENTS = ("observed", "aborted", "unresolved", "observed-unqualified", "finalized")
# Independent model: (from, event) -> resulting state; absent pairs are refused.
MODEL = {
    ("prepared", "observed"): "observed",
    ("prepared", "aborted"): "aborted",
    ("prepared", "unresolved"): "unresolved",
    ("prepared", "observed-unqualified"): "observed-unqualified",
    ("unresolved", "observed"): "observed",
    ("unresolved", "aborted"): "aborted",
    ("unresolved", "unresolved"): "unresolved",
    ("unresolved", "observed-unqualified"): "observed-unqualified",
    ("observed", "finalized"): "finalized",
}
ARTIFACT = result_descriptor("artifact.publish", {"destination": "release/output",
                                                  "digest": "sha256:" + "a" * 64,
                                                  "size": "12"})


class States(unittest.TestCase):
    def setUp(self):
        self.qualification = qualified()
        self.prepared = prepare_action(self.qualification, "action-1", self.descriptor())
        self.count = 0

    @staticmethod
    def descriptor():
        return replace(descriptor(), kind="artifact.publish")

    def record(self, state="prepared"):
        return replace(prepare_record(self.prepared, repository="repository-1",
                                      worktree="worktree-1"), state=state)

    def observation(self, derived, outcome=None):
        """A verified observation whose derived state is `derived`."""
        self.count += 1
        outcome = outcome or f"outcome-{self.count}"
        changes = {"outcome_id": outcome}
        if derived == "aborted":
            changes.update(external_outcome="failed")
        elif derived == "unresolved":
            changes.update(external_outcome="unknown", matches=False, facts=())
        elif derived == "observed-unqualified":
            changes.update(matches=False)
        verifier = FixtureVerifier(verified(self.prepared, **changes))
        result = observe_action(self.prepared, OutcomeClaim(outcome), self.qualification,
                                verifier=verifier,
                                order=ObservationOrder(self.qualification.id,
                                                       self.qualification.revision))
        self.assertEqual(result.state, derived)
        return result

    def apply(self, record, event):
        if event == "finalized":
            return finalize(record)
        result = ARTIFACT if event in ("observed", "observed-unqualified") else None
        return observe(record, self.observation(event), result)

    def test_every_transition_against_the_independent_model(self):
        self.assertEqual(set(STATES), {s for pair in MODEL for s in pair[:1]} | TERMINAL)
        for state, event in itertools.product(STATES, EVENTS):
            with self.subTest(state=state, event=event):
                record = self.record(state)
                expected = MODEL.get((state, event))
                if state == "finalized" and event == "finalized":
                    self.assertEqual(finalize(record), record)  # Idempotent, not a move.
                elif expected is None:
                    with self.assertRaises((Conflict, NotReady)):
                        self.apply(record, event)
                else:
                    self.assertEqual(self.apply(record, event).state, expected)
                    self.assertEqual(transition(state, expected), expected)

    def test_no_ambiguous_path_reaches_finalized(self):
        for path in itertools.product(EVENTS[:4], repeat=3):
            record = self.record()
            for event in path:
                try:
                    record = self.apply(record, event)
                except Conflict:
                    break
            if record.state == "finalized":
                self.fail(f"{path} finalized without finalize")
            try:
                final = finalize(record)
            except NotReady:
                continue
            self.assertIn("observed", [state for _, state in record.observations])
            self.assertEqual(record.observations[-1][1], "observed")
            self.assertEqual(final.state, "finalized")

    def test_duplicate_observations(self):
        record = self.record()
        first = self.observation("unresolved", "same")
        once = observe(record, first)
        self.assertEqual(observe(once, first), once)
        self.assertEqual(observe(once, self.observation("unresolved", "same")), once)
        # An unresolved outcome may be resolved once its facts become conclusive.
        resolved = observe(once, self.observation("observed", "same"), ARTIFACT)
        self.assertEqual(resolved.observations, (("same", "unresolved"), ("same", "observed")))
        with self.assertRaisesRegex(Conflict, "already observed as observed"):
            observe(resolved, self.observation("observed-unqualified", "same"), ARTIFACT)
        self.assertEqual(observe(resolved, self.observation("observed", "same"), ARTIFACT),
                         resolved)
        done = finalize(resolved)
        self.assertEqual(finalize(done), done)
        other = prepare_action(self.qualification, "action-2", self.descriptor())
        stray = observe_action(other, OutcomeClaim("x"), self.qualification,
                               verifier=FixtureVerifier(verified(other, outcome_id="x")),
                               order=ObservationOrder(self.qualification.id,
                                                      self.qualification.revision))
        with self.assertRaisesRegex(Conflict, "different action"):
            observe(done, stray)

    def test_success_requires_its_result_descriptor(self):
        with self.assertRaisesRegex(InvalidRequest, "records its result descriptor"):
            observe(self.record(), self.observation("observed"))
        with self.assertRaisesRegex(InvalidRequest, "only an external success"):
            observe(self.record(), self.observation("aborted"), ARTIFACT)
        commit = result_descriptor("git.commit", {"commit": "c" * 40, "parents": "p" * 40,
                                                  "tree": "t" * 40, "ref": "refs/heads/main"})
        with self.assertRaisesRegex(Conflict, "different kind of action"):
            observe(self.record(), self.observation("observed"), commit)

    def test_result_descriptors_differ_by_kind(self):
        commit = result_descriptor("git.commit", {"commit": "n" * 40, "parents": "o" * 40,
                                                  "tree": "t" * 40, "ref": "refs/heads/main"})
        forward = result_descriptor("git.fast_forward", {"ref": "refs/heads/main",
                                                         "old": "o" * 40, "new": "n" * 40})
        self.assertEqual(len({commit, forward, ARTIFACT}), 3)
        for kind, facts in (("git.fast_forward", {"commit": "n" * 40, "parents": "o" * 40,
                                                  "tree": "t" * 40, "ref": "refs/heads/main"}),
                            ("git.commit", {"ref": "refs/heads/main", "old": "o", "new": "n"}),
                            ("artifact.publish", {"destination": "d", "digest": "x"}),
                            ("artifact.publish", {"destination": "d", "digest": "x",
                                                  "size": "1", "extra": "y"}),
                            ("git.merge", {})):
            with self.subTest(kind=kind, facts=sorted(facts)):
                with self.assertRaises(InvalidRequest):
                    result_descriptor(kind, facts)
        with self.assertRaises(InvalidRequest):
            ResultDescriptor("git.commit", (("ref", "a"), ("ref", "b")))

    def test_readiness_and_preparation_are_distinct(self):
        self.assertTrue(evaluate(self.qualification).ready)
        intent = intent_of(self.prepared, repository="repository-1", worktree="worktree-1")
        self.assertEqual(intent, ActionIntent(
            "action-1", "artifact.publish", "repository-1", "worktree-1", "candidate-final",
            (("destination", "absent"),), "policy-1", (("unit", "result-1"),)))
        # The intent is frozen: a later selection does not change what was prepared.
        later = replace(self.qualification, gates=(replace(self.qualification.gates[0],
                                                           selected=None),))
        self.assertFalse(evaluate(later).ready)
        self.assertEqual(intent.selected, (("unit", "result-1"),))
        with self.assertRaises(NotReady):
            prepare_action(later, "action-3", self.descriptor())
        with self.assertRaises(InvalidRequest):
            intent_of(self.qualification, repository="repository-1")
        with self.assertRaises(InvalidRequest):
            intent_of(self.prepared, repository=" ")

    def test_records_are_versioned(self):
        record = self.record()
        self.assertEqual((record.state, record.version), ("prepared", STATE_MACHINE_VERSION))
        for changes in ({"version": 2}, {"state": "done"}):
            with self.subTest(changes=changes):
                with self.assertRaises(InvalidRequest):
                    replace(record, **changes)
        with self.assertRaises(InvalidRequest):
            ActionRecord("not an intent")


if __name__ == "__main__":
    unittest.main()
