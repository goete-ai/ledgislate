"""Standard input, explicit editors and offline completion through real processes."""

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import pty
import shlex
import shutil
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.cli import commands, main as cli_main
from ledgislate.cli.completion import OPTIONS, SUBCOMMANDS, options, script
from ledgislate.domain.identity import parse_id
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture


def sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


class Processes(RecordingFixture):
    def environment(self, **extra):
        environment = {k: v for k, v in os.environ.items()
                       if k not in ("LEDGISLATE_STATE_ROOT", "VISUAL", "EDITOR")}
        environment.update(PYTHONPATH=str(ROOT / "src"), PYTHONDONTWRITEBYTECODE="1", **extra)
        return environment

    def run_cli(self, *argv, stdin=None, data=None, timeout=60, environment=None):
        command = [sys.executable, "-B", "-m", "ledgislate", *argv, "--state-root",
                   str(self.state), "--json"]
        result = subprocess.run(command, input=data, stdin=stdin, capture_output=True,
                                timeout=timeout, env=environment or self.environment(),
                                cwd=self.base)
        stream = result.stdout if result.returncode in (0, 1) else result.stderr
        return result.returncode, json.loads(stream.decode()) if stream else None

    def object_of(self, capture):
        ledger = FileLedger()
        return ledger.evidence_object(ledger.admit_root(str(self.state)), capture)

    def messages(self):
        ledger = FileLedger()
        case = ledger.load_cases(ledger.admit_root(str(self.state))).get(
            parse_id(self.case, "qualification"))
        return [e.capture for row in case.evidence for e in row.evidence]


class StandardInput(Processes):
    def test_message_from_a_pipe_is_captured_exactly(self):
        text = "Reviewed:\n  ünïcode, tabs\tand a trailing line\n".encode()
        status, envelope = self.run_cli("done", *self.here(), "--gate", "review/diff",
                                        "--message", "-", "--request-id", "p", data=text)
        self.assertEqual(status, 0, envelope)
        self.assertEqual(self.object_of(envelope["result"]["evidence"][0]), sha(text))

    def test_competing_consumers_are_refused_before_reading(self):
        reader, writer = os.pipe()  # The writer stays open: reading would block.
        try:
            started = time.monotonic()
            status, envelope = self.run_cli("done", *self.here(), "--gate", "review/diff",
                                            "--message", "-", "--message", "-", stdin=reader,
                                            timeout=30)
        finally:
            os.close(reader)
            os.close(writer)
        self.assertEqual((status, envelope["error"]["code"]), (2, "invalid_request"))
        self.assertIn("only one argument may read standard input", envelope["error"]["message"])
        self.assertLess(time.monotonic() - started, 25)
        self.assertEqual(self.messages(), [])

    def test_invalid_closed_and_terminal_standard_input(self):
        status, envelope = self.run_cli("done", *self.here(), "--gate", "review/diff",
                                        "--message", "-", data=b"bad \xff bytes")
        self.assertEqual((status, envelope["error"]["message"]),
                         (2, "stdin evidence is not valid UTF-8; nothing was captured"))
        closed = subprocess.run(
            ["/bin/sh", "-c", 'exec "$@" 0<&-', "sh", sys.executable, "-B", "-m", "ledgislate",
             "done", *self.here(), "--gate", "review/diff", "--message", "-", "--state-root",
             str(self.state), "--json"], capture_output=True, timeout=60,
            env=self.environment(), cwd=self.base)
        self.assertEqual(closed.returncode, 2, closed.stderr)
        self.assertEqual(json.loads(closed.stderr)["error"]["message"],
                         "standard input is not available")
        primary, secondary = pty.openpty()
        try:
            status, envelope = self.run_cli("done", *self.here(), "--gate", "review/diff",
                                            "--message", "-", stdin=secondary, timeout=30)
            self.assertEqual(status, 2)
            self.assertIn("standard input is a terminal", envelope["error"]["message"])
            # An omitted required argument fails at once instead of prompting.
            status, envelope = self.run_cli("done", *self.here(), stdin=secondary, timeout=30,
                                            environment=self.environment(EDITOR="false"))
            self.assertEqual((status, envelope["error"]["code"]), (2, "invalid_request"))
        finally:
            os.close(primary)
            os.close(secondary)
        self.assertEqual(self.messages(), [])

    def test_rule_cases_from_standard_input(self):
        document = json.dumps({"gates": {}, "cases": []}).encode()
        status, envelope = self.run_cli("rules", "test", "--cases", "-", data=document)
        self.assertEqual((status, envelope["result"]),
                         (0, {"cases": 0, "failed": [], "exclusions": []}))

    def test_literal_and_quoted_file_names(self):
        folder = self.base / "it's a \"quoted\" dir"
        folder.mkdir()
        (folder / "-").write_bytes(b"dash file\n")
        status, envelope = self.run_cli("done", *self.here(), "--gate", "test/unit", "--file",
                                        str(folder / "-"), "--request-id", "dash", data=b"")
        self.assertEqual(status, 0, envelope)
        self.assertEqual(self.object_of(envelope["result"]["evidence"][0]), sha(b"dash file\n"))
        status, envelope = self.run_cli("done", *self.here(), "--gate", "test/unit", "--file",
                                        "-", data=b"not read")
        self.assertEqual(status, 2)
        self.assertIn("'-' is not read here", envelope["error"]["message"])


class Editors(Processes):
    def editor(self, name, body):
        path = self.base / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)
        return shlex.quote(str(path))  # Editor commands are shell-split, like VISUAL.

    def drafts(self):
        folder = self.state / "drafts"
        return sorted(folder.iterdir()) if folder.exists() else []

    def test_fake_editor_message_is_recorded_and_draft_removed(self):
        editor = self.editor("write.sh", 'printf "# heading kept\\nLooks right.\\n" >> "$1"\n')
        status, envelope = self.run_cli("done", *self.here(), "--gate", "review/diff", "--edit",
                                        "--editor", editor, "--request-id", "e1")
        self.assertEqual(status, 0, envelope)
        self.assertEqual(self.object_of(envelope["result"]["evidence"][0]),
                         sha(b"# heading kept\nLooks right.\n"))
        self.assertEqual(self.drafts(), [])

    def test_editor_from_environment_only_with_explicit_edit(self):
        marker = self.base / "ran"
        editor = self.editor("mark.sh", f'touch "{marker}"\necho "From VISUAL." >> "$1"\n')
        status, _ = self.run_cli("done", *self.here(), "--gate", "review/diff", "--message",
                                 "plain", environment=self.environment(VISUAL=editor,
                                                                       EDITOR=editor))
        self.assertEqual(status, 0)
        self.assertFalse(marker.exists())
        status, _ = self.run_cli("done", *self.here(), "--gate", "test/unit", "--edit",
                                 environment=self.environment(VISUAL=editor))
        self.assertEqual(status, 0)
        self.assertTrue(marker.exists())
        for argv in (("--editor", editor), ("--edit",)):
            with self.subTest(argv=argv):
                status, envelope = self.run_cli("done", *self.here(), "--gate", "test/unit",
                                                *argv)
                self.assertEqual((status, envelope["error"]["code"]), (2, "invalid_request"))

    def test_failed_and_empty_edits_keep_the_draft(self):
        failing = self.editor("fail.sh", 'echo "half written" >> "$1"\nexit 3\n')
        status, envelope = self.run_cli("done", *self.here(), "--gate", "review/diff", "--edit",
                                        "--editor", failing, "--request-id", "e2")
        self.assertEqual(status, 2)
        self.assertIn("exited with status 3; draft kept at", envelope["error"]["message"])
        [draft] = self.drafts()
        self.assertIn("half written", draft.read_text())
        status, envelope = self.run_cli("done", *self.here(), "--gate", "review/diff", "--edit",
                                        "--editor", "true", "--request-id", "e3")
        self.assertIn("message is empty; draft kept", envelope["error"]["message"])
        self.assertEqual(len(self.drafts()), 2)
        status, envelope = self.run_cli("done", *self.here(), "--gate", "review/diff", "--edit",
                                        "--editor", "true", "--request-id", "e2")
        self.assertEqual(status, 0, envelope)  # The retained draft is reused unchanged.
        self.assertEqual(self.object_of(envelope["result"]["evidence"][0]),
                         sha(b"half written\n"))
        self.assertEqual(len(self.drafts()), 1)

    def test_conflict_after_editing_keeps_the_draft(self):
        self.run_cli("done", *self.here(), "--gate", "review/diff", "--message", "first",
                     "--request-id", "same")
        editor = self.editor("second.sh", 'echo "A careful second review." >> "$1"\n')
        status, envelope = self.run_cli("done", *self.here(), "--gate", "review/diff", "--edit",
                                        "--editor", editor, "--request-id", "same")
        self.assertEqual((status, envelope["error"]["code"]), (2, "conflict"))
        self.assertIn("draft kept at", envelope["error"]["message"])
        [draft] = self.drafts()
        self.assertIn("A careful second review.", draft.read_text())
        self.assertEqual(len(self.messages()), 1)


class Completion(unittest.TestCase):
    def test_metadata_matches_every_parser(self):
        class Captured(Exception):
            pass

        seen = {}
        original = commands._Parser.parse_args

        def capture(parser, args=None, namespace=None):
            seen[parser.prog.split(" ", 1)[1].replace(" ", ".")] = tuple(sorted(
                {o for action in parser._actions for o in action.option_strings}))
            raise Captured

        commands._Parser.parse_args = capture
        try:
            for name in OPTIONS:
                top, _, sub = name.partition(".")
                with contextlib.suppress(Captured):
                    commands.run(top, [sub] if sub else [], None)
        finally:
            commands._Parser.parse_args = original
        self.assertEqual(seen, {name: options(name) for name in OPTIONS})
        self.assertEqual({name.split(".")[0] for name in OPTIONS}, set(commands.COMMANDS))
        self.assertEqual({k: v for k, v in SUBCOMMANDS.items()},
                         {"attempt": ("start", "finish", "show"), "result": ("evaluate", "select"),
                          "rules": ("test",), "evidence": ("withdraw",),
                          "request": ("resolve",), "policy": ("refresh",), "git": ("commit", "merge"),
                          "rewrite": ("import", "reuse", "suggest", "lineage", "reconcile"),
                          "retention": ("holds", "pin", "unpin", "pack", "recover-packs", "derive", "delete",
                          "purge-metadata"),
                          "maintenance": ("plan", "apply", "runs"),
                          "hooks": ("install", "uninstall", "status", "forward", "spool", "replay",
                                    "discard"),
                          "action": ("prepare", "verify", "cancel", "observe",
                                     "finalize", "diagnose", "reconcile", "uses")})

    def bash(self, words, shell="bash"):
        path = Path(self.tmp) / "complete.sh"
        path.write_text(script("bash"))
        program = (f'source "{path}"; COMP_WORDS=({words}); COMP_CWORD=$(( ${{#COMP_WORDS[@]}} - 1 )); '
                   '_ledgislate; printf "%s\\n" "${COMPREPLY[@]}"')
        result = subprocess.run([shell, "-c", program], capture_output=True, text=True,
                                timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return [line for line in result.stdout.split("\n") if line]

    def setUp(self):
        import tempfile
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-completion-")
        self.addCleanup(temporary.cleanup)
        self.tmp = temporary.name

    @unittest.skipUnless(shutil.which("bash"), "bash is not installed")
    def test_bash(self):
        self.assertEqual(self.bash("ledgislate sta"), ["status", "stage"])
        self.assertEqual(self.bash("ledgislate commit-"), ["commit-modes"])
        self.assertIn("--commit-args", self.bash("ledgislate begin --comm"))
        self.assertIn("--commit-args", self.bash("ledgislate refresh --comm"))
        self.assertEqual(self.bash("ledgislate attempt ''"), ["start", "finish", "show"])
        self.assertIn("--ticket", self.bash("ledgislate attempt finish --t"))
        self.assertEqual(self.bash("ledgislate record --outcome ''"),
                         ["passed", "failed", "interrupted", "not_run"])
        self.assertEqual(self.bash("ledgislate done --file ''"), [])  # The shell's own files.
        self.assertEqual(self.bash("ledgislate completion ''"), ["bash", "zsh", "fish"])
        self.assertEqual(self.bash("ledgislate history --of"), ["--offset"])
        for command in ("verify", "diagnose"):
            self.assertEqual(self.bash(f"ledgislate {command} --pr"), ["--progress"])
            self.assertEqual(self.bash(f"ledgislate {command} --rec"), ["--recent"])
        self.assertEqual(self.bash("ledgislate request resolve --gr"), ["--granular"])
        # evidence has its own options and a subcommand (23.01).
        self.assertEqual(self.bash("ledgislate evidence ''"), ["withdraw"])
        self.assertEqual(self.bash("ledgislate evidence --av"), ["--availability"])
        self.assertEqual(self.bash("ledgislate evidence withdraw --expect-"),
                         ["--expect-preview", "--expect-revision"])
        self.assertEqual(self.bash("ledgislate attempt --t"), [])
        # Fish must offer this boolean switch without consuming a value.
        granular = [line for line in script("fish").splitlines() if "-l granular" in line]
        self.assertEqual(len(granular), 1)
        self.assertNotIn(" -x", granular[0])
        self.assertNotIn(" -r", granular[0])

    def test_integrity_progress_is_a_flag_and_recent_requires_a_value(self):
        lines = script("fish").splitlines()
        for name in ("progress", "payloads"):
            rows = [line for line in lines if f"-l {name}" in line]
            self.assertEqual(len(rows), 3 if name == "progress" else 2)
            for row in rows:
                self.assertNotIn(" -x", row)
                self.assertNotIn(" -r", row)
        rows = [line for line in lines if "-l recent" in line]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(" -x" in row for row in rows))

    @unittest.skipUnless(shutil.which("zsh"), "zsh is not installed")
    def test_zsh(self):
        path = Path(self.tmp) / "complete.zsh"
        path.write_text(script("zsh"))
        program = (f'autoload -U compinit && compinit -u -D; source "{path}"; '
                   'print -r -- ${_comps[ledgislate]}; setopt ksharrays; '
                   'COMP_WORDS=(ledgislate evidence --av); COMP_CWORD=2; _ledgislate; '
                   'print -r -- "${COMPREPLY[@]}"')
        result = subprocess.run(["zsh", "-f", "-c", program], capture_output=True, text=True,
                                timeout=30, env=dict(os.environ, HOME=self.tmp))
        self.assertEqual(result.returncode, 0, result.stderr)
        registered, offered = result.stdout.split("\n")[:2]
        self.assertIn("-F _ledgislate", registered)
        # zsh filters candidates by the typed prefix itself.
        self.assertIn("--availability", offered.split())
        self.assertNotIn("--outcome", offered.split())

    @unittest.skipUnless(shutil.which("fish"), "fish is not installed")
    def test_fish(self):
        path = Path(self.tmp) / "complete.fish"
        path.write_text(script("fish"))

        def complete(line):
            result = subprocess.run(
                ["fish", "--no-config", "-c", f'source "{path}"; complete -C "{line}"'],
                capture_output=True, text=True, timeout=30, env=dict(os.environ, HOME=self.tmp))
            self.assertEqual(result.returncode, 0, result.stderr)
            return [row.split("\t")[0] for row in result.stdout.split("\n") if row]

        self.assertEqual(complete("ledgislate hist"), ["history"])
        self.assertEqual(complete("ledgislate action "),
                         ["cancel", "diagnose", "finalize", "observe", "prepare",
                          "reconcile", "uses", "verify"])
        self.assertIn("--outcome", complete("ledgislate record --out"))
        self.assertEqual(complete("ledgislate evidence --av"), ["--availability"])
        for command in ("verify", "diagnose"):
            self.assertEqual(complete(f"ledgislate {command} --pr"), ["--progress"])
            self.assertEqual(complete(f"ledgislate {command} --rec"), ["--recent"])
        self.assertEqual(complete("ledgislate evidence withdraw --expect-"),
                         ["--expect-preview", "--expect-revision"])
        self.assertEqual(complete("ledgislate record --outcome "),
                         ["failed", "interrupted", "not_run", "passed"])

    def test_completion_never_touches_state_or_the_ledger(self):
        class Untouchable:
            def __getattr__(self, name):
                raise AssertionError(f"completion used the ledger: {name}")

        corrupt = Path(self.tmp) / "corrupt"
        corrupt.mkdir()
        (corrupt / "root.json").write_bytes(b"\xff not a root")
        missing = Path(self.tmp) / "missing"
        outputs = []
        for root in (corrupt, missing):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                status = cli_main(["completion", "fish", "--state-root", str(root)],
                                  ledger=Untouchable())
            self.assertEqual(status, 0)
            outputs.append(out.getvalue())
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[0], script("fish"))
        self.assertFalse(missing.exists())
        self.assertEqual(sorted(p.name for p in corrupt.iterdir()), ["root.json"])
        self.assertEqual((corrupt / "root.json").read_bytes(), b"\xff not a root")

    def test_help_and_completion_import_no_storage_adapters_or_runners(self):
        program = ("import contextlib, io, sys; from ledgislate.wiring import main\n"
                   "with contextlib.redirect_stdout(io.StringIO()):\n"
                   "    main(['--help']); main(['completion', 'bash'])\n"
                   "print(sorted(m for m in sys.modules if m.startswith(('ledgislate.storage',"
                   " 'ledgislate.adapters', 'ledgislate.execution'))))")
        result = subprocess.run([sys.executable, "-B", "-c", program], capture_output=True,
                                text=True, timeout=60,
                                env=dict(os.environ, PYTHONPATH=str(ROOT / "src")))
        self.assertEqual((result.returncode, result.stdout), (0, "[]\n"), result.stderr)


if __name__ == "__main__":
    unittest.main()
