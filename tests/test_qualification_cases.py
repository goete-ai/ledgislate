"""Qualification cases: lifecycle, selection per context and stored history."""

from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.cases import (CaseBook, archive_case, close_case, context_name,
                                     mark_unresolved, open_case, resolve_case, select_case)
from ledgislate.domain.codec import decode, encode
from ledgislate.domain.contracts import (Candidate, Gate, Projection, Qualification, Result,
                                         evaluate, record, reset)
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import canonical_json, new_id, parse_canonical
from ledgislate.domain.policy import Narrowing, ScopeDecision
from ledgislate.domain.repositories import ContextKey
from ledgislate.services.policy import create_qualification, propose_refresh
from ledgislate.storage.cases import load_cases, save_cases
from ledgislate.storage.files import create_root
from test_policy_revisions import BASE, gate, profile

INPUTS = Projection((("source", "bytes-1"),))
MAIN = ContextKey(new_id("repository", bytes(16)), new_id("worktree", bytes(16)), "/r/.git/index")
LINKED = ContextKey(MAIN.repository, new_id("worktree", b"\x01" * 16), "/r/.git/worktrees/l/index")
SCRIPT = "none:release-artifacts"


def qid(number):
    return new_id("qualification", number.to_bytes(16, "big"))


def fresh(number, source=BASE, rows=("unit", "integration")):
    empty = Qualification(str(qid(number)), Candidate("candidate", "content"), "unfrozen",
                          tuple(Gate(name, 0, INPUTS) for name in rows))
    return create_qualification(empty, source, "commit")


class Lifecycle(unittest.TestCase):
    def test_cases_are_selected_per_context_and_never_shared(self):
        book = open_case(CaseBook(), fresh(1), MAIN, case_id=qid(1))
        book = open_case(book, fresh(2), LINKED, case_id=qid(2))
        book = open_case(book, fresh(3), MAIN, case_id=qid(3), select=False)
        self.assertEqual((book.current(MAIN).id, book.current(LINKED).id), (qid(1), qid(2)))
        book = select_case(book, MAIN, qid(3))
        self.assertEqual((book.current(MAIN).id, book.current(LINKED).id), (qid(3), qid(2)))
        with self.assertRaisesRegex(Conflict, "context it belongs to"):
            select_case(book, LINKED, qid(1))
        self.assertEqual([c.id for c in book.history(MAIN)], [qid(1), qid(3)])

    def test_repeated_creation_conflicts_and_needs_a_fresh_qualification(self):
        book = open_case(CaseBook(), fresh(1), MAIN, case_id=qid(1))
        with self.assertRaisesRegex(Conflict, "already exists"):
            open_case(book, fresh(1), MAIN, case_id=qid(1))
        passed = record(fresh(2), Result("r", "unit", "candidate", 0, "passed", INPUTS,
                                         contract=dict(fresh(2).policy.contracts)["unit"]))
        with self.assertRaisesRegex(InvalidRequest, "fresh, open qualification"):
            open_case(book, passed, MAIN, case_id=qid(2))
        unfrozen = Qualification(str(qid(3)), Candidate("c", "x"), "p", ())
        with self.assertRaisesRegex(InvalidRequest, "frozen policy"):
            open_case(book, unfrozen, MAIN, case_id=qid(3))
        with self.assertRaisesRegex(InvalidRequest, "case ID and its qualification ID"):
            open_case(book, fresh(4), MAIN, case_id=qid(5))

    def test_closing_without_an_action_is_abandonment(self):
        book = open_case(CaseBook(), fresh(1), MAIN, case_id=qid(1))
        abandoned = close_case(book, qid(1), reason="superseded by a new approach",
                               expected_revision=0)
        case = abandoned.get(qid(1))
        self.assertEqual((case.state, case.closing, abandoned.current(MAIN)),
                         ("abandoned", (("reason", "superseded by a new approach"),), None))
        finalized = close_case(book, qid(1), action_id="action-7", expected_revision=0)
        self.assertEqual(finalized.get(qid(1)).state, "closed_finalized")
        for arguments in ({}, {"action_id": "a", "reason": "r"}, {"reason": " "}):
            with self.assertRaises(InvalidRequest):
                close_case(book, qid(1), expected_revision=0, **arguments)
        with self.assertRaisesRegex(Conflict, "revision changed"):
            close_case(book, qid(1), reason="r", expected_revision=5)
        with self.assertRaisesRegex(Conflict, "already abandoned"):
            close_case(abandoned, qid(1), reason="again", expected_revision=0)

    def test_closed_cases_cannot_be_reset_selected_or_refreshed_in_place(self):
        book = close_case(open_case(CaseBook(), fresh(1), MAIN, case_id=qid(1)), qid(1),
                          action_id="action-7", expected_revision=0)
        closed = book.get(qid(1)).qualification
        with self.assertRaisesRegex(Conflict, "explicit successor"):
            reset(closed, ("unit",), reason="rerun", expected_revision=closed.revision)
        with self.assertRaises(Conflict):
            record(closed, Result("r", "unit", "candidate", 0, "passed", INPUTS))
        with self.assertRaises(Conflict):
            propose_refresh(closed, gate("unit") + profile(("unit",)), reason="r",
                            expected_revision=closed.revision, expected_policy_id=closed.policy.id,
                            scope_decision=ScopeDecision("x", (Narrowing("gate_removed",
                                                                         "integration"),)))
        with self.assertRaisesRegex(Conflict, "open a successor"):
            select_case(book, MAIN, qid(1))
        successor = open_case(book, fresh(2), MAIN, case_id=qid(2), origin=qid(1))
        self.assertEqual((successor.get(qid(2)).origin, successor.current(MAIN).id),
                         (qid(1), qid(2)))

    def test_unresolved_and_archived_cases(self):
        book = mark_unresolved(open_case(CaseBook(), fresh(1), MAIN, case_id=qid(1)), qid(1),
                               action_id="action-7")
        self.assertEqual((book.get(qid(1)).state, book.current(MAIN)), ("unresolved", None))
        with self.assertRaisesRegex(Conflict, "only settled cases"):
            archive_case(book, qid(1))
        resolved = resolve_case(book, qid(1), finalized=False, reason="commit was never made")
        self.assertEqual(resolved.get(qid(1)).state, "abandoned")
        archived = archive_case(resolved, qid(1))
        self.assertEqual(archived.history(MAIN), ())
        self.assertEqual([c.id for c in archived.history(MAIN, archived=True)], [qid(1)])
        self.assertEqual(archived.get(qid(1)).qualification, resolved.get(qid(1)).qualification)
        with self.assertRaises(Conflict):
            archive_case(open_case(CaseBook(), fresh(2), MAIN, case_id=qid(2)), qid(2))

    def test_explicit_non_git_cases_and_empty_profiles(self):
        empty_forbidden = profile(())
        empty_allowed = profile((), allow_empty=True)
        forbidden = fresh(1, empty_forbidden, ())
        allowed = fresh(2, empty_allowed, ())
        book = open_case(CaseBook(), forbidden, SCRIPT, case_id=qid(1))
        book = open_case(book, allowed, "none:other-script", case_id=qid(2))
        self.assertFalse(evaluate(book.current(SCRIPT).qualification).ready)
        self.assertTrue(evaluate(book.current("none:other-script").qualification).ready)
        for bad in ("none:", "release", 7):
            with self.assertRaises(InvalidRequest):
                context_name(bad)


class Storage(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-cases-")
        self.addCleanup(temporary.cleanup)
        self.root = create_root(Path(temporary.name).resolve() / "state")
        self.number = 0

    def save(self, before, after):
        self.number += 1
        number = self.number.to_bytes(16, "big")
        return save_cases(self.root, before, after, operation=new_id("operation", number),
                          generation=new_id("generation", number),
                          request=canonical_json({"step": self.number}))

    def test_case_history_round_trips_through_generations(self):
        refreshed = fresh(3)
        refreshed = propose_refresh(refreshed, gate("unit", text="Stricter.") + gate("integration")
                                    + profile(("unit", "integration")), reason="stricter",
                                    expected_revision=0, expected_policy_id=refreshed.policy.id)
        refreshed = reset(record(refreshed, Result(
            "r1", "unit", "candidate", 0, "failed", INPUTS,
            contract=dict(refreshed.policy.contracts)["unit"])), ("integration",),
            reason="flaky", expected_revision=2)
        steps = [CaseBook()]
        steps.append(open_case(steps[-1], fresh(1), MAIN, case_id=qid(1)))
        steps.append(open_case(steps[-1], fresh(2), LINKED, case_id=qid(2)))
        steps.append(close_case(steps[-1], qid(1), reason="abandoned", expected_revision=0))
        steps.append(archive_case(steps[-1], qid(1)))
        steps.append(replace(steps[-1], cases=steps[-1].cases + (
            replace(steps[-1].get(qid(2)), id=qid(3), context=context_name(SCRIPT),
                    qualification=refreshed),)))
        for before, after in zip(steps, steps[1:]):
            self.save(before, after)
            self.assertEqual(load_cases(self.root), after)
        loaded = load_cases(self.root).get(qid(3)).qualification
        self.assertEqual(loaded, refreshed)
        self.assertEqual((loaded.policy_events, loaded.reset_events, loaded.results),
                         (refreshed.policy_events, refreshed.reset_events, refreshed.results))
        self.assertEqual(evaluate(loaded), evaluate(refreshed))

    def test_stale_books_and_retries(self):
        first = open_case(CaseBook(), fresh(1), MAIN, case_id=qid(1))
        receipt = self.save(CaseBook(), first)
        self.number -= 1
        self.assertTrue(self.save(CaseBook(), first).replayed)
        self.assertEqual(receipt.pointer.sequence, 1)
        second = open_case(CaseBook(), fresh(2), MAIN, case_id=qid(2))
        with self.assertRaisesRegex(InvalidRequest, "cases changed since"):
            self.save(CaseBook(), second)
        self.assertEqual(load_cases(self.root), first)

    def test_codec_refuses_unknown_and_malformed_values(self):
        value = encode(fresh(1))
        self.assertEqual(decode(parse_canonical(canonical_json(value))), fresh(1))
        for bad in ({"$type": "Popen"}, {"$type": "Gate", "id": "x", "shell": "rm"},
                    {"$type": "Gate", "id": "x"}, {"$bytes": "zz"}, 1.5):
            with self.assertRaises(InvalidRequest):
                decode(bad)
        tampered = dict(value, policy_id="sha256:" + "0" * 64)
        with self.assertRaises(InvalidRequest):
            decode(tampered)
        with self.assertRaises(InvalidRequest):
            encode(object())


if __name__ == "__main__":
    unittest.main()
