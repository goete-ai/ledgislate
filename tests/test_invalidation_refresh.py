"""Selective invalidation end to end: real captures, declared inputs, refresh.

This is the required witness: an integration-only edit keeps unit clearance
current and stales integration; a shared edit stales both; a new unclassified
root file leaves neither silently current.
"""

from dataclasses import replace
from pathlib import Path
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.git.staged import capture_staged
from ledgislate.domain.cases import CaseBook, open_case
from ledgislate.domain.contracts import Candidate, Gate, Projection, Qualification, evaluate
from ledgislate.domain.coverage import parse_input_policy
from ledgislate.domain.provenance import Origin
from ledgislate.domain.results import EvidenceRef, record_result
from ledgislate.domain.tickets import issue_ticket
from ledgislate.services.invalidation import gate_projections, refresh_with_policy
from ledgislate.services.policy import create_qualification
from test_candidate_discovery import GitFixture, ident
from test_policy_revisions import gate, profile
from test_qualification_cases import MAIN

POLICY = parse_input_policy(tomllib.loads((ROOT / "examples" / "ledgislate.toml").read_text()))
CATALOGUE = (gate("test/unit", inputs={"mode": "declared", "sets": ["source", "shared", "unit"]})
             + gate("test/integration", inputs={"mode": "declared",
                                                "sets": ["source", "shared", "integration"]})
             + gate("review/diff") + profile(("test/unit", "test/integration", "review/diff")))
CASE = ident("qualification", 1)
GATES = ("review/diff", "test/integration", "test/unit")


class WitnessFixture(GitFixture):
    """A real repository, three gates and passing results, with no tests of its own."""

    def setUp(self):
        super().setUp()
        self.path = self.repo()
        for name in ("src/app.py", "test/unit/test_app.py", "test/integration/test_sync.py",
                     "test/support/fixtures.py", "doc/guide.md"):
            (self.path / name).parent.mkdir(parents=True, exist_ok=True)
            (self.path / name).write_text(f"{name}\n")
        self.git(self.path, "add", ".")
        self.number = 0
        first = self.capture()
        empty = Qualification(str(CASE), first.admitted(), "unfrozen",
                              tuple(Gate(g, 0, Projection()) for g in GATES))
        q = create_qualification(empty, CATALOGUE, "commit")
        book = open_case(CaseBook(), q, MAIN, case_id=CASE)
        case = replace(book.get(CASE), candidates=(first,))
        projections = dict(gate_projections(case, first, POLICY))
        case = replace(case, qualification=replace(case.qualification, gates=tuple(
            replace(g, projection=projections[g.id]) for g in case.qualification.gates)))
        self.book = CaseBook((case,), book.selected)
        for number, name in enumerate(GATES, start=1):
            self.book = issue_ticket(self.book, CASE, name, ticket_id=ident("ticket", number),
                                     request=f"r{number}")[0]
            self.book = record_result(
                self.book, CASE, ident("ticket", number), result_id=f"{name}@1", outcome="passed",
                evidence=(EvidenceRef("cap", "message", "owned_original"),),
                origin=Origin("manual_assertion", actor="agent"))

    def capture(self):
        self.number += 1
        return capture_staged(ident("candidate", self.number), self.path)

    def edit(self, name, text="edited\n"):
        (self.path / name).parent.mkdir(parents=True, exist_ok=True)
        (self.path / name).write_text(text)
        self.git(self.path, "add", name)
        self.book = refresh_with_policy(self.book, CASE, self.capture(), POLICY,
                                        expected_revision=self.book.get(CASE).qualification.revision)

    def states(self):
        return {g.gate_id: g.applicability for g in evaluate(self.book.get(CASE).qualification).gates}


class SelectiveInvalidation(WitnessFixture):
    def test_integration_only_edit_keeps_unit_current(self):
        self.assertEqual(set(self.states().values()), {"current"})
        self.edit("test/integration/test_sync.py")
        self.assertEqual(self.states(), {"review/diff": "stale", "test/integration": "stale",
                                         "test/unit": "current"})
        results = self.book.get(CASE).qualification.results
        self.assertEqual({r.candidate_id for r in results}, {str(ident("candidate", 1))})

    def test_shared_source_or_fixture_edit_stales_both(self):
        for name in ("src/app.py", "test/support/fixtures.py"):
            self.setUp()
            self.edit(name)
            states = self.states()
            self.assertEqual((states["test/unit"], states["test/integration"]),
                             ("stale", "stale"), name)

    def test_unclassified_root_file_leaves_neither_silently_current(self):
        self.edit("new-test-config.ini")
        self.assertEqual(self.states(), {"review/diff": "unknown", "test/integration": "unknown",
                                         "test/unit": "unknown"})
        self.assertEqual(self.book.get(CASE).qualification.candidate.unknown_inputs,
                         ("new-test-config.ini",))

    def test_an_unclassified_path_stays_unknown_until_results_observe_it(self):
        # 19.01: an empty refresh used to clear unknown inputs and make results
        # recorded before the unclassified file current again.
        self.edit("new-test-config.ini")
        refresh = lambda: refresh_with_policy(  # noqa: E731
            self.book, CASE, self.capture(), POLICY,
            expected_revision=self.book.get(CASE).qualification.revision)
        self.book = refresh()
        states = self.states()
        self.assertEqual((states["test/unit"], states["test/integration"]),
                         ("unknown", "unknown"))
        # Re-recording on the candidate that has the file, then refreshing, clears it.
        for number, name in enumerate(GATES, start=10):
            self.book = issue_ticket(self.book, CASE, name, ticket_id=ident("ticket", number),
                                     request=f"r{number}")[0]
            self.book = record_result(
                self.book, CASE, ident("ticket", number), result_id=f"{name}@{number}",
                outcome="passed", evidence=(EvidenceRef("cap", "message", "owned_original"),),
                origin=Origin("manual_assertion", actor="agent"))
        self.book = refresh()
        self.assertEqual(set(self.states().values()), {"current"})
        # So does an exact revert of the unclassified file.
        (self.path / "new-test-config.ini").unlink()
        self.git(self.path, "rm", "--cached", "--quiet", "new-test-config.ini")
        self.book = refresh()
        self.book = refresh()
        self.assertEqual(self.states()["test/unit"], "unknown")

    def test_a_ticket_from_before_an_unclassified_path_is_not_current(self):
        self.book = issue_ticket(self.book, CASE, "test/unit", ticket_id=ident("ticket", 20),
                                 request="early")[0]
        self.edit("new-test-config.ini")
        self.book = refresh_with_policy(  # Clears the candidate's unknown-change flag.
            self.book, CASE, self.capture(), POLICY,
            expected_revision=self.book.get(CASE).qualification.revision)
        self.assertEqual(self.book.get(CASE).qualification.candidate.unknown_inputs, ())
        self.book = record_result(
            self.book, CASE, ident("ticket", 20), result_id="test/unit@early",
            outcome="passed", evidence=(EvidenceRef("cap", "message", "owned_original"),),
            origin=Origin("manual_assertion", actor="agent"))
        self.assertEqual(self.states()["test/unit"], "unknown")

    def test_irrelevant_docs_and_exact_revert(self):
        self.edit("doc/guide.md")
        states = self.states()
        self.assertEqual((states["test/unit"], states["test/integration"]), ("current", "current"))
        self.edit("test/unit/test_app.py")
        self.assertEqual(self.states()["test/unit"], "stale")
        self.edit("test/unit/test_app.py", "test/unit/test_app.py\n")
        self.assertEqual(self.states()["test/unit"], "current")


if __name__ == "__main__":
    unittest.main()
