"""Git blobs read in one session and normalized identities reused (30.11)."""

import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.git.blobs import BlobSession, read_blob
from ledgislate.adapters.git.staged import capture_staged
from ledgislate.domain.errors import InvalidRequest
from ledgislate.services import invalidation
from ledgislate.services.invalidation import normalized_identities
from ledgislate.services.normalizers import normalize
from test_candidate_discovery import GitFixture, ident
import test_gate_normalizers
from test_cli_recording import RecordingFixture


class GitProcesses:
    """Count `cat-file` processes started, however they are started."""

    def __enter__(self):
        real_run, real_popen = subprocess.run, subprocess.Popen
        self.commands = []

        def note(command):
            if os.path.basename(str(command[0])) == "git" and "cat-file" in map(str, command):
                self.commands.append(tuple(map(str, command)))

        def run(command, *args, **kwargs):
            note(command)
            return real_run(command, *args, **kwargs)

        class Popen(real_popen):
            def __init__(process, command, *args, **kwargs):
                note(command)
                super().__init__(command, *args, **kwargs)

        self.patches = [mock.patch("subprocess.run", run), mock.patch("subprocess.Popen", Popen)]
        for patch in self.patches:
            patch.start()
        return self

    def __exit__(self, *exc):
        for patch in reversed(self.patches):
            patch.stop()


class Case:
    """The parts of a case `normalized_identities` reads: its gates' normalize rules."""

    def __init__(self, rules):
        from types import SimpleNamespace
        self.qualification = SimpleNamespace(policy=SimpleNamespace(
            gates=tuple(SimpleNamespace(inputs=r) for r in rules)))


def rules():
    from ledgislate.domain.catalogue import InputContract, InputNormalization
    from ledgislate.domain.selectors import parse_selector
    return (InputContract("declared", ("source",), normalize=(
        InputNormalization((parse_selector("src/**"),), "python-comments@1"),
        InputNormalization((parse_selector("**/*.txt"),), "whitespace@1"))),)


class Sessions(GitFixture):
    def setUp(self):
        super().setUp()
        invalidation._NORMALIZED.clear()

    def repository(self, count, name="repo"):
        path = self.repo(name)
        (path / "src").mkdir()
        for index in range(count):
            (path / "src" / f"m{index:03d}.py").write_text(f"x = {index}  # note\n")
        (path / "notes.txt").write_text("a  \r\nb\n")
        self.git(path, "add", ".")
        return path, capture_staged(ident("candidate", count), path)

    def reader(self, path, session):
        git_dir = str(path / ".git")
        return lambda identity: session.read(identity, max_bytes=1 << 20) if session else \
            read_blob(git_dir, identity, max_bytes=1 << 20)

    def test_one_git_process_whatever_the_number_of_blobs(self):
        for count in (30, 300):
            path, candidate = self.repository(count, f"repo-{count}")
            with GitProcesses() as seen, BlobSession(str(path / ".git")) as session:
                found = normalized_identities(Case(rules()), candidate,
                                              self.reader(path, session))
            with self.subTest(count=count):
                self.assertEqual(len(seen.commands), 1)  # 3 per blob before 30.11.
                self.assertEqual(len(found), len(candidate.inventory.entries))

    def test_identities_equal_normalizing_the_raw_bytes(self):
        path, candidate = self.repository(20)
        with BlobSession(str(path / ".git")) as session:
            found = normalized_identities(Case(rules()), candidate, self.reader(path, session))
        for entry in candidate.inventory.entries:
            name = "python-comments@1" if entry.path.startswith(b"src/") else "whitespace@1"
            raw = subprocess.run(["git", "cat-file", "blob", entry.identity.split(":", 1)[1]],
                                 cwd=path, capture_output=True, check=True).stdout
            self.assertEqual(found[(name, entry.identity)], normalize(name, raw))

    def test_repeat_calls_reuse_identities_and_never_cache_unavailable_bytes(self):
        path, candidate = self.repository(10)
        calls = []

        def counted(identity):
            calls.append(identity)
            return read_blob(str(path / ".git"), identity, max_bytes=1 << 20)

        first = normalized_identities(Case(rules()), candidate, counted)
        self.assertEqual(len(calls), len(candidate.inventory.entries))  # One read per blob.
        calls.clear()
        self.assertEqual(normalized_identities(Case(rules()), candidate, counted), first)
        self.assertEqual(calls, [])  # Pure results come from memory.
        invalidation._NORMALIZED.clear()
        self.assertEqual(normalized_identities(Case(rules()), candidate, lambda i: None), {})
        # Unavailable bytes were not remembered: once available, they normalize.
        self.assertEqual(normalized_identities(Case(rules()), candidate, counted), first)

    def test_the_session_keeps_every_blob_guarantee(self):
        path, candidate = self.repository(3)
        git_dir = str(path / ".git")
        entry = candidate.inventory.entries[0]
        self.git(path, "commit", "--quiet", "-m", "c")
        tree = "sha1:" + self.git(path, "rev-parse", "HEAD^{tree}")
        with BlobSession(git_dir) as session:
            with self.assertRaisesRegex(InvalidRequest, "is a tree, not a blob"):
                session.read(tree, max_bytes=1 << 20)
            with self.assertRaisesRegex(InvalidRequest, "over the 3-byte limit"):
                session.read(entry.identity, max_bytes=3)
            # After both refusals the session is still in step.
            self.assertEqual(session.read(entry.identity, max_bytes=1 << 20),
                             (path / os.fsdecode(entry.path)).read_bytes())
            self.assertIsNone(session.read("sha1:" + "0" * 40, max_bytes=1 << 20))
            with self.assertRaisesRegex(InvalidRequest, "not a Git object identity"):
                session.read("sha1:xyz", max_bytes=10)
        # A replacement object is never served in place of the recorded one.
        (path / "replacement.txt").write_text("replacement bytes\n")
        replacement = self.git(path, "hash-object", "-w", "replacement.txt")
        self.git(path, "replace", entry.identity.split(":", 1)[1], replacement)
        with BlobSession(git_dir) as session:
            self.assertEqual(session.read(entry.identity, max_bytes=1 << 20),
                             (path / os.fsdecode(entry.path)).read_bytes())


class EndToEndSession(RecordingFixture):
    """The CLI's normalizing impact reads its blobs through one session."""

    def setUp(self):
        # The normalizing gate of test_gate_normalizers, without re-running its tests.
        super().setUp()
        gn = test_gate_normalizers
        self.write("src/app.py", gn.SOURCE)
        (self.state / "GATES.md").write_text(gn.WAIVABLE.replace(gn.UNIT_INPUTS, gn.NORMALIZING))
        self.cli("begin", *self.here(), "--profile", "commit", "--request-id", "normalizing")

    write = test_gate_normalizers.EndToEnd.write

    def test_impact_reads_blobs_in_one_session(self):
        invalidation._NORMALIZED.clear()
        for index in range(25):
            self.write(f"src/m{index:02d}.py", b"x = %d\n" % index)
        with GitProcesses() as seen:
            self.cli("impact", *self.here())
        batches = [c for c in seen.commands if "--batch" in c]
        self.assertEqual(len(batches), 1, seen.commands)
        self.assertFalse([c for c in seen.commands if "-t" in c or "-s" in c])


if __name__ == "__main__":
    unittest.main()
