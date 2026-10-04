"""G05.1 integration: one complete multi-attempt qualification, stored and inspected."""

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.actions import ActionDescriptor, prepare_action
from ledgislate.domain.cases import CaseBook, close_case, open_case
from ledgislate.domain.contracts import Candidate, Gate, Projection, Qualification
from ledgislate.domain.errors import Conflict, InvalidRequest, NotReady
from ledgislate.domain.history import audit, history, results_of
from ledgislate.domain.identity import canonical_json, new_id
from ledgislate.domain.provenance import Origin, issue_execution_receipt
from ledgislate.domain.readiness import assess
from ledgislate.domain.results import EvidenceRef, record_result, select_result
from ledgislate.domain.satisfaction import Decision, decide
from ledgislate.domain.tickets import attempt_event, issue_ticket
from ledgislate.services.policy import create_qualification
from ledgislate.storage.cases import load_cases, save_cases
from ledgislate.storage.evidence import capture_message
from ledgislate.storage.files import create_root
from ledgislate.storage.inspection import evidence_ref
from test_policy_revisions import gate, profile
from test_qualification_cases import MAIN

CASE = new_id("qualification", b"\x09" * 16)
SOURCE = (gate("build", evidence={"accept": ["execution"]})
          + gate("unit", consumes=["build"], evidence={"accept": ["execution"]})
          + gate("docs", satisfaction=["waiver"]) + gate("review", requires=["unit"])
          + profile(("build", "unit", "docs", "review")))
INPUTS = Projection((("tree", "t1"),))


def tid(number):
    return new_id("ticket", number.to_bytes(16, "big"))


def executed(run, epoch=0):
    return Origin("captured_execution", claimed_run=run, claimed_candidate="candidate",
                  claimed_epoch=epoch, execution=issue_execution_receipt(run, "candidate", epoch))


class QualificationSequence(unittest.TestCase):
    def test_complete_multi_attempt_qualification(self):
        root = create_root(Path(tempfile.mkdtemp()).resolve() / "state")
        steps = [CaseBook()]
        empty = Qualification(str(CASE), Candidate("candidate", "content"), "unfrozen",
                              tuple(Gate(name, 0, INPUTS) for name in
                                    ("build", "unit", "docs", "review")))
        book = open_case(CaseBook(), create_qualification(empty, SOURCE, "commit"), MAIN,
                         case_id=CASE)
        log = new_id("capture", b"\x01" * 16)
        capture_message(root, log, "build ok")
        build_log = evidence_ref(root, log)
        note = EvidenceRef("cap-review", "message", "owned_original")

        def ticket(value, gate_id, number):
            return issue_ticket(value, CASE, gate_id, ticket_id=tid(number), request=f"r{number}")[0]

        # build: first attempt interrupted, second fails, third passes.
        book = ticket(book, "build", 1)
        book = attempt_event(book, CASE, tid(1), "interrupted", "runner lost")
        book = record_result(ticket(book, "build", 2), CASE, tid(2), result_id="build-fail",
                             outcome="failed", evidence=(build_log,), origin=executed("run-2"))
        state = {g.gate: g for g in assess(book, CASE, now=0).gates}
        self.assertEqual((state["build"].outcome, state["build"].ready), ("failed", False))
        book = record_result(ticket(book, "build", 3), CASE, tid(3), result_id="build-ok",
                             outcome="passed", evidence=(build_log,), origin=executed("run-3"),
                             select=False)
        with self.assertRaisesRegex(Conflict, "revision changed"):
            select_result(book, CASE, "build", "build-ok", expected_revision=0)
        book = select_result(book, CASE, "build", "build-ok",
                             expected_revision=book.get(CASE).qualification.revision)

        # unit consumes build; a manual message cannot pass an execution gate.
        book = ticket(book, "unit", 4)
        with self.assertRaisesRegex(InvalidRequest, "gate accepts execution"):
            record_result(book, CASE, tid(4), result_id="unit-manual", outcome="passed",
                          evidence=(note,), origin=Origin("manual_assertion", actor="agent"))
        book = record_result(book, CASE, tid(4), result_id="unit-ok", outcome="passed",
                             evidence=(build_log,), origin=executed("run-4"))

        # A later build result replaces the consumed one: unit is invalid, review blocked.
        book = record_result(ticket(book, "build", 5), CASE, tid(5), result_id="build-again",
                             outcome="passed", evidence=(build_log,), origin=executed("run-5"))
        book = record_result(ticket(book, "review", 6), CASE, tid(6), result_id="review-ok",
                             outcome="passed", evidence=(note,),
                             origin=Origin("manual_assertion", actor="agent"))
        state = {g.gate: g for g in assess(book, CASE, now=0).gates}
        self.assertEqual(state["unit"].applicability, "stale")
        self.assertEqual((state["review"].applicability, state["review"].ready), ("current", False))
        self.assertIn("requires:unit", state["review"].reasons)
        with self.assertRaises(NotReady):
            prepare_action(book.get(CASE).qualification, "a",
                           ActionDescriptor("git.commit", "candidate"))

        # Re-run unit against the new build, then waive docs explicitly.
        book = record_result(ticket(book, "unit", 7), CASE, tid(7), result_id="unit-again",
                             outcome="passed", evidence=(build_log,), origin=executed("run-7"))
        self.assertFalse(assess(book, CASE, now=0).ready)
        q = book.get(CASE).qualification
        book = decide(book, CASE, Decision("waive-docs", "waiver", "docs", 0, q.policy_id,
                                           "docs follow in a separate change", "agent"))
        result = assess(book, CASE, now=0, evidence={str(log): "owned_original"})
        self.assertTrue(result.ready)
        self.assertEqual({g.gate: g.satisfied_by for g in result.gates},
                         {"build": "passed", "unit": "passed", "docs": "waived",
                          "review": "passed"})
        self.assertFalse(assess(book, CASE, now=0, evidence={str(log): "withdrawn"}).ready)

        # Persist, close for an action and inspect the complete history.
        steps.append(book)
        closed = close_case(book, CASE, action_id="commit-1",
                            expected_revision=book.get(CASE).qualification.revision)
        steps.append(closed)
        for number, (before, after) in enumerate(zip(steps, steps[1:]), start=1):
            save_cases(root, before, after, operation=new_id("operation", number.to_bytes(16, "big")),
                       generation=new_id("generation", number.to_bytes(16, "big")),
                       request=canonical_json({"step": number}))
        stored = load_cases(root).get(CASE)
        self.assertEqual(stored, closed.get(CASE))
        self.assertEqual(audit(stored), ())
        builds = results_of(stored, "build")
        self.assertEqual([(e.subject, dict(e.facts)["outcome"]) for e in builds],
                         [("build-fail", "failed"), ("build-ok", "passed"),
                          ("build-again", "passed")])
        events = history(stored)
        self.assertIn(("event", "interrupted"), next(e for e in events if e.kind == "attempt"
                                                     and e.subject == str(tid(1))
                                                     and ("event", "interrupted") in e.facts).facts)
        self.assertEqual(next(e for e in events if e.kind == "action_use").facts,
                         (("results", "build-again,unit-again,review-ok"),))
        self.assertEqual(stored.state, "closed_finalized")
        with self.assertRaises(Conflict):
            issue_ticket(load_cases(root), CASE, "docs", ticket_id=tid(9), request="r9")


if __name__ == "__main__":
    unittest.main()
