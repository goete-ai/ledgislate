"""Results with evidence, provenance and explicit, non-laundering selection."""

from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.cases import CaseBook, open_case, refresh_candidate
from ledgislate.domain.contracts import Projection, evaluate
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import canonical_json, new_id
from ledgislate.domain.provenance import Origin, issue_execution_receipt, origin_from_request
from ledgislate.domain.results import EvidenceRef, record_result, select_result
from ledgislate.domain.tickets import issue_ticket
from ledgislate.storage.cases import load_cases, save_cases
from ledgislate.storage.evidence import capture_message
from ledgislate.storage.files import create_root
from ledgislate.storage.inspection import evidence_ref
from test_policy_revisions import gate, profile
from test_qualification_cases import MAIN, fresh, qid
from test_qualification_tickets import tid

CASE = qid(1)
SOURCE = (gate("unit", evidence={"accept": ["execution"]}) + gate("review")
          + gate("report", evidence={"accept": ["file"]}) + profile(("unit", "review", "report")))
MANUAL = Origin("manual_assertion", actor="agent")
FILE = EvidenceRef("cap_report", "file", "owned_original")
NOTE = EvidenceRef("cap_note", "message", "owned_original")


def book():
    return open_case(CaseBook(), fresh(1, SOURCE, ("unit", "review", "report")), MAIN,
                     case_id=CASE)


def ticket(value, gate_id, number):
    return issue_ticket(value, CASE, gate_id, ticket_id=tid(number), request=f"r{number}")[0]


def executed(epoch=0):
    return Origin("captured_execution", claimed_run="run", claimed_candidate="candidate",
                  claimed_epoch=epoch, execution=issue_execution_receipt("run", "candidate", epoch))


def imported(candidate="candidate", epoch=0):
    return origin_from_request({"kind": "imported_report", "run": "ci", "candidate": candidate,
                                "epoch": epoch})


def states(value):
    return {g.gate_id: (g.outcome, g.applicability, g.ready)
            for g in evaluate(value.get(CASE).qualification).gates}


class Recording(unittest.TestCase):
    def test_passes_need_admissible_available_evidence(self):
        value = ticket(book(), "unit", 1)
        with self.assertRaisesRegex(InvalidRequest, "gate accepts execution"):
            record_result(value, CASE, tid(1), result_id="u1", outcome="passed",
                          evidence=(NOTE,), origin=MANUAL)
        with self.assertRaisesRegex(InvalidRequest, "no report was attached"):
            record_result(value, CASE, tid(1), result_id="u1", outcome="passed", evidence=(),
                          origin=executed())
        with self.assertRaisesRegex(InvalidRequest, "external_missing"):
            record_result(value, CASE, tid(1), result_id="u1", outcome="passed",
                          evidence=(EvidenceRef("cap_x", "file", "external_missing"),),
                          origin=executed())
        done = record_result(value, CASE, tid(1), result_id="u1", outcome="passed",
                             evidence=(FILE,), origin=executed())
        self.assertEqual(states(done)["unit"], ("passed", "current", True))
        self.assertEqual(done.get(CASE).evidence[0].origin.kind, "captured_execution")

    def test_manual_statements_are_allowed_where_policy_permits(self):
        value = ticket(book(), "review", 1)
        value = record_result(value, CASE, tid(1), result_id="rv", outcome="passed",
                              evidence=(NOTE,), origin=MANUAL)
        self.assertEqual(states(value)["review"], ("passed", "current", True))
        value = ticket(value, "report", 2)
        with self.assertRaisesRegex(InvalidRequest, "accepts file"):
            record_result(value, CASE, tid(2), result_id="rp", outcome="passed",
                          evidence=(NOTE,), origin=MANUAL)

    def test_incompatible_imported_evidence_is_refused(self):
        value = ticket(book(), "report", 1)
        for origin in (imported(candidate="other"), imported(epoch=3)):
            with self.assertRaisesRegex(InvalidRequest, "different candidate or epoch"):
                record_result(value, CASE, tid(1), result_id="rp", outcome="passed",
                              evidence=(FILE,), origin=origin)
        ok = record_result(value, CASE, tid(1), result_id="rp", outcome="passed",
                           evidence=(FILE,), origin=imported())
        self.assertTrue(states(ok)["report"][2])

    def test_failures_are_kept_with_whatever_evidence_exists(self):
        value = ticket(book(), "unit", 1)
        failed = record_result(value, CASE, tid(1), result_id="u1", outcome="failed",
                               evidence=(EvidenceRef("cap_log", "file", "corrupt"),),
                               origin=MANUAL)
        self.assertEqual(states(failed)["unit"], ("failed", "current", False))
        interrupted = record_result(ticket(failed, "unit", 2), CASE, tid(2), result_id="u2",
                                    outcome="interrupted", evidence=(), origin=MANUAL)
        self.assertEqual([r.outcome for r in interrupted.get(CASE).qualification.results],
                         ["failed", "interrupted"])

    def test_duplicate_requests(self):
        value = ticket(book(), "review", 1)
        once = record_result(value, CASE, tid(1), result_id="rv", outcome="passed",
                             evidence=(NOTE,), origin=MANUAL)
        self.assertIs(record_result(once, CASE, tid(1), result_id="rv", outcome="passed",
                                    evidence=(NOTE,), origin=MANUAL), once)
        with self.assertRaisesRegex(Conflict, "recorded differently"):
            record_result(once, CASE, tid(1), result_id="rv", outcome="failed",
                          evidence=(NOTE,), origin=MANUAL)


class Selecting(unittest.TestCase):
    def review_results(self, *outcomes):
        value = book()
        for number, outcome in enumerate(outcomes, start=1):
            value = ticket(value, "review", number)
            value = record_result(value, CASE, tid(number), result_id=f"rv{number}",
                                  outcome=outcome, evidence=(NOTE,), origin=MANUAL,
                                  select=False)
        return value

    def test_retry_success_after_failure_is_selectable(self):
        value = self.review_results("failed", "passed")
        value = select_result(value, CASE, "review", "rv2",
                              expected_revision=value.get(CASE).qualification.revision)
        self.assertEqual(states(value)["review"], ("passed", "current", True))

    def test_old_pass_cannot_launder_a_later_failure(self):
        value = self.review_results("passed", "failed")
        self.assertEqual(states(value)["review"], ("failed", "current", False))
        with self.assertRaisesRegex(Conflict, "later failed result rv2"):
            select_result(value, CASE, "review", "rv1",
                          expected_revision=value.get(CASE).qualification.revision)

    def test_out_of_order_completion_uses_explicit_choice_not_time(self):
        value = book()
        value = ticket(ticket(value, "review", 1), "review", 2)
        value = record_result(value, CASE, tid(2), result_id="later-ticket", outcome="passed",
                              evidence=(NOTE,), origin=MANUAL)
        value = record_result(value, CASE, tid(1), result_id="earlier-ticket", outcome="passed",
                              evidence=(NOTE,), origin=MANUAL, select=False)
        self.assertEqual(value.get(CASE).qualification.gates[1].selected, "later-ticket")
        chosen = select_result(value, CASE, "review", "earlier-ticket",
                               expected_revision=value.get(CASE).qualification.revision)
        self.assertEqual(chosen.get(CASE).qualification.gates[1].selected, "earlier-ticket")

    def test_result_for_another_candidate_is_reused_only_by_verified_applicability(self):
        value = self.review_results("passed")
        value = select_result(value, CASE, "review", "rv1",
                              expected_revision=value.get(CASE).qualification.revision)
        from ledgislate.adapters.files.workspace import capture_fileset
        work = Path(tempfile.mkdtemp())
        (work / "a").write_bytes(b"a")
        candidate = capture_fileset(new_id("candidate", b"\x05" * 16), work, ("a",))
        q = value.get(CASE).qualification
        same = tuple((g.id, g.projection) for g in q.gates)
        moved = refresh_candidate(value, CASE, candidate, same, expected_revision=q.revision)
        self.assertEqual(states(moved)["review"], ("passed", "current", True))
        self.assertEqual(moved.get(CASE).qualification.results[0].candidate_id, "candidate")
        changed = tuple((g.id, Projection((("x", "y"),))) for g in q.gates)
        other = capture_fileset(new_id("candidate", b"\x06" * 16), work, ("a",))
        stale = refresh_candidate(value, CASE, other, changed, expected_revision=q.revision)
        self.assertEqual(states(stale)["review"][1], "stale")

    def test_selection_refusals(self):
        value = self.review_results("passed")
        revision = value.get(CASE).qualification.revision
        for gate_id, result_id in (("lint", "rv1"), ("unit", "rv1"), ("review", "missing")):
            with self.assertRaises(InvalidRequest):
                select_result(value, CASE, gate_id, result_id, expected_revision=revision)
        with self.assertRaisesRegex(Conflict, "revision changed"):
            select_result(value, CASE, "review", "rv1", expected_revision=revision + 5)


class Stored(unittest.TestCase):
    def test_results_evidence_and_execution_origins_persist(self):
        root = create_root(Path(tempfile.mkdtemp()).resolve() / "state")
        capture = new_id("capture", b"\x07" * 16)
        capture_message(root, capture, "unit run log")
        ref = evidence_ref(root, capture)
        self.assertEqual((ref.kind, ref.availability), ("message", "owned_original"))
        value = record_result(ticket(book(), "unit", 1), CASE, tid(1), result_id="u1",
                              outcome="passed", evidence=(ref,), origin=executed())
        save_cases(root, CaseBook(), value, operation=new_id("operation", bytes(16)),
                   generation=new_id("generation", bytes(16)), request=canonical_json({"s": 1}))
        loaded = load_cases(root)
        self.assertEqual(loaded, value)
        self.assertEqual(loaded.get(CASE).evidence[0].origin.execution.run_id, "run")


if __name__ == "__main__":
    unittest.main()
