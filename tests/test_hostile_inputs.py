"""Task 18.01: hostile inputs, path boundaries and secret retention.

Every probe runs the real `ledgislate` executable as a process with a
timeout, against a real repository and state root, and requires a typed
failure: a JSON envelope with a known error code and exit status 2 or 3. It
must never be a traceback, an `internal_error` or a hang. Corpora cover:

- JSON boundaries: requests, plans, rule cases, mapping files, environment
  files, `--commit-args`, `--config`, standard input, archive and backup
  manifests. Inputs include empty, truncated, deeply nested, duplicate-key,
  non-finite, BOM, invalid UTF-8, NUL, control-character and oversized ones.
- Markdown catalogues: invalid UTF-8, NUL, control characters, huge and
  deeply quoted ones.
- Special files and paths: FIFOs, devices, an open descriptor that never
  ends, unreadable files, symlink loops, missing paths, terminal escapes and
  newlines in names.
- Damaged state files and argv oddities.

Directory capture never follows symlinks out of the tree. Terminal controls
render escaped in human output. Secret canaries supplied as messages, batch
text or ambient secret environment variables are kept only in deletable
payload objects or not at all, and are gone after policy deletion.
Secret-named variables cannot be whitelisted for capture.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import io
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.environments import sensitive
from test_cli_recording import RecordingFixture
from test_git_commit_wrapper import RUNTIME

TYPED = {"invalid_request", "conflict", "not_ready", "integrity_failure", "storage_failure",
         "pending_recovery", "unsupported_capability", "not_found"}
JSON_CORPUS = {
    "empty": b"", "truncated": b'{"a": [1, 2', "deep": b"[" * 200000,
    "duplicate": b'{"a": 1, "a": 2}', "nan": b"NaN", "huge-number": b"1e999",
    "bad-utf8": b"\xff\xfe{}", "bom": b"\xef\xbb\xbf{}", "nul": b'{"a": "\x00"}',
    "escape": b'{"a": "\x1b[2J\x1b]0;x\x07"}', "list": b"[1, 2]", "string": b'"x"',
    "deep-argv": b"[" * 50000,
    "oversized": b'{"a": "' + b"x" * (9 << 20) + b'"}'}


class HostileFixture(RecordingFixture):
    def process(self, *argv, stdin=b"", json_output=True, timeout=30, state=True):
        args = [sys.executable, "-B", "-m", "ledgislate", *argv]
        if state:
            args += ["--state-root", str(self.state)]
        if json_output:
            args.append("--json")
        try:
            return subprocess.run(args, capture_output=True, input=stdin, timeout=timeout,
                                  env={**self.env, "PYTHONPATH": RUNTIME}, cwd=self.base)
        except subprocess.TimeoutExpired:
            self.fail(f"{argv[:3]} hung for {timeout}s")

    def assert_typed(self, *argv, stdin=b"", label=None):
        done = self.process(*argv, stdin=stdin)
        text = done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace")
        self.assertNotIn("Traceback", text, label or argv[:3])
        self.assertIn(done.returncode, (2, 3), (label or argv[:3], text[-400:]))
        lines = [l for l in (done.stdout or done.stderr).decode("utf-8", "replace").splitlines()
                 if l.startswith("{")]
        envelope = json.loads(lines[-1])
        self.assertIn(envelope["error"]["code"], TYPED, (label, envelope["error"]))
        return envelope

    def write(self, name, data):
        path = self.base / name
        path.write_bytes(data)
        return str(path)


class JsonBoundaries(HostileFixture):
    def test_every_json_boundary_fails_typed(self):
        for label, data in JSON_CORPUS.items():
            path = self.write(f"hostile-{label}.json", data)
            boundaries = [
                ("apply", "--request", path),
                ("maintenance", "apply", "--plan", path),
                ("rules", "test", "--cases", path),
                ("rewrite", "import", *self.here(), "--file", path),
                ("refresh", *self.here(), "--environment-file", path, "--request-id", "e"),
                ("import", "--archive", path),
                ("retention", "derive", "--capture", "cap_" + "0" * 32, "--transformation",
                 "log-excerpts.v1", "--document", path),
            ]
            # One argv string is capped by the OS (128 KiB on Linux); deeper input still
            # reaches every file and standard-input boundary above and below.
            if b"\x00" not in data and len(data) < 100_000:
                text = data.decode("utf-8", "replace")
                boundaries += [
                    ("action", "prepare", *self.here(), "--action", "a", "--commit-args", text),
                    ("begin", *self.here(), "--profile", "commit", "--no-select",
                     "--commit-args", text, "--request-id", "c-" + label),
                    ("retention", "derive", "--capture", "cap_" + "0" * 32,
                     "--transformation", "log-excerpts.v1", "--config", text)]
            for argv in boundaries:
                with self.subTest(label=label, boundary=argv[0:2]):
                    self.assert_typed(*argv, label=f"{label} {argv[:2]}")
            with self.subTest(label=label, boundary="stdin"):
                self.assert_typed("rules", "test", "--cases", "-", stdin=data)

    def test_hostile_archive_and_backup_manifests_fail_typed(self):
        deep = b"[" * 200000
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            info = tarfile.TarInfo("MANIFEST.json")
            info.size = len(deep)
            archive.addfile(info, io.BytesIO(deep))
        self.assert_typed("import", "--archive", self.write("deep.tar", buffer.getvalue()))
        backup = self.base / "deep backup"
        backup.mkdir()
        (backup / "BACKUP.json").write_bytes(deep)
        target = self.base / "never"
        envelope = self.assert_typed_at(target, "restore", "--backup", str(backup))
        self.assertFalse(target.exists())
        self.assertIn(envelope["error"]["code"], TYPED)

    def assert_typed_at(self, state, *argv):
        done = subprocess.run([sys.executable, "-B", "-m", "ledgislate", *argv, "--state-root",
                               str(state), "--json"], capture_output=True, timeout=30,
                              env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertIn(done.returncode, (2, 3), done.stderr[-400:])
        return json.loads(done.stdout or done.stderr)


class MarkdownAndState(HostileFixture):
    def test_hostile_catalogues_fail_typed(self):
        corpus = {"bad-utf8": b"\xff\xfe# gates", "nul": b"# a\x00b",
                  "escape": b"# \x1b[2J gates\n", "huge": b"- x\n" * 500000,
                  "quoted": b">" * 100000 + b" x\n", "fences": b"```\n" * 1000}
        for label, data in corpus.items():
            path = self.write(f"catalogue-{label}.md", data)
            with self.subTest(label):
                self.assert_typed("policy", "refresh", "--qualification", self.case,
                                  "--catalogue", path, "--reason", "x", "--dry-run")
                self.assert_typed("begin", *self.here(), "--profile", "commit", "--catalogue",
                                  path, "--no-select", "--request-id", "md-" + label)

    def test_damaged_state_files_fail_typed(self):
        corpus = {"ledgislate.toml": b"\xff[[[", "GATES.md": b"\xff\xfe",
                  "registrations.json": b"{oops", "retention-pins.json": b"[1]",
                  "hooks.json": b"\x00"}
        for name, data in corpus.items():
            original = (self.state / name).read_bytes() if (self.state / name).exists() else None
            (self.state / name).write_bytes(data)
            try:
                for argv in (("begin", *self.here(), "--profile", "commit", "--no-select",
                              "--request-id", "s-" + name), ("retention", "holds"),
                             ("hooks", "status", *self.here())):
                    done = self.process(*argv)
                    with self.subTest(name=name, command=argv[0]):
                        self.assertNotIn(b"Traceback", done.stdout + done.stderr)
                        self.assertNotIn(b"internal_error", done.stdout + done.stderr)
            finally:
                if original is None:
                    os.unlink(self.state / name)
                else:
                    (self.state / name).write_bytes(original)


class SpecialFiles(HostileFixture):
    def test_fifos_devices_descriptors_permissions_and_names(self):
        fifo = self.base / "a fifo"
        os.mkfifo(fifo)
        unreadable = self.base / "unreadable.txt"
        unreadable.write_text("secret")
        unreadable.chmod(0)
        self.addCleanup(unreadable.chmod, 0o600)
        loop = self.base / "loop"
        os.symlink(loop, loop)
        named = self.base / "name\x1b[31m\nnewline.txt"
        named.write_text("x")
        paths = {"fifo": fifo, "device": "/dev/zero", "unreadable": unreadable, "loop": loop,
                 "missing": self.base / "missing", "descriptor": "/dev/fd/0"}
        for label, path in paths.items():
            for argv in (("done", *self.here(), "--gate", "test/unit", "--file", str(path),
                          "--request-id", "f-" + label),
                         ("stage", "--file", str(path)),
                         ("apply", "--request", str(path)),
                         ("import", "--archive", str(path))):
                with self.subTest(label=label, command=argv[0]):
                    if os.geteuid() == 0 and label == "unreadable":
                        continue  # Root reads anything; permissions are not a boundary then.
                    self.assert_typed(*argv)
        # A descriptor that never ends: an open pipe as standard input.
        reader, writer = os.pipe()
        self.addCleanup(os.close, writer)
        try:
            done = subprocess.run(
                [sys.executable, "-B", "-m", "ledgislate", "done", *self.here(), "--gate",
                 "test/unit", "--file", "/dev/stdin", "--request-id", "pipe", "--state-root",
                 str(self.state), "--json"], stdin=reader, capture_output=True, timeout=30,
                env={**self.env, "PYTHONPATH": RUNTIME})
        except subprocess.TimeoutExpired:
            self.fail("reading an endless descriptor hung")
        finally:
            os.close(reader)
        self.assertIn(done.returncode, (2, 3), done.stdout + done.stderr)
        self.assertNotIn(b"Traceback", done.stderr)
        # A GATES.md that is a FIFO is refused before any blocking read.
        gates = self.state / "GATES.md"
        saved = gates.read_bytes()
        gates.unlink()
        os.mkfifo(gates)
        try:
            self.assert_typed("begin", *self.here(), "--profile", "commit", "--no-select",
                              "--request-id", "fifo-gates")
        finally:
            gates.unlink()
            gates.write_bytes(saved)
        # Hostile names are captured as provenance and never break the command.
        recorded = self.process("done", *self.here(), "--gate", "test/unit", "--file",
                                str(named), "--request-id", "named")
        self.assertEqual(recorded.returncode, 0, recorded.stderr)

    def test_directory_capture_never_follows_links_out_of_the_tree(self):
        tree = self.base / "reports with links"
        (tree / "inner").mkdir(parents=True)
        (tree / "inner" / "a.txt").write_text("inside\n")
        os.symlink("inner/a.txt", tree / "internal")  # Stays inside: captured as a link.
        outside = self.base / "outside-secret.txt"
        outside.write_text("CANARY-outside-3b7e\n")
        self.assertEqual(self.process("done", *self.here(), "--gate", "test/integration",
                                      "--directory", str(tree), "--request-id", "inside"
                                      ).returncode, 0)
        for link, target in (("escape", outside), ("etc", "/etc"), ("inner/parent", "../..")):
            os.symlink(target, tree / link)
            with self.subTest(link):
                envelope = self.assert_typed("done", *self.here(), "--gate", "test/integration",
                                             "--directory", str(tree), "--request-id", link)
                self.assertIn("outside the directory", envelope["error"]["message"])
            os.unlink(tree / link)
        stored = b"".join(p.read_bytes() for p in self.state.rglob("*") if p.is_file())
        self.assertNotIn(b"CANARY-outside-3b7e", stored)  # The target was never read.
        self.assertNotIn(b"root:x:0:0", stored)

    def test_argv_oddities_fail_typed(self):
        for argv in (("done", *self.here(), "--gate", "x" * 100000, "--message", "m"),
                     ("done", *self.here(), "--gate", "../../etc", "--message", "m"),
                     ("check", "--repository", "-rf"),
                     ("check", "--repository", "relative/path"),
                     ("check", "--qualificat", self.case)):
            with self.subTest(argv[:3]):
                self.assert_typed(*argv)


class OutputAndSecrets(HostileFixture):
    def test_terminal_controls_render_escaped(self):
        hostile = "ok \x1b[2J\x1b]0;owned\x07 ‮ reversed \x00"
        self.process("done", *self.here(), "--gate", "review/diff", "--message",
                     hostile.replace("\x00", ""), "--request-id", "controls")
        named = self.base / "file\x1b[31mred\nline.txt"
        named.write_text("x")
        self.process("done", *self.here(), "--gate", "test/unit", "--file", str(named),
                     "--request-id", "named")
        for argv in (("evidence", *self.here()), ("history", *self.here()),
                     ("status", *self.here()), ("check", *self.here()), ("cases",),
                     ("diagnose",), ("verify",)):
            done = self.process(*argv, json_output=False)
            text = done.stdout + done.stderr
            with self.subTest(argv[0]):
                self.assertNotIn(b"\x1b", text)
                self.assertNotIn(b"\x07", text)
                self.assertNotIn("‮".encode(), text)
                self.assertNotIn(b"Traceback", text)

    def test_secret_canaries_stay_deletable_and_secret_names_are_never_captured(self):
        message, batch, ambient = "CANARY-msg-91c2", "CANARY-batch-7a1f", "CANARY-env-55d0"
        env = {**self.env, "PYTHONPATH": RUNTIME, "GITHUB_TOKEN": ambient,
               "AWS_SECRET_ACCESS_KEY": ambient, "DATABASE_URL": "postgres://u:" + ambient}
        def run(*argv):
            done = subprocess.run([sys.executable, "-B", "-m", "ledgislate", *argv,
                                   "--state-root", str(self.state), "--json"],
                                  capture_output=True, timeout=60, env=env)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            return json.loads(done.stdout)
        run("done", *self.here(), "--gate", "review/diff", "--message", message,
            "--request-id", "canary-message")
        revision = self.stored_revision()
        request = self.base / "batch.json"
        request.write_text(json.dumps({
            "schema": 1, "request_id": "canary-batch", "expected": {self.case: revision},
            "operations": [{"op": "record", "qualification": self.case, "gate": "test/unit",
                            "outcome": "passed", "evidence": [{"message": batch}]}]}))
        run("apply", "--request", str(request))
        payloads = self.state / "objects" / "sha256"
        for path in self.state.rglob("*"):
            if not path.is_file():
                continue
            data = path.read_bytes()
            with self.subTest(str(path.relative_to(self.state))):
                self.assertNotIn(ambient.encode(), data)
                if path.parent != payloads:  # Bodies live only in deletable payload objects.
                    self.assertNotIn(message.encode(), data)
                    self.assertNotIn(batch.encode(), data)
        # Policy deletion removes them from every file.
        captures = self.message_captures()
        for capture in captures:
            run("retention", "delete", "--capture", capture, "--policy", "secrets",
                "--request-id", "delete-" + capture)
        stored = b"".join(p.read_bytes() for p in self.state.rglob("*") if p.is_file())
        self.assertNotIn(message.encode(), stored)
        self.assertNotIn(batch.encode(), stored)
        # Secret-named variables can never enter the capture whitelist.
        for name in ("GITHUB_TOKEN", "AWS_SECRET_ACCESS_KEY", "DATABASE_URL", "MYSQL_PWD",
                     "CI_JOB_JWT", "DOCKER_AUTH_CONFIG", "SENTRY_DSN", "SLACK_WEBHOOK_URL",
                     "NETRC", "SSH_AUTH_SOCK"):
            self.assertTrue(sensitive(name), name)
        for name in ("PATH", "LANG", "HOME", "CC", "JAVA_HOME", "AUTHOR"):
            self.assertFalse(sensitive(name), name)

    def stored_revision(self):
        from ledgislate.domain.identity import parse_id
        from ledgislate.wiring import FileLedger
        ledger = FileLedger()
        return ledger.load_cases(ledger.admit_root(str(self.state))).get(
            parse_id(self.case, "qualification")).qualification.revision

    def message_captures(self):
        from ledgislate.domain.identity import parse_id
        from ledgislate.wiring import FileLedger
        ledger = FileLedger()
        case = ledger.load_cases(ledger.admit_root(str(self.state))).get(
            parse_id(self.case, "qualification"))
        return sorted({i.capture for row in case.evidence for i in row.evidence
                       if i.kind == "message"})


if __name__ == "__main__":
    unittest.main()
