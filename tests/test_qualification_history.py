"""Case history: recorded facts, labels, paging and current/history audits."""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.cases import close_case
from ledgislate.domain.contracts import Result, record
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.history import audit, history, page, results_of
from ledgislate.domain.identity import canonical_json, new_id
from ledgislate.domain.satisfaction import Decision, decide, revoke
from ledgislate.domain.tickets import attempt_event
from ledgislate.storage.cases import load_cases, save_cases
from ledgislate.storage.files import create_root
from test_policy_revisions import gate, profile
from test_qualification_readiness import CASE, MANUAL, Runner, book
from test_qualification_tickets import tid

SOURCE = gate("unit") + gate("docs", satisfaction=["waiver"]) + profile(("unit", "docs"))


def kinds(events):
    return [e.kind for e in events]


class History(unittest.TestCase):
    def scenario(self):
        run = Runner(book(SOURCE, ("unit", "docs"))).pass_("unit", capture="same-log")
        run.reset("unit").pass_("unit", capture="same-log")
        q = run.value.get(CASE).qualification
        run.value = decide(run.value, CASE, Decision("w1", "waiver", "docs", 0, q.policy_id,
                                                     "later", "agent"))
        run.value = revoke(run.value, CASE, "w1", "needed after all")
        run.value = decide(run.value, CASE, Decision("w2", "waiver", "docs", 0, q.policy_id,
                                                     "deferred", "agent"))
        run.value = attempt_event(run.value, CASE, tid(1), "interrupted", "late SIGTERM")
        return run

    def test_successes_remain_inspectable_after_reset_and_identical_messages_stay_distinct(self):
        case = self.scenario().value.get(CASE)
        results = results_of(case, "unit")
        self.assertEqual([(e.subject, dict(e.facts)["epoch"], dict(e.facts)["outcome"])
                          for e in results], [("unit-1", "0", "passed"), ("unit-2", "1", "passed")])
        self.assertEqual({dict(e.facts)["evidence"] for e in results}, {"same-log"})
        events = history(case)
        self.assertEqual(kinds(events).count("reset"), 1)
        self.assertEqual([e.subject for e in events if e.kind == "decision"], ["w1", "w2"])
        self.assertEqual([e.subject for e in events if e.kind == "revocation"], ["w1"])
        self.assertIn(("detail", "late SIGTERM"), next(e for e in events
                                                      if e.kind == "attempt"
                                                      and dict(e.facts)["event"] ==
                                                      "interrupted").facts)
        self.assertTrue(all(e.basis == "recorded" for e in events if e.kind != "selection"))
        self.assertEqual({e.basis for e in events if e.kind == "selection"}, {"derived"})

    def test_missing_provenance_is_unknown_and_messages_never_become_runs(self):
        run = Runner(book(SOURCE, ("unit", "docs"))).pass_("unit")
        q = run.value.get(CASE).qualification
        legacy = record(q, Result("legacy", "docs", "candidate", 0, "passed",
                                  next(g for g in q.gates if g.id == "docs").projection,
                                  contract=dict(q.policy.contracts)["docs"]),
                        expected_revision=q.revision)
        case = replace(run.value.get(CASE), qualification=legacy)
        facts = {e.subject: dict(e.facts) for e in history(case) if e.kind == "result"}
        self.assertEqual(facts["legacy"]["provenance"], "unknown")
        self.assertNotIn("evidence", facts["legacy"])
        self.assertEqual(facts["unit-1"]["provenance"], "manual_assertion")
        self.assertTrue(all(e.revision is None for e in history(case) if e.kind == "result"))

    def test_action_use_links_are_immutable_history(self):
        run = Runner(book(SOURCE, ("unit", "docs"))).pass_("unit").pass_("docs")
        closed = close_case(run.value, CASE, action_id="commit-abc",
                            expected_revision=run.value.get(CASE).qualification.revision)
        case = closed.get(CASE)
        self.assertEqual(case.action_uses, (("commit-abc", ("unit-1", "docs-2")),))
        events = history(case)
        self.assertEqual(next(e for e in events if e.kind == "action_use").facts,
                         (("results", "unit-1,docs-2"),))
        self.assertEqual(events[-1].kind, "selection")
        self.assertIn("closure", kinds(events))
        with self.assertRaises(FrozenInstanceError):
            events[0].kind = "x"

    def test_paging_does_not_change_the_full_history(self):
        events = history(self.scenario().value.get(CASE))
        pages = [page(events, offset=start, limit=3) for start in range(0, len(events), 3)]
        self.assertEqual(tuple(e for chunk in pages for e in chunk), events)
        for arguments in ({"offset": -1}, {"limit": 0}, {"limit": "5"}):
            with self.assertRaises(InvalidRequest):
                page(events, **arguments)

    def test_audit_detects_current_history_disagreement(self):
        run = self.scenario()
        case = run.value.get(CASE)
        self.assertEqual(audit(case), ())
        broken = replace(case, attempts=case.attempts + (("tkt_" + "f" * 32, "cancelled", ""),),
                         action_uses=(("act", ("ghost",)),))
        self.assertEqual(audit(broken), (
            "attempt event for unknown ticket tkt_" + "f" * 32,
            "action act used unrecorded result ghost"))

    def test_history_of_a_stored_case_is_detached(self):
        root = create_root(Path(tempfile.mkdtemp()).resolve() / "state")
        run = self.scenario()
        from ledgislate.domain.cases import CaseBook
        save_cases(root, CaseBook(), run.value, operation=new_id("operation", bytes(16)),
                   generation=new_id("generation", bytes(16)), request=canonical_json({"s": 1}))
        events = history(load_cases(root).get(CASE))
        self.assertEqual(events, history(run.value.get(CASE)))
        later = Runner(run.value)
        later.number = 50  # Continue numbering after the scenario's tickets.
        later.pass_("unit")
        self.assertNotEqual(history(later.value.get(CASE)), events)
        self.assertEqual(history(load_cases(root).get(CASE)), events)


if __name__ == "__main__":
    unittest.main()
