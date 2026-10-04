"""Waivers, not-applicable decisions and applicability predicates."""

from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.cases import CaseBook, open_case
from ledgislate.domain.contracts import Projection, reset
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import canonical_json, new_id
from ledgislate.domain.policy import Narrowing
from ledgislate.domain.provenance import Origin
from ledgislate.domain.results import EvidenceRef, record_result
from ledgislate.domain.satisfaction import (Decision, PredicateFact, decide, ready,
                                            record_predicate, revoke, satisfaction)
from ledgislate.domain.tickets import issue_ticket
from ledgislate.services.policy import capture_policy, preview_refresh
from ledgislate.storage.cases import load_cases, save_cases
from ledgislate.storage.files import create_root
from test_policy_revisions import gate, profile
from test_qualification_cases import MAIN, fresh, qid
from test_qualification_tickets import tid

CASE = qid(1)
SOURCE = (gate("unit") + gate("docs", satisfaction=["waiver"])
          + gate("windows", satisfaction=["not_applicable"]) + profile(("unit", "docs", "windows")))
NOW = 1_000


def book(source=SOURCE, rows=("unit", "docs", "windows")):
    return open_case(CaseBook(), fresh(1, source, rows), MAIN, case_id=CASE)


def decision(value, kind, gate_id, number=1, **changes):
    q = value.get(CASE).qualification
    epoch = next(g.epoch for g in q.gates if g.id == gate_id)
    return Decision(**{"id": f"d{number}", "kind": kind, "gate": gate_id, "epoch": epoch,
                       "policy_id": q.policy_id, "reason": "not needed here", "actor": "agent",
                       **changes})


def passed(value, gate_id, number):
    value = issue_ticket(value, CASE, gate_id, ticket_id=tid(number), request=f"r{number}")[0]
    return record_result(value, CASE, tid(number), result_id=f"res{number}", outcome="passed",
                         evidence=(EvidenceRef("cap", "message", "owned_original"),),
                         origin=Origin("manual_assertion", actor="agent"))


def states(value, now=NOW):
    return {row.gate: row.state for row in satisfaction(value, CASE, now=now)}


class Decisions(unittest.TestCase):
    def test_waived_and_not_applicable_are_reported_as_themselves(self):
        value = passed(book(), "unit", 1)
        value = decide(value, CASE, decision(value, "waiver", "docs", 1))
        value = decide(value, CASE, decision(value, "not_applicable", "windows", 2))
        self.assertEqual(states(value), {"unit": "passed", "docs": "waived",
                                         "windows": "not_applicable"})
        self.assertTrue(ready(value, CASE, now=NOW))
        rows = {row.gate: row.by for row in satisfaction(value, CASE, now=NOW)}
        self.assertEqual(rows, {"unit": "res1", "docs": "d1", "windows": "d2"})

    def test_forbidden_policy_and_all_required_profiles(self):
        value = book()
        for kind, gate_id in (("waiver", "unit"), ("not_applicable", "unit"),
                              ("not_applicable", "docs"), ("waiver", "windows")):
            with self.subTest(kind=kind, gate=gate_id):
                with self.assertRaisesRegex(Conflict, f"does not permit a {kind}"):
                    decide(value, CASE, decision(value, kind, gate_id))
        self.assertFalse(ready(value, CASE, now=NOW))
        strict = book(gate("a") + gate("b") + profile(("a", "b")), ("a", "b"))
        for gate_id in ("a", "b"):
            with self.assertRaises(Conflict):
                decide(strict, CASE, decision(strict, "waiver", gate_id))

    def test_expiry_and_revocation(self):
        value = passed(book(), "unit", 1)
        value = decide(value, CASE, decision(value, "waiver", "docs", 1, expires=NOW + 10))
        value = decide(value, CASE, decision(value, "not_applicable", "windows", 2))
        self.assertTrue(ready(value, CASE, now=NOW + 9))
        self.assertEqual(states(value, NOW + 10)["docs"], "unsatisfied")
        self.assertFalse(ready(value, CASE, now=NOW + 10))
        revoked = revoke(value, CASE, "d2", "Windows support is back in scope")
        self.assertEqual(states(revoked)["windows"], "unsatisfied")
        with self.assertRaises(Conflict):
            revoke(revoked, CASE, "d2", "again")
        with self.assertRaises(InvalidRequest):
            revoke(revoked, CASE, "d9", "unknown")

    def test_manual_reset_clears_decisions(self):
        value = decide(book(), CASE, decision(book(), "waiver", "docs", 1))
        self.assertEqual(states(value)["docs"], "waived")
        q = value.get(CASE).qualification
        value = value.__class__((replace(value.get(CASE), qualification=reset(
            q, ("docs",), reason="redo docs", expected_revision=q.revision)),), value.selected)
        self.assertEqual(states(value)["docs"], "unsatisfied")
        with self.assertRaisesRegex(Conflict, "current epoch"):
            decide(value, CASE, decision(value, "waiver", "docs", 2, epoch=0))
        value = decide(value, CASE, decision(value, "waiver", "docs", 3))
        self.assertEqual(states(value)["docs"], "waived")

    def test_predicates_are_fresh_policy_facts_not_retained_clearance(self):
        value = book()
        q = value.get(CASE).qualification
        windows = next(g for g in q.gates if g.id == "windows")
        fact = PredicateFact("windows", "no-windows-sources", windows.epoch, windows.projection,
                             False)
        value = record_predicate(value, CASE, fact)
        self.assertEqual(states(value)["windows"], "not_applicable")
        # A changed predicate input invalidates the old evaluation.
        changed = Projection((("source", "windows-file-added"),))
        moved = value.__class__((replace(value.get(CASE), qualification=replace(
            q, gates=tuple(replace(g, projection=changed) if g.id == "windows" else g
                           for g in q.gates))),), value.selected)
        self.assertEqual(states(moved)["windows"], "unsatisfied")
        # After a reset the old evaluation does not count; a fresh one that is
        # still false reports not applicable again.
        q = value.get(CASE).qualification
        reset_book = value.__class__((replace(value.get(CASE), qualification=reset(
            q, ("windows",), reason="re-evaluate", expected_revision=q.revision)),), value.selected)
        self.assertEqual(states(reset_book)["windows"], "unsatisfied")
        again = record_predicate(reset_book, CASE, replace(fact, epoch=1))
        self.assertEqual(states(again)["windows"], "not_applicable")
        applies = record_predicate(again, CASE, replace(fact, epoch=1, applies=True))
        self.assertEqual(states(applies)["windows"], "unsatisfied")
        with self.assertRaisesRegex(Conflict, "does not permit"):
            record_predicate(value, CASE, replace(fact, gate="docs"))

    def test_stale_policy_revision_and_invalid_decisions(self):
        value = book()
        with self.assertRaisesRegex(Conflict, "policy revision"):
            decide(value, CASE, decision(value, "waiver", "docs", policy_id="sha256:" + "0" * 64))
        with self.assertRaises(InvalidRequest):
            decision(value, "pass", "docs")
        for changes in ({"reason": " "}, {"epoch": -1}, {"expires": "soon"}):
            with self.assertRaises(InvalidRequest):
                decision(value, "waiver", "docs", **changes)
        value = decide(value, CASE, decision(value, "waiver", "docs"))
        with self.assertRaisesRegex(Conflict, "already exists"):
            decide(value, CASE, decision(value, "waiver", "docs"))

    def test_widening_satisfaction_is_a_scope_narrowing(self):
        old = capture_policy(gate("unit") + profile(("unit",)), "commit")
        value = open_case(CaseBook(), fresh(2, gate("unit") + profile(("unit",)), ("unit",)),
                          MAIN, case_id=qid(2))
        change = preview_refresh(value.get(qid(2)).qualification,
                                 gate("unit", satisfaction=["waiver"]) + profile(("unit",)))
        self.assertEqual(change.narrowings, (Narrowing("satisfaction_widened", "unit"),))
        self.assertNotEqual(old.id, capture_policy(gate("unit", satisfaction=["waiver"])
                                                   + profile(("unit",)), "commit").id)

    def test_decisions_persist(self):
        root = create_root(Path(tempfile.mkdtemp()).resolve() / "state")
        value = decide(book(), CASE, decision(book(), "waiver", "docs", expires=NOW))
        value = revoke(value, CASE, "d1", "changed mind")
        q = value.get(CASE).qualification
        w = next(g for g in q.gates if g.id == "windows")
        value = record_predicate(value, CASE, PredicateFact("windows", "p", 0, w.projection, False))
        save_cases(root, CaseBook(), value, operation=new_id("operation", bytes(16)),
                   generation=new_id("generation", bytes(16)), request=canonical_json({"s": 1}))
        self.assertEqual(load_cases(root), value)


if __name__ == "__main__":
    unittest.main()
