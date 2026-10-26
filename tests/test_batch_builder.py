"""The Python batch builder admits each operation once (30.04)."""

import json
from pathlib import Path
import random
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api.v1.ledger import Batch
from ledgislate.domain.errors import InvalidRequest
from ledgislate.services import batches

CASES = [f"qual_{n:032x}" for n in range(1, 5)]
TICKET = "tkt_" + "1" * 32
CAPTURE = "cap_" + "2" * 32
GOOD_FIELDS = {"candidate_id": "candidate", "candidate_epoch": 0, "policy_revision": "p",
               "policy_epoch": 0, "population_revision": "sha256:" + "a" * 64,
               "gates": {"unit": {"epoch": 0, "revision": "sha256:" + "b" * 64}}}


class Prefix(Batch):
    """The builder before 30.04: the whole request so far is parsed on every row."""

    __slots__ = ()

    def _add(self, row):
        self._operations.append(row)
        touched = {op["qualification"] for op in self._operations}
        expected = {name: self._expected.get(name, 0) for name in touched}
        try:
            batches.parse_request(json.dumps({
                "schema": batches.SCHEMA, "request_id": self._request, "expected": expected,
                "operations": self._operations}).encode())
        except InvalidRequest:
            self._operations.pop()
            raise
        return self


def calls(rng, count):
    """Builder calls, most valid, some invalid in each way the parser refuses."""
    for _ in range(count):
        case = rng.choice(CASES + ["not-a-case", "qual_" + "f" * 32])
        kind = rng.random()
        if kind < 0.35:
            outcome = rng.choice(["passed", "failed", "maybe"]) if rng.random() < 0.2 \
                else "passed"
            options = {}
            if rng.random() < 0.2:
                options = {"imported_run": rng.choice(["ci-1", " "]),
                           "imported_epoch": rng.choice([0, 2, -1])}
            files = [rng.choice(["/abs/report.json", "relative.json"])] if rng.random() < 0.3 \
                else []
            yield "record", dict(qualification=case, gate=rng.choice(["unit", "", "lint"]),
                                 outcome=outcome, messages=["ok"], files=files,
                                 actor=rng.choice(["script", "script", " "]), **options)
        elif kind < 0.6:
            gates = rng.choice([["unit"], ["unit", "lint"], ["unit", "unit"], []])
            epochs = rng.choice([None, {"unit": 0}, {"other": 1}])
            yield "reset", dict(qualification=case, gates=gates,
                                reason=rng.choice(["flaky", ""]), expected_epochs=epochs)
        elif kind < 0.8:
            yield "finish", dict(qualification=case, ticket=rng.choice([TICKET, "nope"]),
                                 outcome="passed", messages=["done"])
        else:
            yield "adopt", dict(qualification=case,
                                predecessor=rng.choice([CASES[0], case, "bad"]),
                                gates=rng.choice([None, ["unit"], []]))


def outcome(action):
    try:
        action()
        return None
    except InvalidRequest as error:
        return ("InvalidRequest", str(error))


class Equivalence(unittest.TestCase):
    def test_refusals_and_requests_equal_the_prefix_builder(self):
        completed = [0]
        for seed in range(60):
            rng = random.Random(seed)
            expected = {name: rng.choice([0, 3, -1, "x", GOOD_FIELDS, {"gates": {}}])
                        for name in CASES if rng.random() < 0.8}
            request = rng.choice(["req", "req", " "])
            with self.subTest(seed=seed):
                built = [outcome(lambda: Batch(None, request, expected)),
                         outcome(lambda: Prefix(None, request, expected))]
                self.assertEqual(built[0], built[1])
                if built[0] is not None:
                    continue
                sequence = list(calls(rng, rng.randint(1, 40)))
                new, old = Batch(None, request, expected), Prefix(None, request, expected)
                for method, arguments in sequence:
                    self.assertEqual(outcome(lambda: getattr(new, method)(**arguments)),
                                     outcome(lambda: getattr(old, method)(**arguments)),
                                     (method, arguments))
                self.assertEqual(new._operations, old._operations)
                self.assertEqual(outcome(new.request), outcome(old.request))
                # Replayed with `expected` naming exactly the touched cases, the
                # complete requests are compared too.
                # With every entry valid (an absent one counts as revision 0), which
                # rows are accepted no longer depends on `expected`.
                probe = Batch(None, request, {})
                for method, arguments in sequence:
                    outcome(lambda: getattr(probe, method)(**arguments))
                touched = {op["qualification"] for op in probe._operations}
                if not touched:
                    continue
                fixed = {name: 0 for name in touched}
                new, old = Batch(None, request, fixed), Prefix(None, request, fixed)
                for method, arguments in sequence:
                    self.assertEqual(outcome(lambda: getattr(new, method)(**arguments)),
                                     outcome(lambda: getattr(old, method)(**arguments)))
                self.assertIsNone(outcome(new.request))
                self.assertEqual(new.request(), old.request())
                completed[0] += 1
        self.assertGreater(completed[0], 20)  # Complete requests really were compared.

    def test_the_request_is_the_same_bytes_as_a_parsed_file(self):
        batch = Batch(None, "req", {CASES[0]: 2, CASES[1]: GOOD_FIELDS})
        batch.record(qualification=CASES[0], gate="unit", outcome="passed", messages=["a"])
        batch.reset(qualification=CASES[1], gates=["unit"], reason="flaky",
                    expected_epochs={"unit": 0})
        batch.finish(qualification=CASES[0], ticket=TICKET, outcome="failed",
                     files=["/abs/log.txt"])
        raw = json.dumps(batch.request()).encode()
        self.assertEqual(batches.to_json(batches.parse_request(raw)), batch.request())


class Admissions(unittest.TestCase):
    def count(self, operations):
        real = batches.parse_operation
        seen = [0]

        def counted(raw, index):
            seen[0] += 1
            return real(raw, index)

        batch = Batch(None, "req", {name: 0 for name in CASES})
        with mock.patch.object(batches, "parse_operation", counted):
            for index in range(operations):
                batch.record(qualification=CASES[index % len(CASES)], gate="unit",
                             outcome="passed", messages=[f"result {index}"])
            built = seen[0]
            batch.request()
        return built, seen[0] - built

    def test_each_operation_is_admitted_once_while_building(self):
        for operations in (100, 300, 900):
            with self.subTest(operations=operations):
                # One admission per row, and one full parse of the final request.
                self.assertEqual(self.count(operations), (operations, operations))


if __name__ == "__main__":
    unittest.main()
