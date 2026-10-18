"""Task 15.02: native post-rewrite input and versioned explicit mapping imports.

A plain post-rewrite hook (not an owned forwarder) passes Git's actual input to
`ledgislate rewrite import --post-rewrite`, keeping a copy of the bytes it
received. Amend, rebase and interactive squash callbacks are imported exactly;
split and drop come from explicit mapping files. Bad input and the native
version policy are refused with nothing published, repeats replay, and an
interrupted publication is recovered and finished once.
"""

import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.lineage import reuse_basis
from ledgislate.wiring import FileLedger
from test_git_commit_wrapper import RUNTIME
from test_hooks_install import HookFixture


class RewriteFixture(HookFixture):
    def setUp(self):
        super().setUp()
        self.received = self.base / "received input"
        command = (f"PYTHONPATH={shlex.quote(RUNTIME)} {shlex.quote(sys.executable)} -B -m "
                   f"ledgislate rewrite import --post-rewrite \"$1\" --repository \"$PWD\" "
                   f"--state-root {shlex.quote(str(self.state))} --json")
        hook = self.path / ".git" / "hooks" / "post-rewrite"
        # Keep the exact bytes Git sent, then hand the same bytes to the importer.
        hook.write_text(f"#!/bin/sh\ntee -a {shlex.quote(str(self.received))} | {command} "
                        f">> {shlex.quote(str(self.base / 'imports.jsonl'))}\n")
        hook.chmod(0o755)

    def run_git(self, *args, env=None):
        return subprocess.run(["git", *args], cwd=self.path, check=True, capture_output=True,
                              text=True, env={**self.env, **(env or {})}).stdout.strip()

    def commit(self, name):
        (self.path / f"{name}.txt").write_text(name + "\n")
        self.run_git("add", ".")
        self.run_git("commit", "--quiet", "-m", name)
        return "sha1:" + self.run_git("rev-parse", "HEAD")

    def imports(self):
        path = self.base / "imports.jsonl"
        return [json.loads(line)["result"] for line in path.read_text().splitlines()] \
            if path.exists() else []

    def importer(self, *args, data=b"", expect=0):
        completed = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "rewrite", "import", "--repository",
             str(self.path), "--state-root", str(self.state), "--json", *args],
            input=data, capture_output=True, timeout=120,
            env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(completed.returncode, expect, (completed.stdout, completed.stderr))
        text = completed.stdout or completed.stderr.splitlines()[-1]
        return json.loads(text)

    def lineage(self):
        ledger = FileLedger()
        return ledger.load_lineage(ledger.admit_root(str(self.state)))

    def mapping(self, document, name="map.json"):
        path = self.base / name
        path.write_text(json.dumps(document))
        return path


class NativeCallbacks(RewriteFixture):
    def test_amend_callback_is_imported_exactly_once(self):
        old = self.commit("first")
        self.run_git("commit", "--quiet", "--amend", "-m", "first, reworded")
        new = "sha1:" + self.run_git("rev-parse", "HEAD")
        [result] = self.imports()
        raw = self.received.read_bytes()
        self.assertEqual(raw, f"{old[5:]} {new[5:]}\n".encode())
        self.assertEqual((result["operation"], result["shapes"], result["verification"]),
                         ("amend", ["one_to_one"], ["verified"]))
        self.assertEqual(result["source"], {"kind": "post-rewrite",
                                            "reference": "post-rewrite:amend",
                                            "digest": "sha256:" + hashlib.sha256(raw).hexdigest()})
        [event] = self.lineage().events
        self.assertEqual(event.relations[0].edges(), ((old, new),))
        # The same callback bytes again replay the original publication.
        again = self.importer("--post-rewrite", "amend", data=raw)["result"]
        self.assertEqual((again["request_id"], again["publication"]["state"]),
                         (result["request_id"], "replayed"))
        self.assertEqual(len(self.lineage().events), 1)

    def test_rebase_callback_maps_each_commit(self):
        self.run_git("checkout", "--quiet", "-b", "topic")
        first, second = self.commit("one"), self.commit("two")
        self.run_git("checkout", "--quiet", "main")
        self.commit("main moved")
        self.run_git("checkout", "--quiet", "topic")
        self.run_git("rebase", "--quiet", "main")
        [result] = self.imports()
        self.assertEqual((result["operation"], result["shapes"]),
                         ("rebase", ["one_to_one", "one_to_one"]))
        [event] = self.lineage().events
        self.assertEqual([r.originals for r in event.relations], [(first,), (second,)])

    def test_interactive_squash_callbacks_record_every_original(self):
        self.run_git("checkout", "--quiet", "-b", "topic")
        originals = [self.commit(n) for n in ("one", "two", "three")]
        self.run_git("rebase", "--quiet", "-i", "main", env={
            "GIT_SEQUENCE_EDITOR": "sed -i.bak -e '2,3s/^pick/fixup/'", "GIT_EDITOR": "true"})
        final = "sha1:" + self.run_git("rev-parse", "HEAD")
        results = self.imports()
        # Git's internal fixup amends arrive first, then the rebase summary.
        self.assertEqual([r["operation"] for r in results][-1], "rebase")
        self.assertEqual(results[-1]["shapes"], ["many_to_one"])
        lineage = self.lineage()
        self.assertEqual(len(lineage.events), len(results))
        basis = reuse_basis(lineage, lineage.events[0].repository, final)
        self.assertTrue(set(originals) <= set(basis["originals"]))
        self.assertFalse(basis["clearance_copied"])

    def test_a_dropped_rebase_commit_is_not_invented_into_the_map(self):
        self.run_git("checkout", "--quiet", "-b", "topic")
        kept, dropped = self.commit("kept"), self.commit("dropped")
        self.run_git("rebase", "--quiet", "-i", "main", env={
            "GIT_SEQUENCE_EDITOR": "sed -i.bak -e '2s/^pick/drop/'", "GIT_EDITOR": "true"})
        named = {o for e in self.lineage().events for r in e.relations
                 for o in r.originals + r.replacements}
        # Git reported only what it rewrote; no relation is guessed for the rest.
        self.assertNotIn(dropped, named)
        if self.imports():
            self.assertIn(kept, named)


class ExplicitMappings(RewriteFixture):
    def test_split_and_drop_imports_with_missing_objects_and_replay(self):
        whole = self.commit("whole")
        self.run_git("reset", "--quiet", "--hard", "HEAD~1")
        part_a, part_b = self.commit("part a"), self.commit("part b")
        gone = "9" * 40  # Never existed here.
        split = self.mapping({"ledgislate_rewrite_map": 1, "operation": "split",
                              "object_format": "sha1", "tool": "manual split",
                              "relations": [{"originals": [whole],
                                             "replacements": [part_a[5:], part_b]}]},
                             "split.json")
        result = self.importer("--file", str(split))["result"]
        self.assertEqual((result["shapes"], result["verification"], result["source"]["kind"]),
                         (["one_to_many"], ["verified"], "mapping-import"))
        self.assertEqual(result["source"]["reference"], "file:split.json (manual split)")
        drop = self.mapping({"ledgislate_rewrite_map": 1, "operation": "drop",
                             "object_format": "sha1",
                             "relations": [{"originals": [gone], "dropped": True}]}, "drop.json")
        dropped = self.importer("--file", str(drop))["result"]
        self.assertEqual((dropped["shapes"], dropped["verification"]), (["dropped"], ["unknown"]))
        self.assertEqual(self.importer("--file", str(split))["result"]["publication"]["state"],
                         "replayed")
        self.assertEqual(len(self.lineage().events), 2)
        conflicting = self.mapping({"ledgislate_rewrite_map": 1, "operation": "amend",
                                    "object_format": "sha1",
                                    "relations": [{"originals": [whole],
                                                   "replacements": ["8" * 40]}]}, "other.json")
        error = self.importer("--file", str(conflicting), expect=2)["error"]
        self.assertEqual(error["code"], "conflict")
        self.assertEqual(len(self.lineage().events), 2)

    def test_mapping_is_recorded_exactly_without_branch_or_head_heuristics(self):
        head = self.commit("current")
        stranger_old, stranger_new = "a" * 40, "b" * 40  # Unrelated to any ref.
        path = self.mapping({"ledgislate_rewrite_map": 1, "operation": "unknown",
                             "object_format": "sha1",
                             "relations": [{"originals": [stranger_old],
                                            "replacements": [stranger_new]}]})
        self.importer("--file", str(path))
        self.run_git("branch", "-m", "main", "renamed")
        [event] = self.lineage().events
        self.assertEqual(event.relations[0].edges(),
                         (("sha1:" + stranger_old, "sha1:" + stranger_new),))
        self.assertNotIn(head, event.relations[0].originals + event.relations[0].replacements)


class BadInput(RewriteFixture):
    def test_native_input_and_its_version_policy(self):
        old, new = "1" * 40, "2" * 40
        cases = {
            "extra fields": (b"%s %s squash\n" % (old.encode(), new.encode()), "amend"),
            "without a newline": (f"{old} {new}".encode(), "amend"),
            "is not '<old> <new>'": (f"{old}\n".encode(), "rebase"),
            "full sha1:/sha256:": (f"{old[:39]} {new}\n".encode(), "rebase"),
            "full sha1:/sha256: object ID, not 'sha1:3333": (f"{'3' * 64} {new}\n".encode(),
                                                            "rebase"),
            "not 'merge'": (f"{old} {new}\n".encode(), "merge"),
            "names no rewritten commit": (b"", "amend"),
            "not ASCII": ("é é\n".encode(), "amend"),
        }
        for message, (data, command) in cases.items():
            with self.subTest(message):
                error = self.importer("--post-rewrite", command, data=data, expect=2)["error"]
                self.assertEqual(error["code"], "invalid_request")
                self.assertIn(message, error["message"])
        self.assertEqual(self.lineage().events, ())

    def test_mapping_file_version_policy_and_shape_errors(self):
        base = {"ledgislate_rewrite_map": 1, "operation": "drop", "object_format": "sha1",
                "relations": [{"originals": ["1" * 40], "dropped": True}]}
        cases = {
            "version 2": base | {"ledgislate_rewrite_map": 2},
            "not understood: comment": base | {"comment": "x"},
            "exactly originals and one of": base | {"relations": [
                {"originals": ["1" * 40], "dropped": True, "replacements": ["2" * 40]}]},
            "declares 'sha256'": base | {"object_format": "sha256"},
            "cannot produce": base | {"operation": "amend"},
            "not a sha1 object": base | {"relations": [{"originals": ["sha256:" + "1" * 64],
                                                        "dropped": True}]},
        }
        for message, document in cases.items():
            with self.subTest(message):
                error = self.importer("--file", str(self.mapping(document)), expect=2)["error"]
                self.assertIn(message, error["message"])
        (self.base / "broken.json").write_text("{not json")
        self.assertIn("UTF-8 JSON", self.importer("--file", str(self.base / "broken.json"),
                                                  expect=2)["error"]["message"])
        self.assertIn("exactly one input", self.importer(expect=2)["error"]["message"])
        self.assertEqual(self.lineage().events, ())

    def test_interrupted_publication_is_recovered_and_finished_once(self):
        path = self.mapping({"ledgislate_rewrite_map": 1, "operation": "drop",
                             "object_format": "sha1",
                             "relations": [{"originals": ["4" * 40], "dropped": True}]})
        first = self.mapping({"ledgislate_rewrite_map": 1, "operation": "drop",
                              "object_format": "sha1",
                              "relations": [{"originals": ["6" * 40], "dropped": True}]}, "f.json")
        self.importer("--file", str(first))  # The first publication creates the history.
        transactions = self.state / "transactions"
        transactions.chmod(0o555)
        self.addCleanup(transactions.chmod, 0o755)
        failed = self.importer("--file", str(path), "--request-id", "interrupted", expect=3)
        self.assertEqual(failed["error"]["code"], "storage_failure")
        transactions.chmod(0o755)
        from ledgislate.storage.recovery import recover
        recover(FileLedger().admit_root(str(self.state)))
        finished = self.importer("--file", str(path), "--request-id", "interrupted")["result"]
        self.assertIn(finished["publication"]["state"], ("published", "replayed"))
        self.assertEqual(len(self.lineage().events), 2)
        again = self.importer("--file", str(path), "--request-id", "interrupted")["result"]
        self.assertEqual(again["publication"]["state"], "replayed")
        other = self.mapping({"ledgislate_rewrite_map": 1, "operation": "drop",
                              "object_format": "sha1",
                              "relations": [{"originals": ["5" * 40], "dropped": True}]}, "o.json")
        error = self.importer("--file", str(other), "--request-id", "interrupted", expect=2)
        self.assertEqual(len(self.lineage().events), 2)  # Same request, other bytes: refused.
        self.assertIn(error["error"]["code"], ("conflict", "invalid_request"))


if __name__ == "__main__":
    unittest.main()
