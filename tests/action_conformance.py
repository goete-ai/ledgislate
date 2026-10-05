"""A conformance harness every action adapter must pass through the public CLI.

A concrete suite supplies how to open a ready case, how to perform the action
correctly or wrongly (the caller always performs it; the ledger never does),
how a third party disturbs the destination afterwards, and what to claim when
observing. The expectations below are the same for every adapter.
"""

import contextlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

from ledgislate.cli import main as cli_main  # noqa: E402
from ledgislate.domain.identity import parse_id  # noqa: E402
from ledgislate.wiring import FileLedger  # noqa: E402

CRASHING = """
import os, sys
sys.path.insert(0, sys.argv[1])
from ledgislate.cli import main
from ledgislate.wiring import FileLedger

class Dying:
    def __getattr__(self, name):
        def die(*arguments, **options):
            os._exit(137)  # The adapter's process dies mid-verification.
        return die

class Ledger(FileLedger):
    def action_adapter(self, kind):
        return Dying()

sys.exit(main(sys.argv[2:], ledger=Ledger()))
"""


class AdapterConformance:
    """Mixin for unittest.TestCase subclasses that define the hooks below."""

    kind = None
    module = None  # The adapter module, which must not load until selected.

    def open_ready_case(self):  # -> CLI selection args for the case
        raise NotImplementedError

    def perform(self, how):  # how: "correct", "wrong" or "none"
        raise NotImplementedError

    def disturb(self):
        """A third party changes the destination after the correct action."""
        raise NotImplementedError

    def claim(self):  # The outcome a caller would claim, or None
        raise NotImplementedError

    def options(self):  # Extra CLI options the adapter needs (paths, destinations)
        return ()

    def verify_options(self):  # Options for `action verify`, which re-captures the candidate
        return self.options()

    def prepare_options(self):
        return self.verify_options()

    # --- helpers ---------------------------------------------------------

    def run_cli(self, *argv, expect=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = cli_main([*argv, "--state-root", str(self.state), "--json"],
                              ledger=FileLedger())
        self.assertEqual(status, expect, (argv, out.getvalue(), err.getvalue()))
        return json.loads(out.getvalue() if status in (0, 1) else err.getvalue())

    def act(self, sub, *extra, expect=0):
        return self.run_cli("action", sub, *self.selection, "--action", "a1", *extra,
                            expect=expect)

    def observe(self, expect=0):
        claim = self.claim()
        extra = ("--commit", claim) if claim else ()
        return self.act("observe", *extra, *self.options(), expect=expect)

    def stored(self):
        ledger = FileLedger()
        book = ledger.load_cases(ledger.admit_root(str(self.state)))
        return book.get(parse_id(self.case_id, "qualification"))

    def begin(self):
        self.selection, self.case_id = self.open_ready_case()
        result = self.act("prepare", *self.prepare_options(), "--request-id", "prep")
        self.assertEqual((result["result"]["kind"], result["result"]["state"]),
                         (self.kind, "active"))
        self.assertTrue((self.state / "holds" / (result["result"]["pin"] + ".json")).exists())
        return result["result"]

    # --- conformance cases -----------------------------------------------

    def test_conformance_correct_outcome_finalizes_once(self):
        prepared = self.begin()
        self.perform("correct")
        self.assertEqual(self.act("diagnose", *self.options())["result"]["diagnosis"],
                         "external_succeeded_ledger_pending")
        self.assertEqual(self.observe()["result"]["state"], "observed")
        final = self.act("finalize", "--request-id", "fin")["result"]
        self.assertEqual((final["state"], final["case_state"]), ("finalized", "closed_finalized"))
        self.assertEqual(final["action_uses"], [s["result"] for s in prepared["selected"]])
        self.assertEqual(self.act("finalize", "--request-id", "fin")["publication"]["state"],
                         "replayed")

    def test_conformance_mismatched_outcome_cannot_finalize(self):
        self.begin()
        self.perform("wrong")
        result = self.observe()["result"]
        self.assertEqual(result["state"], "observed-unqualified")
        self.assertTrue(result["reasons"])
        self.assertEqual(self.act("finalize", expect=2)["error"]["code"], "not_ready")

    def test_conformance_failed_publication_stays_unresolved(self):
        self.begin()
        self.perform("none")
        found = self.act("diagnose", *self.options())["result"]
        self.assertEqual(found["diagnosis"], "not_performed")
        if self.claim() is not None or self.kind == "artifact.publish":
            self.assertEqual(self.observe()["result"]["state"], "unresolved")
        self.assertEqual(self.act("finalize", expect=2)["error"]["code"], "not_ready")
        self.perform("correct")  # A later, successful attempt resolves it.
        self.assertEqual(self.observe()["result"]["state"], "observed")

    def test_conformance_disturbed_destination_is_never_proof(self):
        self.begin()
        self.perform("correct")
        self.disturb()
        found = self.act("diagnose", *self.options())["result"]
        self.assertEqual(found["diagnosis"], "ambiguous")
        self.assertIn("do not perform", found["advice"])
        kept = self.act("reconcile", *self.options(), "--request-id", "r")["result"]
        self.assertEqual(kept["state"], "unresolved")
        self.assertEqual(self.stored().state, "open")

    def test_conformance_reset_and_pins_follow_the_shared_contract(self):
        self.begin()
        self.run_cli("reset", *self.selection, "--gate", "test/unit", "--reason", "flaky",
                     "--request-id", "reset")
        verify = self.act("verify", *self.verify_options(), expect=1)["result"]
        self.assertIn("reset", verify["problems"])
        self.perform("correct")
        result = self.observe()["result"]
        self.assertEqual(result["state"], "observed-unqualified")
        self.assertIn("reset", result["reasons"])

    def test_conformance_adapter_crash_records_nothing(self):
        self.begin()
        self.perform("correct")

        class Raising(FileLedger):
            def action_adapter(self, kind):
                raise RuntimeError("adapter exploded")

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = cli_main(["action", "observe", *self.selection, "--action", "a1",
                               *self.options(), "--state-root", str(self.state), "--json"],
                              ledger=Raising())
        self.assertEqual((status, json.loads(err.getvalue())["error"]["code"]),
                         (3, "internal_error"))
        died = subprocess.run(
            [sys.executable, "-B", "-c", CRASHING, str(ROOT / "src"), "action", "observe",
             *self.selection, "--action", "a1", *self.options(), "--state-root",
             str(self.state), "--json"], capture_output=True, timeout=120)
        self.assertEqual((died.returncode, died.stdout), (137, b""), died.stderr)
        self.assertEqual(self.stored().actions, ())
        self.assertEqual(self.act("reconcile", *self.options(), "--request-id", "after")
                         ["result"]["state"], "finalized")

    def test_conformance_adapter_loads_only_when_selected(self):
        self.selection, self.case_id = self.open_ready_case()
        program = ("import contextlib, io, sys; from ledgislate.wiring import main\n"
                   "with contextlib.redirect_stdout(io.StringIO()):\n"
                   f"    main(['status', *{list(self.selection)!r}, '--state-root',"
                   f" {str(self.state)!r}, '--json'])\n"
                   f"print({self.module!r} in sys.modules)")
        result = subprocess.run([sys.executable, "-B", "-c", program], capture_output=True,
                                text=True, timeout=60,
                                env=dict(os.environ, PYTHONPATH=str(ROOT / "src")))
        self.assertEqual((result.returncode, result.stdout), (0, "False\n"), result.stderr)
