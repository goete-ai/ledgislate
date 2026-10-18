"""Independent real-Git oracles for every declared 12.01 content mode."""

from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import shlex
import subprocess
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.git.invocation import (CommitInvocationAdapter, capabilities,
                                                capture_invocation, parse_invocation)
from ledgislate.adapters.files.materialize import materialize
from ledgislate.domain.errors import Conflict, InvalidRequest, UnsupportedCapability
from ledgislate.services.adapters import AdapterRegistry, capture_candidate
from ledgislate.storage.files import create_root
from test_candidate_discovery import GitFixture, ident
from test_storage_files import listing

CID = ident("candidate", 701)


class InvocationCapture(GitFixture):
    def populated(self, *, options=()):
        path = self.repo(f"source {next(self.numbers)} 雪", options=options)
        for name in ("a.txt", "b.txt", "gone.txt", "dir/x.txt", "dir/y.txt", "literal[1].txt",
                     "space ' quote.txt", "line\nbreak.txt", "--all"):
            target = path / name
            target.parent.mkdir(exist_ok=True)
            target.write_text("base " + name + "\n")
        self.git(path, "add", ".")
        self.git(path, "commit", "--quiet", "-m", "base")
        (path / "a.txt").write_text("staged A\n")
        (path / "b.txt").write_text("staged B\n")
        self.git(path, "add", "a.txt", "b.txt")
        for name in ("a.txt", "b.txt", "dir/x.txt", "dir/y.txt", "literal[1].txt",
                     "space ' quote.txt", "line\nbreak.txt", "--all"):
            (path / name).write_text("working " + name + "\n")
        (path / "new.txt").write_text("new untracked\n")
        (path / "gone.txt").unlink()
        return path

    def capture(self, path, argv, **kwargs):
        source = Path(self.git(path, "rev-parse", "--show-toplevel"))
        index = Path(kwargs.get("index_file") or self.git(path, "rev-parse", "--path-format=absolute", "--git-path", "index"))
        common = Path(self.git(path, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        before = (listing(source), listing(common), index.read_bytes() if index.exists() else None,
                  index.stat().st_mtime_ns if index.exists() else None)
        result = capture_invocation(CID, path, tuple(argv), **kwargs)
        after = (listing(source), listing(common), index.read_bytes() if index.exists() else None,
                 index.stat().st_mtime_ns if index.exists() else None)
        self.assertEqual(before, after, "inspection changed the source or real index")
        return result

    def oracle(self, path, argv, **kwargs):
        candidate = self.capture(path, argv, **kwargs)
        expected_parent = self.git(path, "rev-parse", "HEAD")
        env = {} if "index_file" not in kwargs else {"GIT_INDEX_FILE": str(kwargs["index_file"])}
        self.git(path, "commit", "--quiet", "--allow-empty", "-m", "actual oracle", *argv, env=env)
        algorithm = self.git(path, "rev-parse", "--show-object-format")
        self.assertEqual(dict(candidate.context)["tree"],
                         algorithm + ":" + self.git(path, "rev-parse", "HEAD^{tree}"))
        self.assertEqual(dict(candidate.context)["parents"], algorithm + ":" + expected_parent)
        rows = subprocess.run(["git", "ls-tree", "-rz", "--full-tree", "HEAD"], cwd=path,
                              env=self.env, capture_output=True, check=True).stdout
        expected = []
        for row in filter(None, rows.split(b"\0")):
            meta, name = row.split(b"\t", 1)
            mode, kind, oid = meta.decode().split()
            expected.append((name, mode, algorithm + ":" + oid))
        self.assertEqual([(e.path, e.mode, e.identity) for e in candidate.inventory.entries], sorted(expected))
        return candidate

    def test_native_modes_and_partial_staging(self):
        for argv, mode in (((), "staged"), (("--all",), "all"), (("-am", "msg"), "all"),
                           (("a.txt",), "paths"), (("--only", "a.txt"), "only"),
                           (("-i", "a.txt", "b.txt"), "include"),
                           (("--include", "gone.txt"), "include"),
                           (("--only", "gone.txt"), "only")):
            with self.subTest(argv=argv):
                candidate = self.oracle(self.populated(), argv)
                self.assertEqual(dict(candidate.provenance.facts)["mode"], mode)
                self.assertEqual(json.loads(dict(candidate.provenance.facts)["argv"]), list(argv))

    def test_native_pathspec_magic_quoting_and_nested_cwd(self):
        for args in (("--", ":(literal)literal[1].txt"), ("--", "space ' quote.txt"),
                     ("--", "line\nbreak.txt"), ("--", "--all"),
                     ("--", ":(glob)dir/*.txt", ":(exclude)dir/y.txt"),
                     ("--include", "--", ":(top,literal)a.txt")):
            with self.subTest(args=args):
                self.oracle(self.populated(), args)
        self.oracle(self.populated() / "dir", ("--", "x.txt", ":(top)b.txt"))

    def test_alternate_indexes_for_each_mode(self):
        for argv in ((), ("-a",), ("a.txt",), ("-o", "a.txt"), ("-i", "a.txt")):
            with self.subTest(argv=argv):
                path = self.populated()
                alternate = self.base / f"index {next(self.numbers)} 雪"
                self.git(path, "read-tree", "HEAD", env={"GIT_INDEX_FILE": str(alternate)})
                before = (path / ".git" / "index").read_bytes()
                candidate = self.oracle(path, argv, index_file=alternate)
                self.assertEqual(dict(candidate.provenance.facts)["index"], str(alternate))
                self.assertEqual((path / ".git" / "index").read_bytes(), before)

    def test_modes_symlinks_deletions_and_filemode_false(self):
        for argv in (("-a",), ("-o", "a.txt", "b.txt", "gone.txt"),
                     ("-i", "a.txt", "b.txt", "gone.txt")):
            for filemode in ("true", "false"):
                with self.subTest(argv=argv, filemode=filemode):
                    path = self.populated()
                    self.git(path, "config", "core.filemode", filemode)
                    (path / "a.txt").chmod(0o755)
                    (path / "b.txt").unlink()
                    (path / "b.txt").symlink_to("a.txt")
                    self.oracle(path, argv)

    def test_unborn_detached_intent_to_add_and_sha256(self):
        for argv in ((), ("-a",), ("-o", "a.txt"), ("-i", "a.txt")):
            path = self.repo(f"unborn-{next(self.numbers)}", commit=False)
            (path / "a.txt").write_text("new\n")
            self.git(path, "add", "a.txt")
            candidate = self.capture(path, argv)
            self.assertEqual(dict(candidate.context)["parents"], "")
            self.git(path, "commit", "-m", "new", *argv)
            self.assertEqual(dict(candidate.context)["tree"], "sha1:" + self.git(path, "rev-parse", "HEAD^{tree}"))
        path = self.populated(options=("--object-format=sha256",))
        self.git(path, "checkout", "--detach", "HEAD")
        self.git(path, "add", "--intent-to-add", "new.txt")
        self.oracle(path, ("-a",))
        path = self.populated()
        self.git(path, "add", "--intent-to-add", "new.txt")
        self.oracle(path, ())

    def test_staged_new_file_is_selected_by_only(self):
        path = self.populated()
        self.git(path, "add", "new.txt")
        (path / "new.txt").write_text("working new\n")
        self.oracle(path, ("--only", "new.txt"))

    def test_conflicts_unsupported_and_unmatched_paths_do_not_mutate(self):
        path = self.populated()
        for argv in (("-a", "a.txt"), ("-ai", "a.txt"), ("-o",), ("--include",),
                     ("--only", "no-such-file"), ("--only", "new.txt"),
                     ("--no-edit",), ("--signoff",), ("-p",), ("--interactive",), ("--future-mode",),
                     ("--pathspec-from-file=-",), ("-F", "message.txt"), ("--al",)):
            with self.subTest(argv=argv):
                before = listing(path)
                with self.assertRaises((InvalidRequest, UnsupportedCapability)):
                    capture_invocation(CID, path, argv)
                self.assertEqual(listing(path), before)

    def test_include_of_an_untracked_path_follows_native_git(self):
        # Git versions differ here: newer Git refuses the untracked path, Git
        # 2.43 adds it. Native Git on an exact copy is the oracle either way;
        # capture never substitutes `git add` or an assumed refusal.
        path = self.populated()
        copy = self.base / f"native include {next(self.numbers)}"
        shutil.copytree(path, copy, symlinks=True)
        result = subprocess.run(["git", "-c", "commit.gpgSign=false", "commit", "--include",
                                 "-m", "oracle", "--", "new.txt"],
                                cwd=copy, env=self.env, capture_output=True)
        if result.returncode:
            self.assertIn(b"did not match any file(s) known to git", result.stderr)
            before = listing(path)
            with self.assertRaisesRegex(InvalidRequest, "known to git"):
                capture_invocation(CID, path, ("--include", "new.txt"))
            self.assertEqual(listing(path), before)
        else:
            self.oracle(path, ("--include", "new.txt"))

    def test_filter_and_hooks_are_not_executed_by_inspection(self):
        path = self.populated()
        marker = self.base / "hook-ran"
        hook = path / ".git" / "hooks" / "pre-commit"
        hook.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 1\n")
        hook.chmod(0o755)
        self.capture(path, ("-a",))
        self.assertFalse(marker.exists())
        (path / ".gitattributes").write_text("*.txt filter=evil\n")
        self.git(path, "config", "filter.evil.clean", f"touch '{marker}'; cat")
        self.git(path, "config", "filter.evil.required", "true")
        with self.assertRaisesRegex(UnsupportedCapability, "conversion attributes"):
            capture_invocation(CID, path, ("-a",))
        self.assertFalse(marker.exists())
        # Positive control: the real tool invokes this filter when asked to stage.
        self.git(path, "add", "a.txt")
        self.assertTrue(marker.exists())

    def test_retained_unstaged_blobs_materialize_after_source_removal(self):
        path = self.populated()
        root = create_root(self.base / "ledger")
        candidate = self.capture(path, ("-a",), store=root)
        expected = (path / "a.txt").read_bytes()
        shutil.rmtree(path)
        destination = self.base / "materialized"
        materialize(candidate, destination, store=root)
        self.assertEqual((destination / "a.txt").read_bytes(), expected)
        self.assertFalse((destination / "new.txt").exists())
        self.assertFalse((destination / "gone.txt").exists())
        text = dict(candidate.provenance.facts)["owned_git_blobs"]
        mapping = json.loads(text)
        key = next(iter(mapping))
        digest = mapping[key].split(":")[1]
        (root.path / "objects" / "sha256" / digest).unlink()
        with self.assertRaisesRegex(UnsupportedCapability, "unavailable"):
            materialize(candidate, self.base / "missing", store=root)

    def test_linked_worktree_and_assume_unchanged_use_native_semantics(self):
        source = self.populated()
        linked = self.base / "linked worktree 雪"
        self.git(source, "worktree", "add", "--quiet", "--detach", str(linked), "HEAD")
        (linked / "a.txt").write_text("linked staged\n")
        self.git(linked, "add", "a.txt")
        (linked / "a.txt").write_text("linked working\n")
        self.oracle(linked, ("--all",))
        self.assertEqual((source / "a.txt").read_text(), "working a.txt\n")
        for argv in ((), ("--all",), ("--only", "a.txt"), ("--include", "a.txt")):
            with self.subTest(argv=argv):
                path = self.populated()
                self.git(path, "update-index", "--assume-unchanged", "a.txt")
                self.oracle(path, argv)

    def test_refused_index_contexts_and_ambient_overrides_are_read_only(self):
        for setup, diagnostic in ((lambda p: self.git(p, "update-index", "--split-index"), "split"),
                (lambda p: self.git(p, "update-index", "--skip-worktree", "a.txt"), "skip-worktree"),
                (lambda p: self.git(p, "config", "core.fsmonitor", "true"), "fsmonitor"),
                (lambda p: (p / ".git/MERGE_HEAD").write_text(self.git(p, "rev-parse", "HEAD") + "\n"), "MERGE_HEAD")):
            with self.subTest(diagnostic=diagnostic):
                path = self.populated()
                setup(path)
                before = listing(path)
                with self.assertRaisesRegex(UnsupportedCapability, diagnostic):
                    capture_invocation(CID, path, ("--all",))
                self.assertEqual(listing(path), before)
        path = self.populated()
        for name in ("GIT_INDEX_FILE", "GIT_DIR", "GIT_LITERAL_PATHSPECS"):
            with self.subTest(name=name), mock.patch.dict(os.environ, {name: "1"}):
                before = listing(path)
                with self.assertRaisesRegex(UnsupportedCapability, name):
                    capture_invocation(CID, path, ("--all",))
                self.assertEqual(listing(path), before)
        alternate = self.base / "explicit.index"
        self.git(path, "read-tree", "HEAD", env={"GIT_INDEX_FILE": str(alternate)})
        with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": "/nonexistent-ambient-index"}):
            captured = capture_invocation(CID, path, ("--all",), index_file=alternate)
        self.assertEqual(dict(captured.provenance.facts)["index"], str(alternate))

    def test_unmerged_entries_and_nested_conversion_attributes_refuse(self):
        path = self.populated()
        oid = self.git(path, "rev-parse", "HEAD:a.txt")
        self.git(path, "update-index", "--force-remove", "a.txt")
        result = subprocess.run(["git", "update-index", "--index-info"], cwd=path, env=self.env,
            input=f"100644 {oid} 1\ta.txt\n100644 {oid} 2\ta.txt\n".encode(), capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        before = listing(path)
        with self.assertRaisesRegex(Conflict, "unmerged"):
            capture_invocation(CID, path, ("--all",))
        self.assertEqual(listing(path), before)
        path = self.populated()
        (path / "dir/.gitattributes").write_text("x.txt text eol=crlf\n")
        before = listing(path)
        with self.assertRaisesRegex(UnsupportedCapability, "conversion attributes"):
            capture_invocation(CID, path, ("--only", "dir/x.txt"))
        self.assertEqual(listing(path), before)

    def test_ledger_state_cannot_become_selected_commit_content(self):
        path = self.populated()
        root = create_root(path / "ledger")
        self.git(path, "add", "ledger")
        before = listing(path)
        with self.assertRaisesRegex(UnsupportedCapability, "local ledger state"):
            capture_invocation(CID, path, (), store=root)
        self.assertEqual(listing(path), before)

    def test_v4_compressed_index_names_and_sha256_are_native(self):
        for options in ((), ("--object-format=sha256",)):
            with self.subTest(options=options):
                path = self.populated(options=options)
                self.git(path, "update-index", "--index-version=4")
                self.assertEqual(int.from_bytes((path / ".git/index").read_bytes()[4:8], "big"), 4)
                self.oracle(path, ("--all",))

    def test_fsmonitor_command_is_not_executed_during_inspection(self):
        path = self.populated()
        marker = self.base / "fsmonitor-ran"
        hook = self.base / "fsmonitor.sh"
        hook.write_text(f"#!/bin/sh\ntouch '{marker}'\nprintf '\\0'\n")
        hook.chmod(0o755)
        self.git(path, "config", "core.fsmonitor", "sh " + shlex.quote(str(hook)))
        before = listing(path)
        with self.assertRaisesRegex(UnsupportedCapability, "fsmonitor"):
            capture_invocation(CID, path, ("--all",))
        self.assertFalse(marker.exists())
        self.assertEqual(listing(path), before)
        self.git(path, "status", "--porcelain")
        self.assertTrue(marker.exists(), "the actual Git command must be a positive control")

    def test_valid_cached_tree_and_racy_clean_index_preserve_native_decisions(self):
        for argv in ((), ("--all",), ("--only", "a.txt"), ("--include", "a.txt")):
            with self.subTest(argv=argv):
                path = self.populated()
                self.git(path, "write-tree")
                self.oracle(path, argv)
        path = self.populated()
        self.git(path, "config", "core.trustctime", "false")
        self.git(path, "config", "core.checkstat", "minimal")
        file = path / "a.txt"
        file.write_text("same-size-base\n")
        # Put the index and cached file mtime into the same second, so native
        # Git cannot trust stat equality after a writer restores that mtime.
        stamp = 1_700_000_000_000_000_000
        os.utime(file, ns=(stamp, stamp))
        self.git(path, "add", "a.txt")
        os.utime(path / ".git/index", ns=(stamp, stamp))
        file.write_text("same-size-edit\n")
        os.utime(file, ns=(stamp, stamp))
        candidate = self.oracle(path, ("--all",))
        blob = next(e for e in candidate.inventory.entries if e.path == b"a.txt")
        expected = self.git(path, "hash-object", "--no-filters", "a.txt")
        self.assertEqual(blob.identity, "sha1:" + expected,
                         "the independent real commit must select the changed working bytes")

    def test_registry_and_closed_capabilities(self):
        path = self.populated()
        registry = AdapterRegistry((CommitInvocationAdapter(),))
        candidate = capture_candidate(registry, CID, "git.commit",
                                      (("path", str(path)), ("argv", '["-a"]')))
        self.assertEqual(candidate.provenance.adapter, "git.invocation")
        report = capabilities()
        self.assertEqual(report["modes"], ["staged", "all", "paths", "only", "include"])
        report["modes"].clear()
        self.assertEqual(len(capabilities()["modes"]), 5)
        for argv in ([], "-a", (None,), ("\0",)):
            with self.assertRaises(InvalidRequest):
                parse_invocation(argv)


if __name__ == "__main__":
    unittest.main()
