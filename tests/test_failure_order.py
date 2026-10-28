"""Unresolved failures are resolved only by a run closed after them (28.02)."""

import contextlib
from dataclasses import dataclass
import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.holds import _closed_after, _closure, _sequence
from ledgislate.domain.retention import DAY
from ledgislate.cli import main
from ledgislate.wiring import FileLedger
from test_run_evidence import RunFixture

SECOND = 1_800_000_000


class Clock(FileLedger):
    """Every command in the same whole second, as fast scripts do."""

    def __init__(self, at):
        super().__init__()
        self.at = at

    def now(self):
        return self.at


class SameSecond(RunFixture):
    at = SECOND

    def cli(self, *argv, expect=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(self.state), "--json"],
                          ledger=Clock(self.at))
        self.assertEqual(status, expect, (argv, out.getvalue(), err.getvalue()))
        value = json.loads(out.getvalue() or err.getvalue())
        return value["result"] if value.get("result") is not None else value.get("error")

    def failing_hold(self, summary, case):
        return self.holds(SECOND + 400 * DAY)[summary[0]]["holds"]

    def test_an_earlier_pass_in_the_same_second_keeps_the_failure_held(self):
        """The reviewed probe: a pass closed, then a failure closed at the same time."""
        passed, _, _ = self.run_case("none:task-a", run="pass")
        first = self.close(passed)
        failed, summary, trace = self.run_case("none:task-a", outcome="failed", run="fail")
        second = self.close(failed)
        self.assertEqual(first["closed_at"], second["closed_at"])
        self.assertEqual(second["unresolved"], ["run/summary"])
        self.assertEqual(self.failing_hold(summary, failed), [f"unresolved_failure:{failed}"])
        self.configure(1)
        plan, _ = self.plan(SECOND + 400 * DAY)
        self.assertFalse(set(summary + trace) & set(plan["delete"]))

    def test_a_later_pass_in_the_same_second_resolves_it(self):
        failed, summary, _ = self.run_case("none:task-b", outcome="failed", run="fail")
        self.close(failed)
        passed, _, _ = self.run_case("none:task-b", run="pass")
        self.close(passed)
        self.assertEqual(self.failing_hold(summary, failed), [])

    def test_different_seconds_in_both_orders(self):
        passed, _, _ = self.run_case("none:task-c", run="pass")
        self.close(passed)
        self.at += 5
        failed, summary, _ = self.run_case("none:task-c", outcome="failed", run="fail")
        self.close(failed)
        self.assertEqual(self.failing_hold(summary, failed), [f"unresolved_failure:{failed}"])
        self.at += 5
        fixed, _, _ = self.run_case("none:task-c", run="fix")
        self.close(fixed)
        self.assertEqual(self.failing_hold(summary, failed), [])

    def test_close_sequences_are_strict(self):
        cases = [self.run_case(f"none:task-d{i}", run=str(i))[0] for i in range(3)]
        sequences = [self.close(case)["closed_at"] for case in cases]
        self.assertEqual(len(set(sequences)), 1)  # One second ...
        stored = self.cli("history", "--qualification", cases[2], "--kind", "closure")
        facts = dict(map(tuple, stored["events"][0]["facts"]))
        self.assertEqual(facts["close_sequence"], "3")  # ... three strictly ordered closes.


@dataclass
class Record:
    state: str
    receipt: tuple


@dataclass
class Closed:
    state: str
    closing: tuple
    actions: tuple = ()


def closed(at, sequence=None):
    facts = (("reason", "r"), ("closed_at", str(at)))
    return Closed("abandoned", facts + ((("close_sequence", str(sequence)),) if sequence else ()))


def finalized(at):
    return Closed("closed_finalized", (("action", "a"),),
                  (Record("finalized", (("finalized_at", str(at)),)),))


def after(other, case, closed_at):
    """`_closed_after` on the facts `case_facts` keeps (31.07), with `case` closed at `closed_at`."""
    return _closed_after({"sequence": _sequence(other), "closed_at": _closure(other)[0]},
                         {"sequence": _sequence(case), "closed_at": closed_at})


class Rules(unittest.TestCase):
    def test_sequences_order_closes_and_times_are_conservative(self):
        failure = closed(100, sequence=5)
        self.assertTrue(after(closed(100, sequence=6), failure, 100))
        self.assertFalse(after(closed(100, sequence=4), failure, 100))
        # A finalized case has no sequence: only a strictly later time counts.
        self.assertFalse(after(finalized(100), failure, 100))
        self.assertTrue(after(finalized(101), failure, 100))
        # A close recorded before 28.02 has no sequence either.
        legacy = closed(100)
        self.assertFalse(after(closed(100), legacy, 100))
        self.assertTrue(after(closed(101), legacy, 100))
        # A sequenced close was published after every unsequenced one.
        self.assertTrue(after(closed(100, sequence=1), legacy, 100))


if __name__ == "__main__":
    unittest.main()
