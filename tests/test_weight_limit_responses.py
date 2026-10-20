"""Task 22.03: weight-limit overruns in the immediate run, status and check responses.

Real children run through the public CLI dispatcher; only the runner's monotonic
duration seam is injected so millisecond boundaries are exact. The advisory is
derived from current policy and execution facts at response time and never
stored in, or substituted for, the original receipt.
"""

import contextlib
from dataclasses import asdict
import io
import json
import sys
import unittest
from unittest import mock

from test_policy_revisions import gate, profile
from test_weight_limit_integration import LimitFixture
from ledgislate.api import v1 as api
from ledgislate.cli import main as cli_main, weight_warning
from platform_support import requires_execution_capture


ACCEPT = {"accept": ["execution"], "execution": "exit_zero"}


def catalogue(*gates, maximum=None):
    """Execution-accepting gates as (id, weight, extra metadata) triples."""
    raw = b""
    for identity, weight, extra in gates:
        metadata = {"evidence": ACCEPT, **extra}
        if weight is not None:
            metadata["weight"] = weight
        raw += gate(identity, **metadata)
    ceiling = {} if maximum is None else {"max_gate_weight_ms": maximum}
    return raw + profile(tuple(name for name, _, _ in gates), **ceiling)


def one(weight=5, maximum=10):
    return catalogue(("check", None if weight is None else {"duration_ms": weight}, {}),
                     maximum=maximum)


class FailingStream(io.StringIO):
    def write(self, text):
        raise OSError("stderr closed")


class ResponseFixture(LimitFixture):
    def setUp(self):
        super().setUp()
        self.executed = 0
        self.destinations = {}  # A retry repeats its exact request body.

    def cli(self, *arguments, human=False, stderr=None, expected=0):
        stdout, errors = io.StringIO(), stderr if stderr is not None else io.StringIO()
        words = 2 if arguments[0] == "result" else 1
        options = ["--state-root", str(self.root.path)] + ([] if human else ["--json"])
        arguments = [*arguments[:words], *options, *arguments[words:]]
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(errors):
            code = cli_main(arguments, ledger=self.ledger)
        self.assertEqual(code, expected, stdout.getvalue() + (
            "" if isinstance(errors, FailingStream) else errors.getvalue()))
        return stdout.getvalue(), None if isinstance(errors, FailingStream) else errors.getvalue()

    def cli_run(self, case_id, ticket, milliseconds=None, *, request, code="pass",
                human=False, extra=(), stderr=None, expected=0):
        original = self.ledger.run_candidate

        def timed(*args, **kwargs):
            self.executed += 1
            if milliseconds is not None:
                kwargs["duration_clock"] = mock.Mock(side_effect=(
                    4_000_000_000, 4_000_000_000 + milliseconds * 1_000_000))
            return original(*args, **kwargs)

        with mock.patch.object(self.ledger, "run_candidate", side_effect=timed):
            return self.cli("run", "--qualification", str(case_id), "--ticket", str(ticket.id),
                            "--request-id", request, "--destination",
                            str(self.destinations.setdefault(request, self.destination())),
                            *extra, "--", sys.executable, "-I", "-B", "-c", code,
                            human=human, stderr=stderr, expected=expected)

    def json_result(self, output):
        value = json.loads(output)
        self.assertTrue(value["ok"])
        return value["result"]

    def read(self, command, case_id, *options, expected=0):
        stdout, stderr = self.cli(command, "--qualification", str(case_id), *options,
                                  expected=expected)
        self.assertEqual(stderr, "")
        return self.json_result(stdout)

    def human(self, command, case_id, *options, expected=0):
        return self.cli(command, "--qualification", str(case_id), *options, human=True,
                        expected=expected)

    @staticmethod
    def lines(stdout):
        return dict(line.split(": ", 1) for line in stdout.splitlines())


class ImmediateRunResponses(ResponseFixture):
    @requires_execution_capture
    def test_human_run_crossing_ceiling_warns_once_with_unchanged_stdout_exit_and_readiness(self):
        case_id = self.new_case(authored=one(5, 10))
        ticket = self.ticket(case_id)
        stdout, stderr = self.cli_run(case_id, ticket, 30, request="cross", human=True)
        run_id = str(ticket.id)
        self.assertEqual(stderr, (
            f"ledgislate: warning: weight_limit_exceeded: qualification {case_id} profile commit: "
            f"1 required gate instance exceeds the maximum gate weight of 10 ms per instance: "
            f"check estimate 30 ms (measured median of 1 captured run, rule "
            f"median_last_5_successful_captures_v1; latest execution 30 ms, {run_id} (finished)). "
            "Advisory only: readiness, results and exit status are unchanged; "
            "see weight_limit in --json output.\n"))
        # Standard output is the ordinary result rendering; the advisory is not in it.
        rendered = self.lines(stdout)
        self.assertNotIn("warning", stdout)
        self.assertEqual(json.loads(rendered["weight_limit"])["exceeded"], ["check"])
        self.assertEqual(json.loads(rendered["evaluation"])["outcome"], "passed")
        replay, replay_errors = self.cli_run(case_id, ticket, request="cross")
        document = self.json_result(replay)
        self.assertEqual(replay_errors, "")
        self.assertEqual(sorted(rendered), sorted(document))
        self.assertEqual(self.executed, 1)
        # Readiness is still a separate fact: selecting the passing result clears it.
        snapshot = api.Ledger.open(str(self.root.path)).qualification(str(case_id)).snapshot()
        self.assertFalse(snapshot.ready)
        chosen, chosen_errors = self.cli(
            "result", "select", "--qualification", str(case_id), "--result", document["result"],
            "--expect-revision", str(snapshot.revision), "--request-id", "choose", human=True)
        self.assertEqual(json.loads(self.lines(chosen)["ready"]), True)
        self.assertEqual(chosen_errors.count("weight_limit_exceeded"), 1)
        checked, check_errors = self.human("check", case_id)
        self.assertEqual(json.loads(self.lines(checked)["ready"]), True)
        self.assertEqual(check_errors, stderr)
        status, status_errors = self.human("status", case_id)
        self.assertEqual(json.loads(self.lines(status)["ready"]), True)
        self.assertEqual(status_errors, stderr)
        self.assertTrue(self.case(case_id).qualification.gates[0].selected)

    @requires_execution_capture
    def test_json_run_carries_structured_diagnostic_matching_status_check_and_api(self):
        case_id = self.new_case(authored=one(5, 10))
        ticket = self.ticket(case_id)
        stdout, stderr = self.cli_run(case_id, ticket, 30, request="json-run")
        self.assertEqual(stderr, "")
        envelope = json.loads(stdout)
        self.assertEqual((envelope["outcome"], envelope["publication"]["state"]),
                         ("succeeded", "published"))
        result = envelope["result"]
        run_id = str(ticket.id)
        self.assertEqual(result["weight_limit"], {
            "profile_id": "commit", "max_gate_weight_ms": 10,
            "scope": "each_required_instance", "status": "exceeded",
            "exceeded": ["check"], "unknown": [],
            "gates": [{"gate_id": "check", "duration_ms": 30, "source": "measured",
                       "reason": "captured_successful_parent_exits",
                       "rule": "median_last_5_successful_captures_v1",
                       "sample_runs": [run_id]}]})
        self.assertEqual(result["latest_executions"], [
            {"gate_id": "check", "run_id": run_id, "duration_ms": 30, "state": "finished"}])
        self.assertEqual(result["execution"]["state"], "finished")
        status = self.read("status", case_id)
        checked = self.read("check", case_id, expected=1)
        for view in (status, checked):
            self.assertEqual(view["weight_limit"], result["weight_limit"])
            self.assertEqual(view["latest_executions"], result["latest_executions"])
        handle = api.Ledger.open(str(self.root.path)).qualification(str(case_id))
        self.assertEqual(json.loads(json.dumps(asdict(handle.weight_limit()))),
                         result["weight_limit"])
        self.assertEqual([asdict(row) for row in handle.latest_executions()],
                         result["latest_executions"])
        self.assertIsInstance(handle.latest_executions()[0], api.LatestExecution)
        # The stored receipt is the original publication, without any advisory.
        stored = self.ledger.load_cases(self.root).get(case_id)
        self.assertEqual(len(stored.executions), 1)

    @requires_execution_capture
    def test_retry_replays_original_receipt_beside_current_report_without_rerunning(self):
        case_id = self.new_case(authored=one(5, 10))
        first = self.ticket(case_id)
        original = self.json_result(self.cli_run(case_id, first, 6, request="early")[0])
        self.assertEqual(original["weight_limit"]["status"], "within_limit")
        self.cli_run(case_id, self.ticket(case_id), 40, request="later")  # median(6, 40) = 23
        replayed, stderr = self.cli_run(case_id, first, request="early")
        self.assertEqual(stderr, "")
        envelope = json.loads(replayed)
        self.assertEqual(envelope["publication"]["state"], "replayed")
        receipt = envelope["result"]
        self.assertEqual({k: v for k, v in receipt.items()
                          if k not in ("publication", "weight_limit", "latest_executions")},
                         {k: v for k, v in original.items()
                          if k not in ("publication", "weight_limit", "latest_executions")})
        self.assertEqual(receipt["ticket"], str(first.id))
        self.assertEqual(original["latest_executions"][0]["duration_ms"], 6)
        self.assertEqual((receipt["weight_limit"]["status"],
                          receipt["weight_limit"]["gates"][0]["duration_ms"]), ("exceeded", 23))
        self.assertEqual(receipt["latest_executions"][0]["duration_ms"], 40)
        self.assertEqual(self.executed, 2)
        self.assertEqual(len(self.case(case_id).executions), 2)

    @requires_execution_capture
    def test_warning_output_failure_keeps_exit_and_never_repeats_published_work(self):
        case_id = self.new_case(authored=one(5, 10))
        ticket = self.ticket(case_id)
        stdout, _ = self.cli_run(case_id, ticket, 30, request="closed-stderr", human=True,
                                 stderr=FailingStream())
        self.assertEqual(json.loads(self.lines(stdout)["weight_limit"])["status"], "exceeded")
        again, stderr = self.cli_run(case_id, ticket, request="closed-stderr", human=True)
        self.assertIn("weight_limit_exceeded", stderr)
        self.assertEqual(json.loads(self.lines(again)["execution"]),
                         json.loads(self.lines(stdout)["execution"]))
        self.assertEqual(self.executed, 1)
        self.assertEqual(len(self.case(case_id).executions), 1)

    @requires_execution_capture
    def test_timeout_stays_interrupted_with_its_exit_while_advisory_is_reported(self):
        case_id = self.new_case(authored=one(5, 10))
        measured = self.run_ms(case_id, 30)
        ticket = self.ticket(case_id)
        stdout, stderr = self.cli_run(case_id, ticket, request="slow", human=True,
                                      code="import time; time.sleep(30)",
                                      extra=("--timeout-ms", "200"), expected=1)
        rendered = self.lines(stdout)
        self.assertEqual(json.loads(rendered["evaluation"])["outcome"], "interrupted")
        timed_out = self.case(case_id).executions[-1]
        self.assertEqual((timed_out.state, timed_out.termination_reason),
                         (json.loads(rendered["execution"])["state"], "timeout"))
        # The interrupted capture is excluded: the estimate stays the measured 30 ms.
        self.assertIn("check estimate 30 ms (measured median of 1 captured run, ", stderr)
        self.assertEqual(stderr.count("weight_limit_exceeded"), 1)
        json_out, json_errors = self.cli_run(case_id, ticket, request="slow",
                                             code="import time; time.sleep(30)",
                                             extra=("--timeout-ms", "200"), expected=1)
        envelope = json.loads(json_out)
        self.assertEqual((envelope["outcome"], envelope["publication"]["state"], json_errors),
                         ("not_qualified", "replayed", ""))
        entry = envelope["result"]["weight_limit"]["gates"][0]
        self.assertEqual((entry["source"], entry["duration_ms"], entry["sample_runs"]),
                         ("measured", 30, [str(measured.ticket.id)]))
        self.assertEqual(self.executed, 1)


class LimitBoundaries(ResponseFixture):
    def assert_quiet(self, case_id, status):
        for command, expected in (("status", 0), ("check", 1)):
            stdout, stderr = self.human(command, case_id, expected=expected)
            self.assertEqual(stderr, "", command)
            self.assertEqual(json.loads(self.lines(stdout)["weight_limit"])["status"], status)

    @requires_execution_capture
    def test_equal_below_unlimited_and_unknown_costs_do_not_warn(self):
        for label, raw, milliseconds, status in (
                ("equal", one(5, 10), 10, "within_limit"),
                ("below", one(5, 10), 9, "within_limit"),
                ("unlimited", one(5, None), 1000, "unlimited")):
            with self.subTest(label):
                case_id = self.new_case(authored=raw)
                stdout, stderr = self.cli_run(case_id, self.ticket(case_id), milliseconds,
                                              request=label, human=True)
                self.assertEqual(stderr, "")
                self.assertEqual(json.loads(self.lines(stdout)["weight_limit"])["status"], status)
                self.assert_quiet(case_id, status)
        unlimited = self.read("status", case_id)
        self.assertEqual((unlimited["weight_limit"]["gates"], unlimited["latest_executions"]),
                         ([], []))
        # Capture refuses an unknown ceiling check; ambiguity arises from later cohorts.
        unknown = self.new_case(authored=one(5, 10))
        for toolchain, milliseconds in (("a", 1), ("b", 90)):
            self.run_ms(unknown, milliseconds, environment=(("toolchain", toolchain),))
        self.assert_quiet(unknown, "unknown")
        report = self.read("check", unknown, expected=1)
        self.assertEqual((report["weight_limit"]["unknown"], report["weight_limit"]["exceeded"]),
                         (["check"], []))
        self.assertEqual([(row["gate_id"], row["duration_ms"]) for row in
                          report["latest_executions"]], [("check", 90)])

    @requires_execution_capture
    def test_slow_individual_run_that_does_not_move_the_median_does_not_warn(self):
        case_id = self.new_case(authored=one(5, 10))
        for milliseconds in (4, 5):
            self.run_ms(case_id, milliseconds)
        ticket = self.ticket(case_id)
        stdout, stderr = self.cli_run(case_id, ticket, 100, request="outlier", human=True)
        self.assertEqual(stderr, "")
        report = json.loads(self.lines(stdout)["weight_limit"])
        self.assertEqual((report["status"], report["gates"][0]["duration_ms"]),
                         ("within_limit", 5))
        latest = json.loads(self.lines(stdout)["latest_executions"])
        self.assertEqual(latest, [{"gate_id": "check", "run_id": str(ticket.id),
                                   "duration_ms": 100, "state": "finished"}])

    @requires_execution_capture
    def test_multiple_gates_matrix_and_authored_estimates_aggregate_unfiltered(self):
        matrix = {"os": ["linux", "windows"]}
        raw = catalogue(("check", {"duration_ms": 5}, {"matrix": matrix}),
                        ("slow", {"duration_ms": 5}, {}),
                        ("pinned", {"duration_ms": 15, "mode": "override"}, {}),
                        ("docs", {"duration_ms": 5}, {}), maximum=20)
        linux, windows = "check[os=linux]", "check[os=windows]"
        case_id = self.new_case(authored=raw, rows=(linux, windows, "slow", "pinned", "docs"))
        slow = self.run_ms(case_id, 30, gate_id="slow")
        pinned = self.run_ms(case_id, 1000, gate_id="pinned")  # The override sets the estimate.
        # Two measured cohorts without a policy-wide basis are unknown, not exceeded.
        self.run_ms(case_id, 1, gate_id="docs", environment=(("toolchain", "a"),))
        self.run_ms(case_id, 90, gate_id="docs", environment=(("toolchain", "b"),))
        ticket = self.ticket(case_id, linux, environment=(("os", "linux"),))
        _, stderr = self.cli_run(case_id, ticket, 25, request="linux", human=True)
        self.assertEqual(stderr, (
            f"ledgislate: warning: weight_limit_exceeded: qualification {case_id} profile commit: "
            "2 required gate instances exceed the maximum gate weight of 20 ms per instance: "
            f"{linux} estimate 25 ms (measured median of 1 captured run, rule "
            f"median_last_5_successful_captures_v1; latest execution 25 ms, {ticket.id} "
            f"(finished)); slow estimate 30 ms (measured median of 1 captured run, rule "
            f"median_last_5_successful_captures_v1; latest execution 30 ms, {slow.ticket.id} "
            "(finished)). Unknown estimates (not exceeded): docs. Advisory only: "
            "readiness, results and exit status are unchanged; see weight_limit in --json "
            "output.\n"))
        # A display filter for the cheap Windows cell or not-ready rows hides nothing.
        _, filtered = self.human("status", case_id, "--gate", windows, "--not-ready")
        self.assertEqual(filtered, stderr)
        status = self.read("status", case_id, "--gate", windows)
        self.assertEqual([row["gate"] for row in status["gates"]], [windows])
        limit = status["weight_limit"]
        self.assertEqual((limit["status"], limit["exceeded"], limit["unknown"]),
                         ("exceeded", [linux, "slow"], ["docs"]))
        self.assertEqual([(row["gate_id"], row["duration_ms"], row["source"], row["reason"])
                          for row in limit["gates"]],
                         [(linux, 25, "measured", "captured_successful_parent_exits"),
                          (windows, 5, "authored", "authored_fallback"),
                          ("docs", None, "unknown", "multiple_environments_require_selection"),
                          ("pinned", 15, "authored", "authored_override"),
                          ("slow", 30, "measured", "captured_successful_parent_exits")])
        latest = {row["gate_id"]: row["duration_ms"] for row in status["latest_executions"]}
        self.assertEqual(latest, {linux: 25, windows: None, "slow": 30, "pinned": 1000,
                                  "docs": 90})
        self.assertEqual(self.read("status", case_id, "--gate", "pinned")["latest_executions"],
                         status["latest_executions"])
        self.assertEqual(str(pinned.ticket.id), [row["run_id"] for row in status[
            "latest_executions"] if row["gate_id"] == "pinned"][0])
        self.assertEqual([row["gate"] for row in self.read("status", case_id)["gates"]],
                         [linux, windows, "docs", "pinned", "slow"])


class WarningText(unittest.TestCase):
    def test_terminal_controls_are_escaped_and_estimates_kept_apart_from_runs(self):
        # Catalogue and identity parsers already refuse such names; the
        # advisory must still stay inert if any rendered text carries them.
        gate_id = "check\x1b[31m\u202e"
        result = {"qualification": "qualification:q\x07", "weight_limit": {
            "profile_id": "commit\r", "max_gate_weight_ms": 10, "status": "exceeded",
            "scope": "each_required_instance", "exceeded": [gate_id], "unknown": ["x\n"],
            "gates": [{"gate_id": gate_id, "duration_ms": 11, "source": "authored",
                       "reason": "authored_override", "rule": "authored_v1",
                       "sample_runs": []},
                      {"gate_id": "x\n", "duration_ms": None, "source": "unknown",
                       "reason": "no_eligible_captured_measurements_or_authored_weight",
                       "rule": "authored_v1", "sample_runs": []}]},
            "latest_executions": [{"gate_id": gate_id, "run_id": None, "duration_ms": None,
                                   "state": None}]}
        text = weight_warning(result)
        self.assertEqual(text, (
            "ledgislate: warning: weight_limit_exceeded: qualification qualification:q\\u{0007} "
            "profile commit\\u{000d}: 1 required gate instance exceeds the maximum gate weight "
            "of 10 ms per instance: check\\u{001b}[31m\\u{202e} estimate 11 ms (authored "
            "override; no timed execution). Unknown estimates (not exceeded): x\\u{000a}. "
            "Advisory only: readiness, results and exit status are unchanged; see weight_limit "
            "in --json output."))
        for status in ("within_limit", "unknown", "unlimited"):
            self.assertIsNone(weight_warning({**result, "weight_limit": {
                **result["weight_limit"], "status": status}}))
        self.assertIsNone(weight_warning({"qualification": "q"}))


if __name__ == "__main__":
    unittest.main()
