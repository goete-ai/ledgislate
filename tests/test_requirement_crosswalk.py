"""Task 19.01: every requirement maps to focused tests and integrated witnesses.

`tools/check_architecture.py` already proves each reference names a delivered
test method and that `doc/requirements.md` mirrors `spec/requirements.json`.
This module checks the crosswalk's shape:

- every requirement except R35 cites at least one focused production test and
  at least one integrated witness (scope `Integrated: ...`): a sequence gate,
  a real-process workflow or a CLI operation trace;
- R35, real end-to-end, platform and exact-artifact acceptance, is owned by
  the later release tasks and claims no witness yet;
- the originally requested behaviours (manual some/all reset, selective
  unit/integration invalidation, unknown inputs, epoch barriers) are named
  operation-trace witnesses, and their requirements cite those traces.
"""

import ast
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
TRACES = "tests/test_operation_traces.py::"
NAMED = {
    "R10": ("manual-some-reset", "manual-all-reset"),
    "R11": ("epoch-barrier-refuses-late-result",),
    "R12": ("integration-only-edit-keeps-unit", "unit-only-edit-keeps-integration",
            "shared-source-edit-stales-both", "exact-revert-restores"),
    "R14": ("unknown-input-is-unknown", "unknown-survives-an-empty-refresh",
            "earlier-candidate-ticket"),
}


def requirements():
    return {row["id"]: row for row in json.loads(
        (ROOT / "spec/requirements.json").read_text(encoding="utf-8"))["requirements"]}


def witnesses():
    """The named trace witnesses, read from the test source without importing it."""
    tree = ast.parse((ROOT / "tests/test_operation_traces.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "witnesses"
                                                 for t in node.targets)
                and isinstance(node.value, ast.Dict)):
            return {key.value for key in node.value.keys}
    raise AssertionError("tests/test_operation_traces.py defines no witnesses")


def crosswalk_problems(rows: dict) -> list[str]:
    """Every missing owner in the crosswalk; empty when each row is owned (19.05)."""
    problems = []
    for ident, row in rows.items():
        references = row["test_references"]
        integrated = [r for r in references if r["scope"].startswith("Integrated:")]
        focused = [r for r in references if not r["scope"].startswith("Integrated:")]
        if ident == "R35":
            if references:
                problems.append("R35 claims a witness before its release tasks")
            if not any(t.startswith(("19.", "20.", "G19", "G20"))
                       for t in row["verification_tasks"]):
                problems.append("R35 has no release-task owner")
            continue
        if not integrated:
            problems.append(f"{ident} has no integrated witness")
        if not focused:
            problems.append(f"{ident} has no focused production test")
        if not row["implementation_tasks"] or not row["verification_tasks"]:
            problems.append(f"{ident} has no implementation or verification owner")
    return problems


class Crosswalk(unittest.TestCase):
    def test_every_requirement_has_focused_and_integrated_witnesses(self):
        self.assertEqual(crosswalk_problems(requirements()), [])

    def test_requested_behaviours_are_named_trace_witnesses(self):
        named, rows = witnesses(), requirements()
        for ident, behaviours in NAMED.items():
            with self.subTest(requirement=ident):
                self.assertLessEqual(set(behaviours), named)
                self.assertTrue(any(r["id"].startswith(TRACES) or "test_invalidation" in r["id"]
                                    for r in rows[ident]["test_references"]))
        for ident in ("R10", "R11", "R12", "R14"):
            self.assertTrue(any(r["id"].startswith(TRACES)
                                for r in rows[ident]["test_references"]), ident)


if __name__ == "__main__":
    unittest.main()
