"""Task 13.02: proposed merge results are captured, materialized and run exactly.

The proposed integration tree comes from `git merge-tree` under explicit merge
configuration and is retained in the ledger as owned blobs. A native merge in a
separate clone is the independent oracle for the tree and its bytes. Conflicts
stay incomplete and are never materialized or qualified; missing objects,
criss-cross bases and unsupported options fail explicitly; nothing touches the
source checkout or fetches.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.files.materialize import materialize
from ledgislate.domain.candidates import retained_git_blobs
from ledgislate.domain.errors import UnsupportedCapability
from ledgislate.wiring import FileLedger
from test_integration_cases import IntegrationFixture
from test_storage_files import listing
from platform_support import requires_execution_capture


class ResultFixture(IntegrationFixture):
    def candidate(self, case):
        return self.stored(case).candidates[-1]

    def oracle(self, source="feature", destination="main", options=()):
        """Native `git merge` in a separate clone, with the same explicit settings."""
        clone = self.base / f"oracle {len(list(self.base.glob('oracle*')))}"
        self.git(self.base, "clone", "--quiet", "--no-hardlinks", str(self.path), str(clone))
        self.git(clone, "checkout", "--quiet", "-B", "proposed", f"origin/{destination}")
        self.git(clone, "-c", "merge.renames=true", "-c", "merge.directoryRenames=conflict",
                 "merge", "--quiet", "--no-edit", *(f"-X{o}" for o in options),
                 f"origin/{source}")
        return clone, "sha1:" + self.git(clone, "rev-parse", "HEAD^{tree}")

    def materialized(self, case, name):
        root = FileLedger().admit_root(str(self.state))
        return materialize(self.candidate(case), self.base / name, store=root)

    @staticmethod
    def files(tree):
        return {p.relative_to(tree).as_posix(): p.read_bytes()
                for p in sorted(tree.rglob("*")) if p.is_file() and ".git" not in p.parts}

    def untouched(self):
        """Work tree, index bytes, refs and HEAD; object additions are allowed."""
        tree = [row for row in listing(self.path) if not str(row[0]).startswith(".git")]
        return (tree, (self.path / ".git" / "index").read_bytes(),
                self.git(self.path, "for-each-ref"), self.git(self.path, "rev-parse", "HEAD"),
                self.git(self.path, "status", "--porcelain"))

    def published(self):
        return sorted(p.name for p in (self.state / "transactions").glob("*")) \
            if (self.state / "transactions").exists() else []

    def conflicting(self):
        self.advance("src/app.py", "destination change\n")


class CleanResults(ResultFixture):
    def test_clean_merge_is_the_native_tree_and_materializes_from_owned_blobs(self):
        before = self.untouched()
        case = self.begin("clean", "--integrate", "feature", "--into", "main")["qualification"]
        candidate = self.candidate(case)
        self.assertTrue(candidate.inventory.complete)
        clone, tree = self.oracle()
        self.assertEqual(dict(candidate.context)["result_tree"], tree)
        self.assertEqual(json.loads(dict(candidate.context)["merge_config"]),
                         [["diff.renames", "true"], ["merge.conflictStyle", "merge"],
                          ["merge.directoryRenames", "conflict"], ["merge.renameLimit", "7000"],
                          ["merge.renames", "true"], ["merge.renormalize", "false"]])
        self.assertEqual({e.identity for e in candidate.inventory.entries},
                         {key for key, _ in retained_git_blobs(candidate)})
        # Even with the source repository gone, the retained bytes rebuild it.
        shutil.rmtree(clone / ".git")
        expected = self.files(clone)
        shutil.move(str(self.path), str(self.base / "moved away"))
        receipt = self.materialized(case, "tested tree")
        self.assertEqual(self.files(self.base / "tested tree"), expected)
        self.assertEqual({os.fsdecode(path): digest for path, _, _, digest in receipt.entries},
                         {name: "sha256:" + hashlib.sha256(data).hexdigest()
                          for name, data in expected.items()})
        shutil.move(str(self.base / "moved away"), str(self.path))
        self.assertEqual(self.untouched(), before)

    def test_target_drift_changes_the_tested_manifest_and_keeps_the_old_one(self):
        case = self.begin("drift", "--integrate", "feature", "--into", "main")["qualification"]
        first = self.candidate(case)
        old = self.materialized(case, "before drift")
        self.advance("test/unit/t.py", "destination moved\n")
        self.cli("refresh", "--qualification", case, *self.here(), "--request-id", "drifted")
        current = self.candidate(case)
        self.assertNotEqual(current.content_id, first.content_id)
        new = self.materialized(case, "after drift")
        changed = {os.fsdecode(p) for p, _, _, d in set(new.entries) ^ set(old.entries)}
        self.assertEqual(changed, {"test/unit/t.py"})
        root = FileLedger().admit_root(str(self.state))
        again = materialize(first, self.base / "old candidate again", store=root)
        self.assertEqual(again.entries, old.entries)  # History stays materializable.

    @requires_execution_capture
    def test_run_executes_against_the_proposed_tree(self):
        # Execution capture requires Linux process supervision (see execution-capture).
        case = self.begin("run", "--integrate", "feature", "--into", "main")["qualification"]
        ticket = self.cli("attempt", "start", "--qualification", case, "--gate", "test/unit",
                          "--request-id", "ticket")["result"]["ticket"]
        code = ("import pathlib,sys; d=pathlib.Path('src/app.py').read_text(); "
                "e=pathlib.Path('doc/readme.md').read_text(); "
                "sys.exit(0 if (d, e) == ('feature change\\n', 'destination docs\\n') else 3)")
        # Ledger options precede the program separator; the fixture's trailing
        # options then reach only the child's ignored argv.
        result = self.cli("run", "--state-root", str(self.state), "--json", "--qualification",
                          case, "--ticket", ticket, "--destination",
                          str(self.base / "private run"), "--request-id", "run", "--",
                          sys.executable, "-I", "-B", "-c", code)["result"]
        self.assertEqual(result["execution"]["returncode"], 0)
        self.assertEqual(result["execution"]["candidate"], str(self.candidate(case).id))


class RefusedResults(ResultFixture):
    def test_conflicts_stay_incomplete_and_are_never_materialized_or_qualified(self):
        self.conflicting()
        before = self.untouched()
        case = self.begin("conflict", "--integrate", "feature", "--into", "main")["qualification"]
        candidate = self.candidate(case)
        self.assertFalse(candidate.inventory.complete)
        self.assertEqual(candidate.inventory.unknown,
                         ("merge has conflicts; the resolved result is unknown: src/app.py",))
        self.assertNotIn("owned_git_blobs", dict(candidate.provenance.facts))
        with self.assertRaisesRegex(UnsupportedCapability, "incomplete"):
            self.materialized(case, "conflicted tree")
        self.done(case, "review/diff", "conflicted-review")
        gates = self.gates(case)
        self.assertEqual((gates["review/diff"]["ready"], gates["review/diff"]["applicability"]),
                         (False, "unknown"))
        self.assertEqual(self.untouched(), before)  # No conflict was resolved or applied.
        self.assertFalse((self.path / ".git" / "MERGE_HEAD").exists())

    def test_changed_strategies_change_the_result_and_its_identity(self):
        self.conflicting()
        results = {}
        for option in ("ours", "theirs"):
            case = self.begin(option, "--integrate", "feature", "--into", "main",
                              "--strategy-option", option)["qualification"]
            candidate = self.candidate(case)
            self.assertTrue(candidate.inventory.complete)
            _, tree = self.oracle(options=(option,))
            self.assertEqual(dict(candidate.context)["result_tree"], tree)
            self.materialized(case, option + " tree")
            results[option] = ((self.base / (option + " tree") / "src/app.py").read_text(),
                               candidate.content_id)
        # merge-tree's first side is the destination: `ours` keeps its change.
        self.assertEqual(results["ours"][0], "destination change\n")
        self.assertEqual(results["theirs"][0], "feature change\n")
        self.assertNotEqual(results["ours"][1], results["theirs"][1])

    def test_ambient_merge_configuration_cannot_change_the_result(self):
        default = self.candidate(self.begin("default", "--integrate", "feature", "--into",
                                            "main")["qualification"])
        self.git(self.path, "config", "merge.renames", "false")
        self.git(self.path, "config", "merge.directoryRenames", "true")
        configured = self.candidate(self.begin("configured", "--integrate", "feature", "--into",
                                               "main")["qualification"])
        self.assertEqual((configured.content_id, configured.context),
                         (default.content_id, default.context))
        self.git(self.path, "config", "merge.custom.driver", "false %A %O %B")
        error = self.cli("begin", *self.here(), "--profile", "commit", "--integrate", "feature",
                         "--into", "main", "--request-id", "driver", expect=2)["error"]
        self.assertIn("custom merge drivers", error["message"])

    def test_missing_objects_fail_explicitly_without_fetching(self):
        blob = self.git(self.path, "rev-parse", "feature:src/app.py")
        loose = self.path / ".git" / "objects" / blob[:2] / blob[2:]
        self.assertTrue(loose.exists())
        loose.chmod(0o644)
        loose.unlink()
        before = self.published()
        error = self.cli("begin", *self.here(), "--profile", "commit", "--integrate", "feature",
                         "--into", "main", "--request-id", "missing", expect=2)["error"]
        self.assertEqual(error["code"], "unsupported_capability")
        self.assertIn(blob, error["message"])
        self.assertEqual(self.published(), before)  # No case or candidate was published.

    def test_criss_cross_bases_need_an_explicit_inspected_choice(self):
        self.git(self.path, "checkout", "--quiet", "-b", "other", "main~1")
        (self.path / "test/integration/t.py").write_text("other work\n")
        self.git(self.path, "commit", "--quiet", "-am", "other work")
        other, main_tip = (self.git(self.path, "rev-parse", ref) for ref in ("other", "main"))
        self.git(self.path, "merge", "--quiet", "--no-edit", main_tip)
        self.git(self.path, "checkout", "--quiet", "main")
        self.git(self.path, "merge", "--quiet", "--no-edit", other)
        error = self.cli("begin", *self.here(), "--profile", "commit", "--integrate", "other",
                         "--into", "main", "--request-id", "criss", expect=2)["error"]
        self.assertIn("merge bases", error["message"])
        bases = self.git(self.path, "merge-base", "--all", "other", "main").split()
        case = self.begin("chosen", "--integrate", "other", "--into", "main",
                          "--merge-base", bases[0])["qualification"]
        context = dict(self.candidate(case).context)
        self.assertEqual((context["merge_base"], len(context["merge_bases"].split())),
                         ("sha1:" + bases[0], 2))
        self.cli("refresh", "--qualification", case, *self.here(), "--request-id", "kept")
        self.assertEqual(dict(self.candidate(case).context)["merge_base"], "sha1:" + bases[0])


if __name__ == "__main__":
    unittest.main()
