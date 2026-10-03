"""Seeded domain transition replay against independent scalar bookkeeping.

The model below records integers, literal outcomes, selection indices and epoch
counts. It does not call the specification evaluator, production evaluator, or
production transition helpers to calculate expected values. It covers the pure
domain boundary only; supplied candidates/projections are synthetic facts.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ledgislate.domain.contracts import (
    Candidate,
    Gate,
    Projection,
    Qualification,
    Result,
    evaluate,
    record,
    reset,
)


REPLAY_SEEDS = (7, 41, 20261003)
REPLAY_STEPS = 200
GATE_IDS = ("unit", "integration", "optional")
REQUIRED = (True, True, False)
EVENTS = (
    "passed", "failed", "interrupted", "not_run", "edit", "revert",
    "unknown", "incomplete", "uncertain_projection", "repair_inputs",
    "reset", "reset_optional", "empty_reset", "late", "history_only",
    "hide_failure", "baseline_failure", "inspect",
)

# Independent expected truth table for complete-input, required-unknown-input,
# and equivalent-input facts. Missing selection is handled separately.
APPLICABILITY = {
    (False, False, False): "unknown",
    (False, False, True): "unknown",
    (False, True, False): "unknown",
    (False, True, True): "unknown",
    (True, True, False): "unknown",
    (True, True, True): "unknown",
    (True, False, False): "stale",
    (True, False, True): "current",
}


class SeededDomainReplay(unittest.TestCase):
    def replay(self, seed: int) -> None:
        rng = random.Random(seed)
        values = [0, 0, 0]
        epochs = [1, 1, 1]
        selections = [None, None, None]
        projection_complete = [True, True, True]
        complete, unknown, revision = True, False, 0
        candidate_id = f"seed-{seed}:candidate-0"
        # Records are raw tuples of ID, gate index, original candidate, epoch,
        # outcome, input value and input completeness. Selection holds an index
        # into this list, never an outcome-dependent search through history.
        records = []
        reset_events = []
        historical_snapshots = []
        event_counts = dict.fromkeys(EVENTS, 0)

        def projected(index: int) -> Projection:
            return Projection(
                (("symbol", str(values[index])),), projection_complete[index],
            )

        qualification = Qualification(
            id=f"seed-{seed}:qualification",
            candidate=Candidate(candidate_id, "content:0,0,0"),
            policy_id="replay-policy",
            gates=tuple(
                Gate(name, 1, projected(index), required=REQUIRED[index])
                for index, name in enumerate(GATE_IDS)
            ),
        )

        # The prefix guarantees the important transitions for every retained
        # seed before random ordering broadens their combinations.
        prefix = (
            ("passed", 0), ("passed", 1), ("edit", 0), ("revert", 0),
            ("edit", 0), ("baseline_failure", 0), ("revert", 0),
            ("failed", 0), ("revert", 0), ("reset_optional", 2),
            ("reset", 0), ("late", 0), ("revert", 0), ("passed", 0),
            ("hide_failure", 0), ("unknown", 0), ("incomplete", 0),
            ("repair_inputs", 0),
        )
        schedule = list(prefix)
        while len(schedule) < REPLAY_STEPS:
            shuffled = list(EVENTS)
            rng.shuffle(shuffled)
            schedule.extend((event, rng.randrange(3)) for event in shuffled)
        schedule = schedule[:REPLAY_STEPS]

        for step, (event, gate_index) in enumerate(schedule):
            with self.subTest(seed=seed, step=step, event=event, gate=gate_index):
                previous = qualification
                previous_repr = repr(previous)
                historical_snapshots.append((previous, previous_repr))
                event_counts[event] += 1

                if event in {
                    "passed", "failed", "interrupted", "not_run", "late",
                    "history_only", "hide_failure", "baseline_failure",
                }:
                    outcome = (
                        event if event in {"passed", "failed", "interrupted", "not_run"}
                        else "failed" if event in {"hide_failure", "baseline_failure"}
                        else "passed"
                    )
                    result_epoch = epochs[gate_index]
                    result_id = f"seed-{seed}:result-{step}"
                    captured_candidate = candidate_id
                    captured_value = values[gate_index]
                    captured_complete = projection_complete[gate_index]
                    if event == "baseline_failure" and selections[gate_index] is not None:
                        baseline = records[selections[gate_index]]
                        captured_candidate = baseline[2]
                        captured_value, captured_complete = baseline[5:7]
                    if event == "late":
                        old_captures = [
                            row for row in records
                            if row[1] == gate_index and row[3] < epochs[gate_index]
                        ]
                        if old_captures:
                            original = rng.choice(old_captures)
                            captured_candidate, result_epoch = original[2:4]
                            captured_value, captured_complete = original[5:7]
                        else:
                            # A preexisting ticket from before this replay began.
                            captured_candidate = f"seed-{seed}:candidate-before-replay"
                            result_epoch, captured_value, captured_complete = 0, 0, True
                    result = Result(
                        id=result_id,
                        gate_id=GATE_IDS[gate_index],
                        candidate_id=captured_candidate,
                        epoch=result_epoch,
                        outcome=outcome,
                        projection=Projection(
                            (("symbol", str(captured_value)),), captured_complete,
                        ),
                        origin="assertion",
                    )
                    select = event not in {"history_only", "hide_failure", "baseline_failure"}
                    qualification = record(
                        qualification, result, select=select,
                        expected_revision=revision,
                    )
                    records.append((
                        result_id, gate_index, captured_candidate, result_epoch,
                        outcome, captured_value, captured_complete,
                    ))
                    # Every nonpass event here describes either the currently
                    # supplied inputs or the selected result's baseline. None
                    # may be hidden behind select=False, including captures
                    # whose uncertainty cannot prove the failure unrelated.
                    if result_epoch == epochs[gate_index] and (
                        select or outcome != "passed"
                    ):
                        selections[gate_index] = len(records) - 1
                    revision += 1

                elif event in {"reset", "reset_optional", "empty_reset"}:
                    if event == "empty_reset":
                        targets = ()
                    elif event == "reset_optional":
                        targets = (2,)
                    elif step < len(prefix):
                        targets = (gate_index,)
                    else:
                        targets = tuple(sorted(rng.sample(range(3), rng.randint(1, 3))))
                    reason = f"seed={seed}; step={step}; {event}"
                    qualification = reset(
                        qualification, tuple(GATE_IDS[i] for i in targets),
                        reason=reason, expected_revision=revision,
                    )
                    if targets:
                        revision += 1
                        for index in targets:
                            epochs[index] += 1
                            selections[index] = None
                        reset_events.append((
                            reason, tuple((GATE_IDS[i], epochs[i]) for i in targets),
                            revision,
                        ))
                    else:
                        self.assertIs(qualification, previous)

                elif event == "inspect":
                    self.assertEqual(evaluate(qualification), evaluate(qualification))

                else:
                    if event == "edit":
                        values[gate_index] = (values[gate_index] + rng.randint(1, 3)) % 4
                    elif event == "revert":
                        selected = selections[gate_index]
                        previous_values = [row[5] for row in records if row[1] == gate_index]
                        values[gate_index] = (
                            records[selected][5] if selected is not None
                            else rng.choice(previous_values) if previous_values else 0
                        )
                    elif event == "unknown":
                        unknown = not unknown
                    elif event == "incomplete":
                        complete = not complete
                    elif event == "uncertain_projection":
                        projection_complete[gate_index] = not projection_complete[gate_index]
                    elif event == "repair_inputs":
                        complete, unknown = True, False
                        projection_complete[:] = [True, True, True]
                    else:
                        self.fail(f"Unhandled replay event {event}")
                    revision += 1
                    candidate_id = f"seed-{seed}:candidate-{step + 1}"
                    qualification = replace(
                        qualification,
                        candidate=Candidate(
                            candidate_id, "content:" + ",".join(map(str, values)),
                            complete=complete,
                            unknown_inputs=("unclassified",) if unknown else (),
                        ),
                        gates=tuple(
                            replace(gate, projection=projected(index))
                            for index, gate in enumerate(qualification.gates)
                        ),
                        revision=revision,
                    )

                expected = []
                for index, selected in enumerate(selections):
                    if selected is None:
                        expected.append((GATE_IDS[index], None, "missing", False))
                        continue
                    row = records[selected]
                    self.assertEqual(row[3], epochs[index], "The replay model selected a late result")
                    applicability = APPLICABILITY[(
                        complete and projection_complete[index] and row[6],
                        unknown and REQUIRED[index],
                        values[index] == row[5],
                    )]
                    expected.append((
                        GATE_IDS[index], row[4], applicability,
                        row[4] == "passed" and applicability == "current",
                    ))
                actual = evaluate(qualification)
                self.assertEqual(
                    [(gate.gate_id, gate.outcome, gate.applicability, gate.ready)
                     for gate in actual.gates],
                    expected,
                )
                self.assertEqual(actual.ready, expected[0][3] and expected[1][3])
                self.assertEqual(qualification.revision, revision)
                self.assertEqual([gate.epoch for gate in qualification.gates], epochs)
                self.assertEqual(
                    [gate.selected for gate in qualification.gates],
                    [None if index is None else records[index][0] for index in selections],
                )
                self.assertEqual(
                    [(
                        result.id, GATE_IDS.index(result.gate_id), result.candidate_id,
                        result.epoch, result.outcome,
                        int(dict(result.projection.entries)["symbol"]),
                        result.projection.complete,
                    ) for result in qualification.results],
                    records,
                    "Original result identity, candidate, inputs or outcome changed",
                )
                self.assertEqual(
                    [(entry.reason, entry.epochs, entry.revision)
                     for entry in qualification.reset_events],
                    reset_events,
                )
                self.assertEqual(repr(previous), previous_repr, "Transition mutated its input")

        self.assertEqual(len(schedule), REPLAY_STEPS)
        self.assertTrue(all(event_counts.values()), event_counts)
        for index, (snapshot, original_repr) in enumerate(historical_snapshots):
            with self.subTest(seed=seed, historical_snapshot=index):
                self.assertEqual(repr(snapshot), original_repr)

    def test_seed_7(self):
        self.replay(7)

    def test_seed_41(self):
        self.replay(41)

    def test_seed_20261003(self):
        self.replay(20261003)


if __name__ == "__main__":
    unittest.main()
