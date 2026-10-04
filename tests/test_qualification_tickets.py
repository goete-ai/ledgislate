"""Run tickets: epoch-bound attempts that never clear a gate by themselves."""

from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.cases import CaseBook, close_case, open_case
from ledgislate.domain.contracts import evaluate, reset
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import canonical_json, new_id
from ledgislate.domain.tickets import attempt_event, issue_ticket, record_ticket_result
from ledgislate.storage.cases import load_cases, save_cases
from ledgislate.storage.files import create_root
from test_policy_revisions import gate, profile
from test_qualification_cases import MAIN, fresh, qid

CASE = qid(1)
SOURCE = gate("build") + gate("test", consumes=["build"]) + profile(("build", "test"))


def tid(number):
    return new_id("ticket", number.to_bytes(16, "big"))


def book():
    return open_case(CaseBook(), fresh(1, SOURCE, ("build", "test")), MAIN, case_id=CASE)


def states(value):
    return {g.gate_id: (g.outcome, g.applicability, g.ready)
            for g in evaluate(value.get(CASE).qualification).gates}


class Tickets(unittest.TestCase):
    def test_a_ticket_captures_the_attempt_and_does_not_clear_the_gate(self):
        value, ticket = issue_ticket(book(), CASE, "build", ticket_id=tid(1), request="req-1",
                                     environment=(("python", "3.14"),))
        case = value.get(CASE)
        gate_row = next(g for g in case.qualification.gates if g.id == "build")
        self.assertEqual((ticket.gate, ticket.epoch, ticket.contract, ticket.projection,
                          ticket.candidate, ticket.qualification),
                         ("build", 0, gate_row.contract, gate_row.projection, "candidate",
                          str(CASE)))
        self.assertEqual(states(value)["build"], (None, "missing", False))
        self.assertEqual(case.attempts, ((str(tid(1)), "started", ""),))
        self.assertEqual(case.qualification, book().get(CASE).qualification)

    def test_reset_between_start_and_finish_prevents_clearance(self):
        value, _ = issue_ticket(book(), CASE, "build", ticket_id=tid(1), request="r1")
        q = value.get(CASE).qualification
        value = value.__class__((replace(value.get(CASE), qualification=reset(
            q, ("build",), reason="flaky runner", expected_revision=q.revision)),), value.selected)
        late = record_ticket_result(value, CASE, tid(1), result_id="late", outcome="passed")
        self.assertEqual(states(late)["build"], (None, "missing", False))
        self.assertIn("late", [r.id for r in late.get(CASE).qualification.results])
        value, fresh_ticket = issue_ticket(late, CASE, "build", ticket_id=tid(2), request="r2")
        self.assertEqual(fresh_ticket.epoch, 1)
        cleared = record_ticket_result(value, CASE, tid(2), result_id="new", outcome="passed")
        self.assertEqual(states(cleared)["build"], ("passed", "current", True))

    def test_concurrent_attempts_and_result_arrival_order(self):
        value, _ = issue_ticket(book(), CASE, "build", ticket_id=tid(1), request="r1")
        value, _ = issue_ticket(value, CASE, "build", ticket_id=tid(2), request="r2")
        # The second attempt finishes first and passes; the first then fails.
        value = record_ticket_result(value, CASE, tid(2), result_id="second", outcome="passed")
        self.assertEqual(states(value)["build"], ("passed", "current", True))
        value = record_ticket_result(value, CASE, tid(1), result_id="first", outcome="failed",
                                     select=False)
        # A relevant failure on the same inputs is never hidden behind the pass.
        self.assertEqual(states(value)["build"], ("failed", "current", False))

    def test_consumed_prerequisites_are_bound_at_issue(self):
        with self.assertRaisesRegex(Conflict, "no selected result to bind"):
            issue_ticket(book(), CASE, "test", ticket_id=tid(1), request="r")
        value, _ = issue_ticket(book(), CASE, "build", ticket_id=tid(1), request="r1")
        value = record_ticket_result(value, CASE, tid(1), result_id="build-1", outcome="passed")
        value, ticket = issue_ticket(value, CASE, "test", ticket_id=tid(2), request="r2")
        self.assertEqual([(s.gate_id, s.result_id, s.epoch) for s in ticket.consumed],
                         [("build", "build-1", 0)])
        value, _ = issue_ticket(value, CASE, "build", ticket_id=tid(3), request="r3")
        value = record_ticket_result(value, CASE, tid(3), result_id="build-2", outcome="passed")
        value = record_ticket_result(value, CASE, tid(2), result_id="test-1", outcome="passed")
        # The test ran against build-1, which is no longer the selected build.
        self.assertEqual(states(value)["test"][1], "stale")

    def test_reused_request_ids_and_unknown_tickets(self):
        value, first = issue_ticket(book(), CASE, "build", ticket_id=tid(1), request="r1")
        again, same = issue_ticket(value, CASE, "build", ticket_id=tid(1), request="r1")
        self.assertIs(again, value)
        self.assertEqual(same, first)
        with self.assertRaisesRegex(Conflict, "different request"):
            issue_ticket(value, CASE, "build", ticket_id=tid(1), request="other")
        with self.assertRaisesRegex(InvalidRequest, "epoch is unknown"):
            record_ticket_result(value, CASE, tid(9), result_id="x", outcome="passed")
        with self.assertRaisesRegex(InvalidRequest, "unknown gate"):
            issue_ticket(value, CASE, "lint", ticket_id=tid(2), request="r")
        closed = close_case(value, CASE, reason="stop", expected_revision=0)
        with self.assertRaisesRegex(Conflict, "need an open case"):
            issue_ticket(closed, CASE, "build", ticket_id=tid(3), request="r")

    def test_interruption_is_recorded_without_a_result(self):
        value, _ = issue_ticket(book(), CASE, "build", ticket_id=tid(1), request="r1")
        value = attempt_event(value, CASE, tid(1), "interrupted", "runner killed by SIGTERM")
        case = value.get(CASE)
        self.assertEqual(case.attempts[-1], (str(tid(1)), "interrupted", "runner killed by SIGTERM"))
        self.assertEqual(case.qualification.results, ())
        for event in ("passed", "started"):
            with self.assertRaises(InvalidRequest):
                attempt_event(value, CASE, tid(1), event)
        with self.assertRaises(InvalidRequest):
            attempt_event(value, CASE, tid(9), "cancelled")

    def test_tickets_and_attempts_persist(self):
        root = create_root(Path(tempfile.mkdtemp()).resolve() / "state")
        value, _ = issue_ticket(book(), CASE, "build", ticket_id=tid(1), request="r1",
                                environment=(("os", "darwin"),))
        value = attempt_event(value, CASE, tid(1), "cancelled", "user stopped it")
        save_cases(root, CaseBook(), value, operation=new_id("operation", bytes(16)),
                   generation=new_id("generation", bytes(16)), request=canonical_json({"s": 1}))
        self.assertEqual(load_cases(root), value)


if __name__ == "__main__":
    unittest.main()
