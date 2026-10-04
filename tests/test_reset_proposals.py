"""Reset proposals: exact targets, previews and idempotent requests."""

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.contracts import Projection, evaluate
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import canonical_json, new_id
from ledgislate.domain.resets import ALL, apply_reset, preview_reset
from ledgislate.domain.satisfaction import Decision, decide, satisfaction
from ledgislate.storage.cases import load_cases, save_cases
from ledgislate.storage.files import create_root
from test_policy_revisions import gate, profile
from test_qualification_readiness import CASE, Runner, book

MATRIX = ("unit[python=3.11]", "unit[python=3.14]")
SOURCE = (gate("unit", matrix={"python": ["3.11", "3.14"]}) + gate("integration")
          + gate("package", consumes=["integration"]) + gate("release", consumes=["package"])
          + gate("docs", required=False, satisfaction=["waiver"])
          + profile(("unit", "integration", "package", "release", "docs")))
ROWS = MATRIX + ("integration", "package", "release", "docs")


def setup():
    run = Runner(book(SOURCE, ROWS))
    for name in MATRIX + ("integration", "package", "release"):
        run.pass_(name)
    q = run.value.get(CASE).qualification
    run.value = decide(run.value, CASE, Decision("w", "waiver", "docs", 0, q.policy_id,
                                                 "docs later", "agent"))
    return run


def epochs(value):
    return {g.id: g.epoch for g in value.get(CASE).qualification.gates}


class Previews(unittest.TestCase):
    def test_named_definition_resolves_to_all_its_instances(self):
        preview = preview_reset(setup().value, CASE, ("unit",), reason="wrong runner image")
        self.assertEqual(preview.targets, ((MATRIX[0], 0, 1), (MATRIX[1], 0, 1)))
        self.assertEqual([g for g, _ in preview.cleared_selections], list(MATRIX))
        self.assertEqual(preview.stale_dependents, ())

    def test_subset_preview_lists_cleared_dispositions_and_stale_dependents(self):
        run = setup()
        preview = preview_reset(run.value, CASE, ("integration", "docs"), reason="flaky env")
        self.assertEqual(preview.targets, (("integration", 0, 1), ("docs", 0, 1)))
        self.assertEqual(preview.cleared_decisions, ("w",))
        self.assertEqual(preview.stale_dependents,
                         (("package", ("integration", "package")),
                          ("release", ("integration", "package", "release"))))
        self.assertEqual(epochs(run.value)["integration"], 0)  # Preview changes nothing.

    def test_all_includes_optional_pending_and_waived_instances(self):
        run = Runner(book(SOURCE, ROWS)).pass_("integration")
        preview = preview_reset(run.value, CASE, ALL, reason="requalify everything")
        self.assertEqual({t for t, _, _ in preview.targets}, set(ROWS))

    def test_unknown_duplicate_and_overlapping_targets_refuse_the_whole_request(self):
        value = setup().value
        for targets, message in ((("unit", "lint"), "unknown reset targets: lint"),
                                 (("integration", "integration"), "twice"),
                                 (("unit", MATRIX[0]), "overlap"),
                                 ("unit", "explicit tuple"), ((), None)):
            if message is None:
                self.assertTrue(preview_reset(value, CASE, targets, reason="r").empty)
                continue
            with self.subTest(targets=targets):
                with self.assertRaisesRegex(InvalidRequest, message):
                    preview_reset(value, CASE, targets, reason="r")
        with self.assertRaisesRegex(InvalidRequest, "nonblank reason"):
            preview_reset(value, CASE, ("unit",), reason=" ")


class Applying(unittest.TestCase):
    def test_apply_advances_epochs_clears_choices_and_keeps_history(self):
        run = setup()
        before = run.value.get(CASE)
        preview = preview_reset(run.value, CASE, ("integration", "docs"), reason="flaky env")
        after = apply_reset(run.value, CASE, preview, reason="flaky env", request_id="reset-1")
        q = after.get(CASE).qualification
        self.assertEqual((epochs(after)["integration"], epochs(after)["docs"],
                          epochs(after)[MATRIX[0]]), (1, 1, 0))
        self.assertEqual(q.results, before.qualification.results)
        self.assertEqual(q.candidate, before.qualification.candidate)
        self.assertEqual(after.get(CASE).candidates, before.candidates)
        states = {g.gate_id: g.applicability for g in evaluate(q).gates}
        self.assertEqual((states["integration"], states["package"], states["release"],
                          states[MATRIX[0]]), ("missing", "stale", "stale", "current"))
        self.assertEqual({r.gate: r.state for r in satisfaction(after, CASE, now=0)}["docs"],
                         "unsatisfied")
        self.assertEqual(epochs(after)["package"], 0)  # Dependents keep their epochs.

    def test_exact_retry_is_a_no_op_and_reused_ids_conflict(self):
        run = setup()
        preview = preview_reset(run.value, CASE, ("integration",), reason="r")
        once = apply_reset(run.value, CASE, preview, reason="r", request_id="reset-1")
        self.assertIs(apply_reset(once, CASE, preview, reason="r", request_id="reset-1"), once)
        other = preview_reset(once, CASE, (MATRIX[0],), reason="other")
        with self.assertRaisesRegex(Conflict, "different reset"):
            apply_reset(once, CASE, other, reason="other", request_id="reset-1")
        with self.assertRaisesRegex(InvalidRequest, "reason differs"):
            apply_reset(run.value, CASE, preview, reason="changed", request_id="reset-2")

    def test_resetting_an_already_pending_gate_still_advances(self):
        run = setup()
        first = preview_reset(run.value, CASE, ("integration",), reason="r1")
        value = apply_reset(run.value, CASE, first, reason="r1", request_id="a")
        second = preview_reset(value, CASE, ("integration",), reason="r2")
        value = apply_reset(value, CASE, second, reason="r2", request_id="b")
        self.assertEqual(epochs(value)["integration"], 2)

    def test_changed_population_or_revision_after_preview_conflicts(self):
        run = setup()
        preview = preview_reset(run.value, CASE, ("integration",), reason="r")
        run.pass_(MATRIX[0])
        with self.assertRaisesRegex(Conflict, "changed since the preview"):
            apply_reset(run.value, CASE, preview, reason="r", request_id="x")

    def test_empty_scope_is_an_explicit_no_op_receipt(self):
        run = setup()
        preview = preview_reset(run.value, CASE, (), reason="nothing selected")
        value = apply_reset(run.value, CASE, preview, reason="nothing selected", request_id="e")
        self.assertEqual(epochs(value), epochs(run.value))
        self.assertEqual(value.get(CASE).reset_requests[-1][2], "empty")

    def test_frozen_selection_sets_persist(self):
        root = create_root(Path(tempfile.mkdtemp()).resolve() / "state")
        run = setup()
        preview = preview_reset(run.value, CASE, ALL, reason="all")
        value = apply_reset(run.value, CASE, preview, reason="all", request_id="r")
        from ledgislate.domain.cases import CaseBook
        save_cases(root, CaseBook(), value, operation=new_id("operation", bytes(16)),
                   generation=new_id("generation", bytes(16)), request=canonical_json({"s": 1}))
        self.assertEqual(load_cases(root), value)


if __name__ == "__main__":
    unittest.main()
