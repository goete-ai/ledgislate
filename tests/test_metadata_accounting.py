"""Case metadata is counted beside the evidence budget (31.06).

Retention reclaims evidence payloads only, and `max_bytes` counts only them,
so the metadata that records cases and generations grows unseen. `status` and
`maintenance plan` now report it by kind:

- the figures equal an independent count of the files on disk, at format 1,
  at format 2 (with history files), after `migrate-cases` and after a
  restore;
- each write adds exactly one transaction and one manifest, and the head's
  projections are the current ones;
- the count opens only `root.json` and the head manifest, and writes nothing;
- a plan's identity and `maintenance apply` ignore the reported figures, so a
  plan saved before 31.06, without them, still applies.
"""

import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import TypedID, canonical_json
from ledgislate.storage import format as formats
from ledgislate.storage.files import admit_root
from ledgislate.storage.metadata import KINDS, usage
from test_evidence_budget import BUDGET
from test_storage_performance import Counted, PerformanceFixture


def counted(state: Path) -> dict:
    """The same figures from os.walk and the manifest file read as plain JSON."""
    def walk(folder, keep=lambda path: True):
        files = size = 0
        for path, _, names in os.walk(state / folder):
            for name in names:
                full = Path(path) / name
                if not name.startswith(".") and keep(full):
                    files, size = files + 1, size + full.stat().st_size
        return {"files": files, "bytes": size}

    head = json.loads((state / "root.json").read_text())
    manifest = json.loads((state / "generations" / f"{head['generation']}.json").read_text())
    current = {text.split(":", 1)[1] + ".json" for text in manifest["projections"].values()}
    kinds = {"transactions": walk("transactions"), "manifests": walk("generations"),
             "current_projections": walk("projections", lambda p: p.name in current),
             "superseded_projections": walk("projections", lambda p: p.name not in current),
             "history": walk("history"), "policies": walk("policy")}
    return {"files": sum(k["files"] for k in kinds.values()),
            "bytes": sum(k["bytes"] for k in kinds.values()), "kinds": kinds}


class Accounting(PerformanceFixture):
    def status(self, state=None):
        return self.at(state or self.state, "status", "--qualification", self.case)

    def at(self, state, *argv):
        import contextlib
        import io
        from ledgislate.wiring import main
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            status = main([*argv, "--state-root", str(state), "--json"])
        self.assertIn(status, (0, 1), out.getvalue())
        return json.loads(out.getvalue())["result"]

    def assert_counted(self, state=None):
        state = state or self.state
        reported = self.status(state)["metadata"]
        self.assertEqual(reported, counted(state))
        self.assertEqual(set(reported["kinds"]), set(KINDS))
        return reported

    def test_format_1_figures_equal_a_direct_count_and_grow_by_one_generation(self):
        self.history(4)
        before = self.assert_counted()
        self.assertEqual(before["kinds"]["history"], {"files": 0, "bytes": 0})
        self.assertEqual(before["kinds"]["current_projections"]["files"], 1)
        self.assertEqual(before["kinds"]["superseded_projections"]["files"], 4)
        self.history(1, start=4)
        after = self.assert_counted()
        for kind in ("transactions", "manifests", "superseded_projections"):
            self.assertEqual(after["kinds"][kind]["files"], before["kinds"][kind]["files"] + 1)
        self.assertGreater(after["bytes"], before["bytes"])

    def test_format_2_counts_history_files_and_current_records(self):
        (self.state / "format.json").write_bytes(
            canonical_json({"schema": 1, "storage": formats.ENTRIES}))
        self.history(5)
        reported = self.assert_counted()
        self.assertGreater(reported["kinds"]["history"]["files"], 5)
        self.assertEqual(reported["kinds"]["current_projections"]["files"], 1)

    def test_migrated_and_restored_roots_are_counted_exactly(self):
        from ledgislate.storage.versions import upgrade
        self.history(3)
        upgrade(admit_root(self.state), TypedID("operation", "ffeeddccbbaa99887766554433221100"))
        self.at(self.state, "migrate-cases", "--request-id", "migrate")
        migrated = self.assert_counted()
        self.assertGreater(migrated["kinds"]["history"]["files"], 0)
        self.at(self.state, "backup", "--output", str(self.base / "backup"))
        target = self.base / "restored"
        self.at(target, "restore", "--backup", str(self.base / "backup"))
        restored = self.assert_counted(target)
        self.assertEqual(restored["kinds"]["history"], migrated["kinds"]["history"])
        self.assertEqual(restored["kinds"]["transactions"]["files"],
                         migrated["kinds"]["transactions"]["files"] + 1)  # The restore itself.

    def test_counting_opens_only_the_head_and_writes_nothing(self):
        (self.state / "format.json").write_bytes(
            canonical_json({"schema": 1, "storage": formats.ENTRIES}))
        self.history(3)
        root = admit_root(self.state)
        before = {p: p.stat().st_mtime_ns for p in self.state.rglob("*")}
        with Counted(self.state) as opens:
            usage(root)
        # The pointer (with its format check) and the head manifest: nothing else.
        self.assertEqual(set(opens), {"root-files", "generations"})
        self.assertEqual(opens["generations"], 1)
        self.assertEqual({p: p.stat().st_mtime_ns for p in self.state.rglob("*")}, before)

    def test_a_plan_reports_metadata_and_applies_with_or_without_it(self):
        config = self.state / "ledgislate.toml"
        config.write_text(config.read_text().split("[retention]")[0]
                          + BUDGET.format(limit=1 << 30))
        self.history(2)
        plan = self.at(self.state, "maintenance", "plan")
        self.assertEqual(plan["metadata"], counted(self.state))
        self.assertIsNotNone(plan["budget"])
        older = {k: v for k, v in plan.items() if k != "metadata"}  # As saved before 31.06.
        for name, saved in (("current", plan), ("older", older)):
            path = self.base / f"{name}.json"
            path.write_text(json.dumps(saved))
            applied = self.at(self.state, "maintenance", "apply", "--plan", str(path),
                              "--request-id", f"apply-{name}")
            self.assertEqual(applied["plan_id"], plan["plan_id"], applied)


if __name__ == "__main__":
    unittest.main()
