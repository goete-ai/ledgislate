"""G15.1: rewrite lineage without false requalification, through the public boundary.

One repository, real Git and real processes. The owned post-rewrite and
post-checkout forwarders record Git's own mappings; explicit files supply
split and drop. Each step reuses passes only through `rewrite reuse`, and
`check` confirms that every reused clearance is current for its own inputs
while every other gate waits for requalification:

1. a qualified branch case;
2. a message-only amend (native mapping): source checks reused, the message
   gate requalified;
3. a rebase onto a changed base (native mapping): base- and tree-sensitive
   passes requalified, content passes reused transitively;
4. explicit split and drop mappings, including a missing object;
5. retained-history inspection: lineage views across a rename, reconcile,
   and unchanged original receipts.

Members' focused modules (15.01-15.04) run beside this one.
"""

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from test_rewrite_reuse import ALL, ReuseFixture


class LineageSequence(ReuseFixture):
    def setUp(self):
        super().setUp()
        self.cli("hooks", "install", *self.here(), "--scope", "common", "--hook",
                 "post-rewrite", "--hook", "post-checkout")

    def native(self, *args, env=None):
        completed = subprocess.run(["git", *args], cwd=self.path, capture_output=True,
                                   text=True, timeout=120, env={**self.env, **(env or {})})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return completed.stderr

    def readiness(self, case):
        rows = self.cli("check", "--qualification", case, expect=None)["result"]["gates"]
        return {row["gate"]: row["ready"] for row in rows}

    def assert_reuse_is_honest(self, case, result):
        """Every reused pass is current; every other gate awaits requalification."""
        ready = self.readiness(case)
        self.assertEqual({g for g in ALL if ready[g]}, set(result["reused"]))
        self.assertEqual(set(result["requalify"]), set(ALL) - set(result["reused"]))

    def test_amend_rebase_split_drop_and_inspection(self):
        # 1. The original qualified branch case.
        original = self.branch_case("feature", "original")
        self.qualify(original, "original")
        receipts = self.stored(original)
        first = self.tip("feature")

        # 2. Message-only amend; the owned hook records Git's mapping.
        self.native("checkout", "--quiet", "feature")
        stderr = self.native("commit", "--quiet", "--amend", "-m", "feature work, reworded")
        self.assertIn("recorded the amend mapping as lineage", stderr)
        second = self.tip("feature")
        amended = self.branch_case("feature", "amended")
        result = self.reuse(amended, original, "reuse-amend")["result"]
        self.assertEqual(sorted(result["reused"]),
                         ["review/diff", "test/integration", "test/unit"])
        self.assert_reuse_is_honest(amended, result)
        self.done(amended, "review/message", "amended-message")
        self.assertTrue(all(self.readiness(amended).values()))

        # 3. Rebase onto a changed base; reuse from the amended case (transitively).
        self.native("checkout", "--quiet", "main")
        (self.path / "doc/readme.md").write_text("destination moved for the rebase\n")
        self.native("commit", "--quiet", "-am", "move the base")
        self.native("checkout", "--quiet", "feature")
        stderr = self.native("rebase", "--quiet", "main")
        self.assertIn("recorded the rebase mapping as lineage", stderr)
        self.native("checkout", "--quiet", "main")
        third = self.tip("feature")
        rebased = self.branch_case("feature", "rebased")
        result = self.reuse(rebased, amended, "reuse-rebase")["result"]
        self.assertEqual(sorted(result["reused"]), ["review/message", "test/unit"])
        self.assert_reuse_is_honest(rebased, result)
        # From the original too: its unit pass is still exact; nothing else is.
        from_original = self.reuse(rebased, original, "reuse-rebase-original")["result"]
        self.assertEqual(from_original["source_commit"], first)

        # 4. Explicit split and drop mappings for what Git never reports.
        self.native("checkout", "--quiet", "-b", "part-one", "main")
        (self.path / "src/app.py").write_text("feature change\n")
        self.native("commit", "--quiet", "-am", "part one")
        self.native("checkout", "--quiet", "-b", "part-two")
        (self.path / "test/unit/t.py").write_text("split unit test\n")
        self.native("commit", "--quiet", "-am", "part two")
        self.native("checkout", "--quiet", "main")
        one, two = self.tip("part-one"), self.tip("part-two")
        split = self.mapping("split", [{"originals": [third], "replacements": [one, two]}])
        self.assertEqual((split["shapes"], split["verification"]), (["one_to_many"], ["verified"]))
        dropped = self.mapping("drop", [{"originals": ["sha1:" + "7" * 40], "dropped": True}])
        self.assertEqual(dropped["verification"], ["unknown"])
        part = self.branch_case("part-one", "part-one")
        result = self.reuse(part, rebased, "reuse-part")["result"]
        self.assert_reuse_is_honest(part, result)
        self.assertIn("explicit_coverage", result["requires"])

        # 5. Retained-history inspection; labels never rebind identity.
        self.native("branch", "-m", "feature", "renamed")
        view = self.cli("rewrite", "lineage", *self.here(), "--commit", first)["result"]
        chain = [(e["from"], e["to"]) for e in view["forward"]]
        self.assertEqual(chain[:3], [(first, [second]), (second, [third]), (third, [one, two])])
        self.assertTrue(view["objects"][first]["orphaned"])
        self.assertEqual(view["objects"][third]["labels"], ["refs/heads/renamed"])
        self.assertEqual(view["objects"][first]["cases"], [original])
        report = self.cli("rewrite", "reconcile", *self.here())["result"]
        verifications = sorted(r["verification"] for r in report["relations"])
        self.assertEqual(verifications.count("unknown"), 1)  # Only the dropped claim.
        self.assertEqual(report["retained"], [])
        self.assertEqual(self.stored(original), receipts)  # Original receipts unchanged.


if __name__ == "__main__":
    unittest.main()
