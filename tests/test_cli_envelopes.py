"""Stable CLI envelopes, typed errors and exits, signals and failed output."""

import contextlib
import errno
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.cli import command_id, main as cli_main
from ledgislate.cli.commands import COMMANDS
from ledgislate.domain.errors import Conflict, PendingRecovery
from ledgislate.domain.identity import canonical_json, parse_id
from ledgislate.domain.cases import select_case
from ledgislate.storage.cases import transact
from ledgislate.wiring import FileLedger, main
from platform_support import EXECUTION_CAPTURE
from test_cli_recording import RecordingFixture

ENVELOPE = {"schema", "command", "ok", "outcome", "result", "error", "publication"}
# Every public ledger command identifier, as scripts name them.
COMMAND_IDS = ("init", "begin", "select", "cases", "attempt.start", "attempt.finish",
               "run", "attempt.show", "result.evaluate", "result.select", "import-report", "record",
               "done", "check", "refresh", "reset", "impact", "rules.test", "status", "commit-modes",
               "history", "evidence", "action.uses", "completion",
               "request.resolve", "apply", "stage", "policy.refresh", "link", "hooks.status",
               "rewrite.import", "retention.holds", "maintenance.plan", "verify",
               "diagnose", "recover", "rebuild", "export", "import", "backup", "restore",
               "rebind", "close", "migrate-cases", "accept-loss",
               "git.commit")
MUTATIONS = {"begin", "select", "attempt.start", "attempt.finish", "record", "done",
             "refresh", "reset", "apply", "run", "import-report", "result.evaluate", "result.select",
             "link", "rewrite.import", "git.commit", "import", "restore", "close",
             "migrate-cases"}


class FailingStream(io.StringIO):
    """Accepts writes into its buffer, then fails to flush them."""

    def __init__(self, error):
        super().__init__()
        self.error = error

    def flush(self):
        raise self.error


class Envelopes(RecordingFixture):
    def raw(self, *argv, stdout=None):
        out = stdout if stdout is not None else io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            # Ledger flags must precede the program argv separator. The child's
            # argv (including any literal --json) must remain untouched.
            split = argv.index("--") if "--" in argv else len(argv)
            status = main([*argv[:split], "--state-root", str(self.state), "--json", *argv[split:]])
        return status, out.getvalue(), err.getvalue()

    def envelope(self, *argv, expect=0, stream="out"):
        status, out, err = self.raw(*argv)
        self.assertEqual(status, expect, (argv, out, err))
        text = out if stream == "out" else err
        self.assertEqual((out if stream == "err" else err), "")
        self.assertEqual(text.count("\n"), 1, text)
        envelope = json.loads(text)
        self.assertEqual(set(envelope), ENVELOPE)
        self.assertEqual(envelope["schema"], 1)
        return envelope

    def results(self):
        ledger = FileLedger()
        book = ledger.load_cases(ledger.admit_root(str(self.state)))
        return book.get(parse_id(self.case, "qualification")).qualification.results

    def test_every_public_command_envelope(self):
        here = self.here()
        rules = self.base / "rules.json"
        rules.write_text(json.dumps({"gates": {}, "cases": []}))
        mapping = self.base / "rewrite map.json"
        mapping.write_text(json.dumps({"ledgislate_rewrite_map": 1, "operation": "drop",
                                       "object_format": "sha1",
                                       "relations": [{"originals": ["1" * 40],
                                                      "dropped": True}]}))
        other = self.base / "other-state"
        start = None
        observed = None
        finished = None
        report = self.base / "import.json"
        report.write_text("{}")
        invocations = {
            "init": ("init",),
            "cases": ("cases",),
            "commit-modes": ("commit-modes",),
            "select": ("select", *here, "--qualification", self.case, "--request-id", "sel"),
            "attempt.start": ("attempt", "start", *here, "--gate", "test/unit",
                              "--request-id", "as"),
            "attempt.finish": None,
            "run": None,
            "attempt.show": None,
            "result.evaluate": None,
            "result.select": None,
            "import-report": None,
            "record": ("record", *here, "--gate", "test/integration", "--outcome", "failed",
                       "--request-id", "rec"),
            "done": ("done", *here, "--gate", "review/diff", "--message", "ok",
                     "--request-id", "dn"),
            "check": ("check", *here),
            "refresh": ("refresh", *here, "--request-id", "rf"),
            "reset": ("reset", *here, "--gate", "test/integration", "--reason", "again",
                      "--request-id", "rs"),
            "impact": ("impact", *here),
            "rules.test": ("rules", "test", "--cases", str(rules)),
            "status": ("status", *here),
            "history": ("history", *here),
            "evidence": ("evidence", *here),
            "action.uses": ("action", "uses", "--action", "none"),
            "completion": ("completion", "bash"),
            "request.resolve": ("request", "resolve", *here, "--select", "missing", "--reason",
                                "requalify", "--request-id", "resolved"),
            "apply": None,
            "stage": ("stage", "--message", "staged note"),
            "policy.refresh": ("policy", "refresh", *here, "--reason", "same", "--dry-run"),
            "begin": ("begin", *here, "--profile", "commit", "--no-select", "--qualification",
                      "qual_" + "c" * 32, "--request-id", "b2"),
            "link": None,
            "hooks.status": ("hooks", "status", *here),
            "rewrite.import": ("rewrite", "import", *here, "--file", str(mapping),
                               "--request-id", "rewritten"),
            "retention.holds": ("retention", "holds", "--at", "0"),
            "maintenance.plan": ("maintenance", "plan", "--at", "0"),
            "verify": ("verify", "--payloads"),
            "diagnose": ("diagnose", "--payloads"),
            "recover": ("recover",),
            "rebuild": ("rebuild", "--dry-run"),
            "export": ("export", "--all", "--metadata-only", "--output",
                       str(self.base / "enveloped.tar")),
            "import": ("import", "--archive", str(self.base / "enveloped.tar")),
            "backup": ("backup", "--output", str(self.base / "enveloped-backup")),
            "restore": ("restore", "--backup", str(self.base / "enveloped-backup")),
            "rebind": ("rebind", *here),
            "close": ("close", "--qualification", "qual_" + "c" * 32, "--reason", "enveloped"),
            "migrate-cases": ("migrate-cases", "--request-id", "migrated"),
            "accept-loss": ("accept-loss", "--dry-run"),
            "git.commit": ("git", "commit", *here, "--request-id", "wrapped", "--",
                           "--quiet", "-m", "enveloped"),
        }
        self.assertEqual(set(invocations), set(COMMAND_IDS))
        self.assertEqual({i.split(".")[0] for i in COMMAND_IDS}, set(COMMANDS))
        for name in COMMAND_IDS:
            argv = invocations[name]
            if name == "attempt.finish":
                argv = ("attempt", "finish", *here, "--ticket", start, "--outcome", "passed",
                        "--message", "ok", "--request-id", "af")
            if name == "run":
                argv = ("run", *here, "--ticket", start, "--destination", str(self.base / "isolated"),
                        "--request-id", "captured", "--", sys.executable, "-B", "-c", "print('captured')")
            if name == "attempt.show":
                argv = ("attempt", "show", *here, "--ticket", start)
            if name == "result.evaluate":
                argv = ("result", "evaluate", *here, "--ticket", start, "--source", "execution",
                        "--source-id", observed, "--request-id", "interpret")
            if name == "result.select":
                ledger = FileLedger()
                case = ledger.load_cases(ledger.admit_root(str(self.state))).get(parse_id(self.case, "qualification"))
                argv = ("result", "select", *here, "--result", finished,
                        "--expect-revision", str(case.qualification.revision), "--request-id", "choose")
            if name == "import-report":
                argv = ("import-report", *here, "--ticket", start, "--file", str(report),
                        "--request-id", "import-negative")
            if name == "link":  # The second, unselected case has the same candidate.
                argv = ("link", "--qualification", second, "--from", self.case,
                        "--gate", "review/diff", "--request-id", "linked")
            if name == "git.commit":  # Last: it closes the case. Clear every gate first.
                for gate in ("test/unit", "test/integration", "review/diff"):
                    self.envelope("done", *here, "--gate", gate, "--message", "ok",
                                  "--request-id", "clear-" + gate)
            if name == "apply":
                request = self.base / "request.json"
                request.write_text(json.dumps(resolved))
                argv = ("apply", "--request", str(request))
            with self.subTest(command=name):
                if name == "init":
                    status, out, err = 0, None, None
                    buffer = io.StringIO()
                    with contextlib.redirect_stdout(buffer):
                        status = main(["init", "--state-root", str(other), "--json"])
                    envelope = json.loads(buffer.getvalue())
                elif name in ("restore", "rebind"):  # They act on the restored root.
                    buffer = io.StringIO()
                    with contextlib.redirect_stdout(buffer):
                        status = main([*argv, "--state-root", str(self.base / "restored"),
                                       "--json"])
                    self.assertEqual(status, 0, buffer.getvalue())
                    envelope = json.loads(buffer.getvalue())
                elif name in ("run", "result.evaluate") and not EXECUTION_CAPTURE:
                    # Off Linux, capture is refused and there is no execution to
                    # evaluate: both answer with typed error envelopes (20.01).
                    envelope = self.envelope(*argv, expect=2, stream="err")
                    self.assertEqual((envelope["command"], envelope["ok"], envelope["result"]),
                                     (name, False, None))
                    self.assertEqual(envelope["error"]["code"], {
                        "run": "unsupported_capability",
                        "result.evaluate": "invalid_request"}[name])
                    continue
                else:
                    envelope = self.envelope(*argv, expect=1 if name in ("check", "import-report") else 0)
                self.assertEqual(command_id(argv), name)
                self.assertEqual((envelope["command"], envelope["ok"], envelope["error"]),
                                 (name, True, None))
                self.assertEqual(envelope["outcome"],
                                 {"check": "not_ready", "import-report": "not_qualified"}.get(name, "succeeded"))
                if name in MUTATIONS:
                    publication = envelope["publication"]
                    self.assertEqual(set(publication),
                                     {"state", "request_id", "generation", "sequence"})
                    self.assertEqual(publication["state"], "published")
                    self.assertEqual(publication["request_id"], envelope["result"]["request_id"])
                else:
                    self.assertIsNone(envelope["publication"])
                if name == "attempt.start":
                    start = envelope["result"]["ticket"]
                if name == "attempt.finish":
                    finished = envelope["result"]["result"]
                if name == "run":
                    observed = envelope["result"]["execution"]["request"]
                    self.assertEqual(envelope["result"]["execution"]["returncode"], 0)
                    self.assertIsNone(envelope["result"]["evaluation"]["outcome"])
                    self.assertFalse(envelope["result"]["selection"]["selected"])
                if name == "attempt.show":
                    self.assertEqual(envelope["result"]["execution"] and
                                     envelope["result"]["execution"]["request"],
                                     observed if EXECUTION_CAPTURE else None)
                if name == "result.evaluate":
                    self.assertIsNone(envelope["result"]["evaluation"]["outcome"])
                    self.assertIsNone(envelope["result"]["result"])
                if name == "result.select":
                    self.assertTrue(envelope["result"]["selected"])
                    self.assertTrue(envelope["result"]["ready"])
                    self.assertEqual(envelope["result"]["result"], finished)
                if name == "import-report":
                    self.assertEqual(envelope["result"]["evaluation"]["outcome"], "failed")
                    self.assertFalse(envelope["result"]["selection"]["selected"])
                if name == "request.resolve":
                    resolved = envelope["result"]["request"]
                if name == "begin":
                    second = envelope["result"]["qualification"]
                if name == "link":
                    self.assertEqual((envelope["result"]["applicability"],
                                      envelope["result"]["source_case"]), ("current", self.case))

    def test_outcomes_are_distinguishable_without_reading_text(self):
        first = self.envelope("done", *self.here(), "--gate", "test/unit", "--message", "ok",
                              "--request-id", "same")
        again = self.envelope("done", *self.here(), "--gate", "test/unit", "--message", "ok",
                              "--request-id", "same")
        self.assertEqual((first["publication"]["state"], again["publication"]["state"]),
                         ("published", "replayed"))
        self.assertEqual(first["publication"]["generation"], again["publication"]["generation"])
        self.assertEqual(len(self.results()), 1)
        conflict = self.envelope("done", *self.here(), "--gate", "test/unit", "--message",
                                 "different", "--request-id", "same", expect=2, stream="err")
        not_ready = self.envelope("check", *self.here(), expect=1)
        unsupported = self.envelope("attempt", "abandon", expect=2, stream="err")
        rules = self.base / "rules.json"
        rules.write_text(json.dumps({"gates": {"u": {"sets": ["unit"]}}, "cases": [
            {"name": "c", "before": {},
             "after": {"test/unit/t.py": {"identity": "sha1:" + "a" * 40}},
             "expected": {"u": "unaffected"}}]}))
        mismatch = self.envelope("rules", "test", "--cases", str(rules), expect=1)
        rows = [(e["command"], e["ok"], e["outcome"], (e["error"] or {}).get("code"))
                for e in (conflict, not_ready, unsupported, mismatch)]
        self.assertEqual(rows, [("done", False, "failed", "conflict"),
                                ("check", True, "not_ready", None),
                                ("attempt", False, "failed", "invalid_request"),
                                ("rules.test", True, "mismatch", None)])

    def test_pending_recovery_is_its_own_code_and_exit(self):
        ledger = FileLedger()
        root = ledger.admit_root(str(self.state))
        case_id = parse_id(self.case, "qualification")
        context = ledger.load_cases(root).get(case_id).context

        class Stop(Exception):
            pass

        def stop(point):  # The intent is durable; the generation is not yet published.
            if point.startswith("transaction:"):
                raise Stop(point)
        with self.assertRaises(Stop):
            transact(root, ledger.new_id("operation"), canonical_json({"crash": 1}),
                     lambda book: select_case(book, context, case_id), checkpoint=stop)
        envelope = self.envelope("done", *self.here(), "--gate", "test/unit", "--message", "ok",
                                 "--request-id", "after-crash", expect=3, stream="err")
        self.assertEqual((envelope["error"]["code"], envelope["outcome"]),
                         ("pending_recovery", "failed"))
        self.assertTrue(issubclass(PendingRecovery, Conflict))

    def test_usage_is_rejected_before_any_discovery(self):
        missing = self.base / "never-created"
        for argv in (("begin", "--repository", str(self.repo_path), "--profile", "commit",
                      "--bogus"),
                     ("status", "--qualification", self.case, "--limit", "x"),
                     ("history", "--qualification", self.case, "--limit", "x"),
                     ("reset", "--qualification", self.case),
                     ("attempt",), ("rules", "test"), ("action", "uses")):
            with self.subTest(argv=argv):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    status = main([*argv, "--state-root", str(missing), "--json"])
                self.assertEqual((status, out.getvalue()), (2, ""))
                self.assertEqual(json.loads(err.getvalue())["error"]["code"], "invalid_request")
        self.assertFalse(missing.exists())

    def test_buffered_flush_failure_after_mutation_keeps_the_receipt(self):
        for number, error in enumerate((OSError(errno.ENOSPC, "No space left on device"),
                                        BrokenPipeError(errno.EPIPE, "Broken pipe"))):
            with self.subTest(error=type(error).__name__):
                request = f"flush-{number}"
                status, _, err = self.raw("record", *self.here(), "--gate", "test/unit",
                                          "--outcome", "failed", "--request-id", request,
                                          stdout=FailingStream(error))
                self.assertEqual(status, 4)
                envelope = json.loads(err)
                self.assertEqual((envelope["error"]["code"], envelope["ok"]),
                                 ("output_failed", False))
                self.assertEqual(envelope["result"]["request_id"], request)
                self.assertEqual((envelope["publication"]["state"],
                                  envelope["publication"]["request_id"]), ("published", request))
                retry = self.envelope("record", *self.here(), "--gate", "test/unit",
                                      "--outcome", "failed", "--request-id", request)
                self.assertEqual(retry["publication"]["state"], "replayed")
                self.assertEqual(retry["result"]["result"], envelope["result"]["result"])
        self.assertEqual(len(self.results()), 2)

    def test_human_output_failure_reports_the_generated_request(self):
        out, err = FailingStream(BrokenPipeError(errno.EPIPE, "Broken pipe")), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(["done", *self.here(), "--gate", "test/unit", "--message", "ok",
                           "--state-root", str(self.state)])
        self.assertEqual(status, 4)
        self.assertRegex(err.getvalue(), r"^ledgislate: output_failed: .*\(request \S+: "
                                         r"published\)\n$")
        self.assertEqual(len(self.results()), 1)

    def test_defects_and_interrupts_become_typed_envelopes(self):
        class Broken(FileLedger):
            def load_cases(self, root):
                raise RuntimeError("boom")

        class Interrupted(FileLedger):
            def load_cases(self, root):
                raise KeyboardInterrupt

        for ledger, code, status in ((Broken(), "internal_error", 3),
                                     (Interrupted(), "interrupted", 130)):
            with self.subTest(code=code):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    result = cli_main(["status", "--qualification", self.case, "--state-root",
                                       str(self.state), "--json"], ledger=ledger)
                self.assertEqual((result, out.getvalue()), (status, ""))
                self.assertNotIn("Traceback", err.getvalue())
                self.assertEqual(json.loads(err.getvalue())["error"]["code"], code)


class Processes(RecordingFixture):
    """Real executables: delivered signals and a closed standard output."""

    def environment(self):
        environment = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONDONTWRITEBYTECODE="1")
        environment.pop("LEDGISLATE_STATE_ROOT", None)
        return environment

    def test_signals_exit_with_signal_derived_status(self):
        script = textwrap.dedent(f"""
            import os, signal, sys, time
            sys.path.insert(0, {str(ROOT / 'src')!r})
            from ledgislate.cli import main
            from ledgislate.wiring import FileLedger

            class Slow(FileLedger):
                def load_cases(self, root):
                    os.kill(os.getpid(), getattr(signal, sys.argv[1]))
                    time.sleep(30)

            sys.exit(main(["status", "--qualification", {self.case!r}, "--state-root",
                           {str(self.state)!r}, "--json"], ledger=Slow()))
        """)
        for name, status in (("SIGINT", 130), ("SIGTERM", 143)):
            with self.subTest(signal=name):
                result = subprocess.run([sys.executable, "-B", "-c", script, name],
                                        capture_output=True, text=True, timeout=60,
                                        env=self.environment())
                self.assertEqual((result.returncode, result.stdout), (status, ""), result.stderr)
                envelope = json.loads(result.stderr)
                self.assertEqual((envelope["error"]["code"], envelope["publication"]),
                                 ("interrupted", None))

    def test_closed_stdout_after_mutation_never_replays(self):
        for mode in ("--json", None):
            with self.subTest(mode=mode):
                reader, writer = os.pipe()
                os.close(reader)
                request = f"closed-{mode}"
                argv = [sys.executable, "-B", "-m", "ledgislate", "record", *self.here(),
                        "--gate", "test/unit", "--outcome", "failed", "--request-id", request,
                        "--state-root", str(self.state)] + ([mode] if mode else [])
                try:
                    result = subprocess.run(argv, stdout=writer, stderr=subprocess.PIPE,
                                            text=True, timeout=60, env=self.environment(),
                                            cwd=self.base)
                finally:
                    os.close(writer)
                self.assertEqual(result.returncode, 4, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("Exception ignored", result.stderr)
                if mode:
                    envelope = json.loads(result.stderr)
                    self.assertEqual((envelope["error"]["code"], envelope["publication"]["state"]),
                                     ("output_failed", "published"))
                else:
                    self.assertIn("output_failed", result.stderr)
                    self.assertIn(f"(request {request}: published)", result.stderr)
                again = subprocess.run(argv + ["--json"] if mode is None else argv,
                                       capture_output=True, text=True, timeout=60,
                                       env=self.environment(), cwd=self.base)
                self.assertEqual(again.returncode, 0, again.stderr)
                self.assertEqual(json.loads(again.stdout)["publication"]["state"], "replayed")
        ledger = FileLedger()
        book = ledger.load_cases(ledger.admit_root(str(self.state)))
        self.assertEqual(len(book.get(parse_id(self.case, "qualification"))
                             .qualification.results), 2)


if __name__ == "__main__":
    unittest.main()
