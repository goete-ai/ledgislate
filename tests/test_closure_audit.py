"""20.04: the closure audit flags weak completions, gate and prerequisite violations.

`tools/audit_closure.py` reads live Queuetie state through its launcher. A
stand-in launcher returns recorded JSON for a small catalogue made here. A
completion with no message or no verification is flagged. A completed gate
with an unfinished member, or a completed task whose prerequisite is
unfinished, is a violation. A failing strict check fails the audit. Pending
work is listed, never waived. Deliverable manifests split into production and
tracker-only changes.
"""

import json
from pathlib import Path
import shutil
import sys
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

from tools import audit_closure as audit

GOOD = ("Implementation: added the module.\nVerification: python3 -B -m unittest "
        "tests/test_x.py ran 12 tests, all passed; evidence cap_0123456789abcdef.")


def catalogue(tasks, sequences):
    lines = ["# Tasks", ""]
    for name, items in sequences.items():
        lines += [f"## Sequence {name} — {name}", "",
                  "<!-- sequence: " + json.dumps({"items": items}) + " -->", ""]
    for ident, (complete, requires) in tasks.items():
        lines += [f"- [{'x' if complete else ' '}] **{ident} — Task {ident}**", "",
                  "<!-- task: " + json.dumps({"requires": requires, "after": [], "priority": 1,
                                              "unit": None}) + " -->", ""]
    return "\n".join(lines) + "\n"


class Fixture(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)

    def project(self, tasks, sequences, messages, check_ok=True):
        root = self.base / "project"
        root.mkdir()
        (root / "TASKS.md").write_text(catalogue(tasks, sequences))
        answers = {"check": {"ok": check_ok, "data": {"warnings": [] if check_ok else ["x"]}}}
        for ident, (complete, _) in tasks.items():
            history = ([{"operation": "done", "message": messages.get(ident, GOOD)}]
                       if complete else [])
            answers[ident] = {"ok": True, "data": {"complete": complete, "history": history,
                                                   "status": "done" if complete else "ready",
                                                   "disposition": "planned"}}
        (self.base / "answers.json").write_text(json.dumps(answers))
        launcher = self.base / "queuetie"
        launcher.write_text(textwrap.dedent(f"""\
            #!{sys.executable}
            import json, sys
            answers = json.load(open({str(self.base / 'answers.json')!r}))
            argv = sys.argv[3:]
            print(json.dumps(answers["check"] if argv[0] == "check" else answers[argv[1]]))
        """))
        launcher.chmod(0o755)
        return root, launcher


class Audit(Fixture):
    def test_complete_well_evidenced_work_passes_and_pending_is_listed(self):
        root, launcher = self.project({"01.01": (True, []), "G01.1": (True, ["01.01"]),
                                       "02.01": (False, ["G01.1"])},
                                      {"one": ["01.01", "G01.1"], "two": ["02.01"]}, {})
        report = audit.audit(root, launcher)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["pending"], ["02.01"])
        self.assertEqual(report["sequences"]["two"]["pending"], ["02.01"])

    def test_weak_completion_messages_are_flagged(self):
        root, launcher = self.project({"01.01": (True, []), "01.02": (True, [])},
                                      {"one": ["01.01", "01.02"]},
                                      {"01.01": "Done.", "01.02": "x" * 200})
        report = audit.audit(root, launcher)
        self.assertFalse(report["ok"])
        self.assertIn("shorter", report["flagged_completions"]["01.01"])
        self.assertIn("no verification", report["flagged_completions"]["01.02"])

    def test_a_gate_closed_over_unfinished_members_is_a_violation(self):
        root, launcher = self.project({"01.01": (False, []), "G01.1": (True, [])},
                                      {"one": ["01.01", "G01.1"]}, {})
        report = audit.audit(root, launcher)
        self.assertIn("gate G01.1 is complete with unfinished members", report["violations"])
        self.assertFalse(report["ok"])

    def test_a_completed_task_with_an_unfinished_prerequisite_is_a_violation(self):
        root, launcher = self.project({"01.01": (False, []), "01.02": (True, ["01.01"])},
                                      {"one": ["01.01", "01.02"]}, {})
        report = audit.audit(root, launcher)
        self.assertEqual(report["violations"],
                         ["01.02 is complete but its prerequisite 01.01 is not"])

    def test_a_failing_strict_check_fails_the_audit(self):
        root, launcher = self.project({"01.01": (True, [])}, {"one": ["01.01"]}, {},
                                      check_ok=False)
        report = audit.audit(root, launcher)
        self.assertFalse(report["strict_check"]["ok"])
        self.assertFalse(report["ok"])


class Reviews(unittest.TestCase):
    def test_completion_review_counts_reopen_cycles_without_rewriting_them(self):
        review = audit.completion_review([
            {"operation": "done", "message": GOOD}, {"operation": "reopen", "message": "fix"},
            {"operation": "done", "message": GOOD}])
        self.assertEqual((review["completions"], review["reopens"], review["flag"]), (2, 1, None))
        self.assertEqual(audit.completion_review([])["flag"], "no completion record")

    def test_deliverable_differences_split_production_from_tracker(self):
        def row(raw, mode="0o644"):
            return {"sha256": raw, "bytes": 1, "mode": mode}
        previous = {"README.md": row("a"), "TODO.md": row("t"), "tools/x.py": row("x", "0o755"),
                    "gone.md": row("g")}
        current = {"README.md": row("a"), "TODO.md": row("u"), "tools/x.py": row("x"),
                   "doc/new.md": row("n")}
        changes = audit.manifest_differences(previous, current)
        self.assertEqual([c["path"] for c in changes["tracker_only"]], ["TODO.md"])
        self.assertEqual({(c["path"], c["kind"]) for c in changes["production"]},
                         {("tools/x.py", "mode"), ("gone.md", "removed"), ("doc/new.md", "added")})
        self.assertEqual(changes["unchanged"], 1)


if __name__ == "__main__":
    unittest.main()
