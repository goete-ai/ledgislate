"""Reset effects flow through consumes edges and aggregates only."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.readiness import assess
from ledgislate.domain.resets import apply_reset, preview_reset
from test_policy_revisions import gate, profile
from test_qualification_readiness import CASE, Runner, book

SOURCE = (gate("unit") + gate("integration")
          + gate("package", consumes=["integration"])
          + gate("sign", consumes=["package"])
          + gate("smoke", requires=["package"])
          + gate("publish", consumes=["package", "unit"], after=["smoke"])
          + gate("e2e", matrix={"os": ["linux", "mac"]}, consumes=["package"])
          + profile(("unit", "integration", "package", "sign", "smoke", "publish", "e2e")))
E2E = ("e2e[os=linux]", "e2e[os=mac]")
ROWS = ("unit", "integration", "package", "sign", "smoke", "publish") + E2E


def qualified():
    run = Runner(book(SOURCE, ROWS))
    for name in ("unit", "integration", "package", "sign", "smoke", "publish") + E2E:
        run.pass_(name)
    return run


def reset(run, targets, request):
    preview = preview_reset(run.value, CASE, targets, reason="requalify")
    run.value = apply_reset(run.value, CASE, preview, reason="requalify", request_id=request)
    return preview


def table(run):
    result = assess(run.value, CASE, now=0)
    return ({g.gate: (g.applicability, g.ready) for g in result.gates},
            {a.definition: a.satisfied for a in result.aggregates}, result)


class Propagation(unittest.TestCase):
    def test_resetting_integration_never_resets_independent_unit(self):
        run = qualified()
        self.assertTrue(table(run)[2].ready)
        preview = reset(run, ("integration",), "r1")
        epochs = {g.id: g.epoch for g in run.value.get(CASE).qualification.gates}
        self.assertEqual(epochs, {name: (1 if name == "integration" else 0) for name in ROWS})
        rows, aggregates, result = table(run)
        self.assertEqual(rows["unit"], ("current", True))
        self.assertEqual(rows["integration"], ("missing", False))
        # Certifications that consume integration go stale although no file changed.
        for name in ("package", "sign", "publish") + E2E:
            self.assertEqual(rows[name][0], "stale", name)
        # Readiness-only dependents keep their own result and are only blocked.
        self.assertEqual(rows["smoke"], ("current", False))
        smoke = next(g for g in result.gates if g.gate == "smoke")
        self.assertEqual(smoke.outcome, "passed")
        self.assertIn("requires:package", smoke.reasons)
        self.assertFalse(aggregates["e2e"])
        self.assertTrue(aggregates["unit"])
        self.assertEqual(dict(preview.stale_dependents)["sign"],
                         ("integration", "package", "sign"))
        self.assertEqual(dict(preview.stale_dependents)["publish"],
                         ("integration", "package", "publish"))

    def test_diamond_reset_of_one_branch(self):
        run = qualified()
        reset(run, ("unit",), "r1")
        rows, _, _ = table(run)
        self.assertEqual(rows["publish"][0], "stale")
        for name in ("integration", "package", "sign", "smoke") + E2E:
            self.assertEqual(rows[name], ("current", True), name)

    def test_selective_explicit_downstream_reset(self):
        run = qualified()
        reset(run, ("integration", "sign"), "r1")
        epochs = {g.id: g.epoch for g in run.value.get(CASE).qualification.gates}
        self.assertEqual((epochs["integration"], epochs["sign"], epochs["package"]), (1, 1, 0))
        rows, _, _ = table(run)
        self.assertEqual((rows["sign"][0], rows["package"][0]), ("missing", "stale"))

    def test_requalifying_the_reset_gate_restores_nothing_downstream_by_itself(self):
        run = qualified()
        reset(run, ("integration",), "r1")
        run.pass_("integration")
        rows, aggregates, _ = table(run)
        self.assertEqual(rows["integration"], ("current", True))
        self.assertEqual(rows["package"][0], "stale")  # It consumed the old result.
        run.pass_("package")
        rows, aggregates, _ = table(run)
        self.assertEqual(rows["package"], ("current", True))
        self.assertEqual(rows["sign"][0], "stale")
        self.assertFalse(aggregates["e2e"])
        for name in ("sign", "publish") + E2E:
            run.pass_(name)
        rows, aggregates, result = table(run)
        self.assertTrue(result.ready)
        self.assertTrue(aggregates["e2e"])

    def test_after_edges_carry_no_validity(self):
        run = qualified()
        reset(run, ("smoke",), "r1")
        rows, _, _ = table(run)
        self.assertEqual(rows["publish"], ("current", True))
        self.assertEqual(rows["smoke"], ("missing", False))


if __name__ == "__main__":
    unittest.main()
