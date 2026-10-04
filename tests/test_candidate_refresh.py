"""Candidate refresh within a case, with real staged captures and revalidation."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.git.discovery import discover
from ledgislate.adapters.git.staged import capture_staged
from ledgislate.domain.cases import CaseBook, close_case, open_case, refresh_candidate
from ledgislate.domain.contracts import (Candidate, Gate, Projection, Qualification, Result,
                                         evaluate, record)
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import canonical_json, new_id
from ledgislate.domain.repositories import ContextKey
from ledgislate.services.policy import create_qualification
from ledgislate.services.refresh import refresh
from ledgislate.storage.cases import load_cases, save_cases
from ledgislate.storage.files import create_root
from test_candidate_discovery import GitFixture
from test_policy_revisions import BASE

CASE = new_id("qualification", b"\x01" * 16)


def cand(number):
    return new_id("candidate", number.to_bytes(16, "big"))


def projection(candidate, *prefixes):
    """A gate's inputs: the identities of the files under the given prefixes."""
    return Projection(tuple((entry.path.decode(), entry.identity)
                            for entry in candidate.inventory.entries
                            if entry.path.decode().startswith(prefixes)))


def projections(candidate):
    return (("unit", projection(candidate, "src/", "tests/unit/")),
            ("integration", projection(candidate, "src/", "tests/integration/")))


class Refresh(GitFixture):
    def setUp(self):
        super().setUp()
        self.path = self.repo()
        for name, text in (("src/app.py", "app\n"), ("tests/unit/t.py", "unit\n"),
                           ("tests/integration/t.py", "integration\n")):
            (self.path / name).parent.mkdir(parents=True, exist_ok=True)
            (self.path / name).write_text(text)
        self.git(self.path, "add", ".")
        context = discover(self.path)
        self.context = ContextKey(new_id("repository", bytes(16)), new_id("worktree", bytes(16)),
                                  context.index)
        self.first = capture_staged(cand(1), self.path)
        empty = Qualification(str(CASE), self.first.admitted(), "unfrozen",
                              tuple(Gate(name, 0, value) for name, value in projections(self.first)))
        qualification = create_qualification(empty, BASE, "commit")
        book = open_case(CaseBook(), qualification, self.context, case_id=CASE)
        from dataclasses import replace
        case = book.get(CASE)
        self.book = book.__class__((replace(case, candidates=(self.first,)),), book.selected)
        contracts = dict(qualification.policy.contracts)
        q = self.book.get(CASE).qualification
        for name, value in projections(self.first):
            q = record(q, Result(f"{name}-1", name, str(cand(1)), 0, "passed", value,
                                 contract=contracts[name]))
        self.book = self.book.__class__((replace(self.book.get(CASE), qualification=q),),
                                        self.book.selected)

    def stage(self, name, text):
        (self.path / name).write_text(text)
        self.git(self.path, "add", name)

    def states(self, book):
        return {g.gate_id: g.applicability for g in evaluate(book.get(CASE).qualification).gates}

    def step(self, book, number):
        candidate = capture_staged(cand(number), self.path)
        return refresh(book, CASE, candidate, projections(candidate),
                       expected_revision=book.get(CASE).qualification.revision,
                       recapture=lambda: capture_staged(cand(999), self.path))

    def test_each_result_is_compared_with_its_own_baseline_across_refreshes(self):
        self.stage("tests/integration/t.py", "integration v2\n")
        second = self.step(self.book, 2)
        self.assertEqual(self.states(second), {"unit": "current", "integration": "stale"})
        q = second.get(CASE).qualification
        contract = dict(q.policy.contracts)["integration"]
        integration = dict(projections(second.get(CASE).candidates[-1]))["integration"]
        q = record(q, Result("integration-2", "integration", str(cand(2)), 0, "passed",
                             integration, contract=contract))
        from dataclasses import replace
        second = second.__class__((replace(second.get(CASE), qualification=q),), second.selected)
        self.stage("tests/integration/t.py", "integration v3\n")
        third = self.step(second, 3)
        # Unit's result is from candidate 1, integration's from candidate 2; each
        # is judged against its own inputs, not candidate 2 against candidate 3.
        self.assertEqual(self.states(third), {"unit": "current", "integration": "stale"})
        self.stage("tests/integration/t.py", "integration v2\n")
        reverted = self.step(third, 4)
        self.assertEqual(self.states(reverted), {"unit": "current", "integration": "current"})
        case = reverted.get(CASE)
        self.assertEqual([c.id for c in case.candidates], [cand(1), cand(2), cand(3), cand(4)])
        self.assertEqual([r.candidate_id for r in case.qualification.results],
                         [str(cand(1)), str(cand(1)), str(cand(2))])
        self.stage("src/app.py", "app v2\n")
        shared = self.step(reverted, 5)
        self.assertEqual(self.states(shared), {"unit": "stale", "integration": "stale"})

    def test_unchanged_candidate_is_a_no_op(self):
        again = capture_staged(cand(2), self.path)
        self.assertIs(refresh_candidate(self.book, CASE, again, projections(again),
                                        expected_revision=self.book.get(CASE).qualification.revision),
                      self.book)

    def test_stale_observation_cannot_qualify_newly_edited_sources(self):
        self.stage("src/app.py", "edited\n")
        captured = capture_staged(cand(2), self.path)
        self.stage("src/app.py", "edited again before publication\n")
        with self.assertRaisesRegex(Conflict, "sources changed after capture"):
            refresh(self.book, CASE, captured, projections(captured),
                    expected_revision=self.book.get(CASE).qualification.revision,
                    recapture=lambda: capture_staged(cand(999), self.path))

    def test_ref_movement_is_a_new_candidate(self):
        self.git(self.path, "commit", "--quiet", "-m", "move HEAD")
        moved = self.step(self.book, 2)
        self.assertNotEqual(dict(moved.get(CASE).candidates[-1].context)["parents"],
                            dict(self.first.context)["parents"])
        self.assertEqual(self.states(moved), {"unit": "current", "integration": "current"})

    def test_other_worktree_or_index_contexts_are_refused(self):
        linked = self.base / "linked"
        self.git(self.path, "commit", "--quiet", "-m", "base")
        self.git(self.path, "worktree", "add", "--quiet", "-b", "other", str(linked))
        foreign = capture_staged(cand(2), linked)
        with self.assertRaisesRegex(Conflict, "another worktree or index"):
            refresh(self.book, CASE, foreign, projections(foreign),
                    expected_revision=self.book.get(CASE).qualification.revision,
                    recapture=lambda: foreign)
        alternate = self.base / "alt-index"
        self.git(self.path, "read-tree", "HEAD", env={"GIT_INDEX_FILE": str(alternate)})
        other_index = capture_staged(cand(3), self.path, index_file=alternate)
        with self.assertRaisesRegex(Conflict, "another worktree or index"):
            refresh(self.book, CASE, other_index, projections(other_index),
                    expected_revision=self.book.get(CASE).qualification.revision,
                    recapture=lambda: other_index)

    def test_concurrent_refresh_publication_and_invalid_requests(self):
        root = create_root(self.base / "state")
        save_cases(root, CaseBook(), self.book, operation=new_id("operation", bytes(16)),
                   generation=new_id("generation", bytes(16)), request=canonical_json({"s": 1}))
        self.stage("src/app.py", "a\n")
        first = self.step(self.book, 2)
        self.stage("src/app.py", "b\n")
        competing = self.step(self.book, 3)
        save_cases(root, self.book, first, operation=new_id("operation", b"\x02" * 16),
                   generation=new_id("generation", b"\x02" * 16), request=canonical_json({"s": 2}))
        with self.assertRaisesRegex(InvalidRequest, "cases changed since"):
            save_cases(root, self.book, competing, operation=new_id("operation", b"\x03" * 16),
                       generation=new_id("generation", b"\x03" * 16),
                       request=canonical_json({"s": 3}))
        self.assertEqual(load_cases(root), first)
        candidate = first.get(CASE).candidates[-1]
        with self.assertRaisesRegex(Conflict, "revision changed"):
            refresh_candidate(first, CASE, candidate, projections(candidate), expected_revision=0)
        with self.assertRaisesRegex(InvalidRequest, "exactly every runtime gate"):
            refresh_candidate(first, CASE, capture_staged(cand(7), self.path), (),
                              expected_revision=first.get(CASE).qualification.revision)
        with self.assertRaisesRegex(Conflict, "already in this case's history"):
            self.stage("src/app.py", "c\n")
            reused = capture_staged(cand(1), self.path)
            refresh_candidate(first, CASE, reused, projections(reused),
                              expected_revision=first.get(CASE).qualification.revision)
        closed = close_case(first, CASE, reason="done", expected_revision=first.get(
            CASE).qualification.revision)
        with self.assertRaisesRegex(Conflict, "needs an open case"):
            refresh_candidate(closed, CASE, reused, projections(reused), expected_revision=0)


if __name__ == "__main__":
    unittest.main()
