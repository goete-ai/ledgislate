"""Task 16.04: explicit lossy derivatives that cannot launder authority.

Through the public CLI with real captures: JUnit summaries and log excerpts
with completeness annotations, failed and partial transformations, missing
source reports, supplied documents with hallucinated facts or completeness,
derivatives refused as original evidence, a pinned original, and multiple
reduction stages (lossless pack, derivative, payload deletion) after which
history remains but reuse requiring the original is refused.
"""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.identity import parse_id
from ledgislate.storage.evidence import read_capture_metadata
from ledgislate.storage.inspection import inspect, record_policy_deletion
from ledgislate.storage.references import require
from ledgislate.storage.lifetimes import reclaim
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture

REPORT = (b"<testsuites><testsuite name='unit' tests='3' failures='1' errors='0' skipped='0'>"
          b"<testcase classname='app' name='ok'/><testcase classname='app' name='bad'>"
          b"<failure message='boom'/></testcase><testcase classname='app' name='ok2'/>"
          b"</testsuite></testsuites>")
NO_TOTALS = (b"<testsuite name='unit'><testcase classname='app' name='ok'/></testsuite>")


class DerivativeFixture(RecordingFixture):
    def ledger(self):
        ledger = FileLedger()
        return ledger, ledger.admit_root(str(self.state))

    def evidence_capture(self, gate, name, data):
        path = self.base / name
        path.write_bytes(data)
        self.cli("done", *self.here(), "--gate", gate, "--file", str(path),
                 "--request-id", f"{gate}-{name}")
        ledger, root = self.ledger()
        case = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        selected = {g.id: g.selected for g in case.qualification.gates}[gate]
        row = next(r for r in case.evidence if r.result_id == selected)
        return row.evidence[0].capture

    def derive(self, capture, transformation, *options, expect=0, request=None):
        return self.cli("retention", "derive", "--capture", capture, "--transformation",
                        transformation, *options,
                        *(("--request-id", request) if request else ()), expect=expect)

    def derivations(self):
        folder = self.state / "derivations"
        return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


class Transformations(DerivativeFixture):
    def test_junit_summary_with_known_and_unknown_totals(self):
        report = self.evidence_capture("test/unit", "junit.xml", REPORT)
        made = self.derive(report, "junit-summary.v1", request="summary")["result"]
        document = made["document"]
        self.assertEqual(document["facts"], {"suites": 1, "tests": 3, "failures": 1, "errors": 0,
                                             "skipped": 0, "failing_cases": ["app::bad"]})
        self.assertEqual((document["completeness"]["lossy"], document["completeness"]["unknown"]),
                         (True, []))
        self.assertEqual(document["source"]["capture"], report)
        ledger, root = self.ledger()
        derivative = inspect(root, parse_id(made["derivative"], "capture"))
        self.assertEqual(derivative.derived_from, report)
        self.assertEqual(ledger.evidence_status(root, (made["derivative"],)),
                         {made["derivative"]: "derivative"})
        # The same request replays; no second derivative is recorded.
        again = self.derive(report, "junit-summary.v1", request="summary")["result"]
        self.assertEqual((again["derivative"], again["publication"]["state"]),
                         (made["derivative"], "replayed"))
        self.assertEqual(len(self.derivations()), 1)
        # A report without stated totals yields unknown fields, never guesses.
        sparse = self.evidence_capture("test/integration", "sparse.xml", NO_TOTALS)
        partial = self.derive(sparse, "junit-summary.v1")["result"]["document"]
        self.assertEqual(sorted(partial["completeness"]["unknown"]), sorted(
            ["errors", "failures", "skipped", "tests"]))
        self.assertNotIn("tests", partial["facts"])

    def test_log_excerpts_annotate_truncation(self):
        log = "\n".join(f"line {i}" + (" error" if i % 3 == 0 else "") for i in range(30)) + "\n"
        capture = self.evidence_capture("test/unit", "run.log", log.encode())
        made = self.derive(capture, "log-excerpts.v1", "--config",
                           json.dumps({"patterns": ["error"], "max_lines": 4}))["result"]
        facts, completeness = made["document"]["facts"], made["document"]["completeness"]
        self.assertEqual((facts["total_lines"], facts["matched_lines"], len(facts["excerpts"])),
                         (30, 10, 4))
        self.assertEqual((completeness["truncated"], completeness["dropped"]),
                         (True, {"unmatched_lines": 20, "matched_lines": 6}))

    def test_failed_and_partial_transforms_record_nothing(self):
        broken = self.evidence_capture("test/unit", "broken.xml", REPORT[:40])  # Truncated XML.
        error = self.derive(broken, "junit-summary.v1", expect=2)["error"]
        self.assertIn("not a complete JUnit XML report", error["message"])
        binary = self.evidence_capture("test/integration", "bin.log", b"\xff\xfe\x00")
        self.assertIn("not UTF-8", self.derive(binary, "log-excerpts.v1", expect=2)[
            "error"]["message"])
        self.assertIn("unknown transformation",
                      self.derive(binary, "summarize-with-model", expect=2)["error"]["message"])
        self.assertEqual(self.derivations(), [])

    def test_a_missing_source_report_cannot_be_derived(self):
        report = self.evidence_capture("test/unit", "junit.xml", REPORT)
        ledger, root = self.ledger()
        record = read_capture_metadata(root, parse_id(report, "capture"))
        (self.state / "objects" / "sha256" / record.object.hex).unlink()
        record_policy_deletion(root, parse_id(report, "capture"), "logs-30-days")
        error = self.derive(report, "junit-summary.v1", expect=3)["error"]
        self.assertIn(error["code"], ("integrity_failure", "invalid_request"))
        self.assertEqual(self.derivations(), [])


class Claims(DerivativeFixture):
    def supplied(self, capture, transformation, change):
        made = self.derive(capture, transformation, request="baseline")["result"]["document"]
        document = json.loads(json.dumps(made))
        change(document)
        path = self.base / "supplied.json"
        path.write_text(json.dumps(document))
        return path

    def test_hallucinated_facts_and_completeness_are_refused(self):
        sparse = self.evidence_capture("test/unit", "sparse.xml", NO_TOTALS)
        cases = {
            "facts its source does not support": lambda d: d["facts"].update(tests=5),
            "not in the source: coverage": lambda d: d["facts"].update(coverage="98%"),
            "completeness annotation does not match": lambda d: (
                d["completeness"].update(unknown=[]), d["completeness"]["known"].append("tests")),
            "another source": lambda d: d["source"].update(size=1),
        }
        self.derive(sparse, "junit-summary.v1", request="baseline")  # The honest baseline.
        before = self.derivations()
        for message, change in cases.items():
            with self.subTest(message):
                path = self.supplied(sparse, "junit-summary.v1", change)
                error = self.derive(sparse, "junit-summary.v1", "--document", str(path),
                                    expect=2)["error"]
                self.assertIn(message, error["message"])
        self.assertEqual(self.derivations(), before)
        # An honest supplied document may carry free text, kept as unverified.
        honest = self.supplied(sparse, "junit-summary.v1",
                               lambda d: d.update(annotation="looks fine to me"))
        made = self.derive(sparse, "junit-summary.v1", "--document", str(honest))["result"]
        self.assertEqual(made["document"]["annotation"], "looks fine to me")
        record = json.loads((self.state / "derivations" /
                             f"{made['derivative']}.json").read_text())
        self.assertTrue(record["details"]["annotation_unverified"])

    def test_a_derivative_never_substitutes_for_original_evidence(self):
        report = self.evidence_capture("test/unit", "junit.xml", REPORT)
        made = self.derive(report, "junit-summary.v1")["result"]
        ledger, root = self.ledger()
        derivative = parse_id(made["derivative"], "capture")
        for options in ({"verified": True}, {"retained": True}):
            with self.assertRaisesRegex(InvalidRequest, "cannot substitute for original"):
                require(root, derivative, **options)
        require(root, parse_id(report, "capture"), verified=True)  # The original still can.


class Stages(DerivativeFixture):
    def test_pinned_original_and_multiple_reduction_stages(self):
        report = self.evidence_capture("test/unit", "junit.xml", REPORT)
        for gate in ("review/diff", "test/integration"):
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok",
                     "--request-id", "ok-" + gate)
        self.assertTrue(self.cli("check", *self.here())["result"]["ready"])
        ledger, root = self.ledger()
        record = read_capture_metadata(root, parse_id(report, "capture"))
        # Stage 1: lossless pack; the original stays usable.
        self.cli("retention", "pack", "--object", str(record.object), "--request-id", "pack")
        self.assertTrue(self.cli("check", *self.here())["result"]["ready"])
        # Stage 2: an explicit derivative while the original is pinned.
        self.cli("retention", "pin", "--capture", report, "--reason", "legal hold")
        made = self.derive(report, "junit-summary.v1")["result"]
        holds = self.cli("retention", "holds", "--at", "0")["result"]
        original_row = next(r for r in holds["objects"] if report in r["attachments"])
        self.assertIn("pin:legal hold", original_row["holds"])
        self.assertEqual(original_row["derivatives"], [made["derivative"]])
        self.cli("retention", "unpin", "--capture", report)
        # Stage 3: the original payload is deleted (as 16.05 will), leaving a tombstone.
        (self.state / "objects" / "packed" / f"{record.object.hex}.json").unlink()
        record_policy_deletion(root, parse_id(report, "capture"), "reports-180-days")
        gone = inspect(root, parse_id(report, "capture"))
        self.assertEqual((gone.availability, gone.derivatives),
                         ("derivative_only", (made["derivative"],)))
        check = self.cli("check", *self.here(), expect=1)["result"]
        unit = next(g for g in check["gates"] if g["gate"] == "test/unit")
        self.assertFalse(unit["ready"])  # Reuse that needs the original is refused...
        case = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        self.assertTrue(any(r.gate_id == "test/unit" for r in case.qualification.results))
        # ...while history stays, and the derivative remains readable and retained.
        self.assertEqual(inspect(root, parse_id(made["derivative"], "capture")).availability,
                         "owned_original")
        reclaim(root, now=10**10, grace=0)
        self.assertEqual(inspect(root, parse_id(made["derivative"], "capture")).availability,
                         "owned_original")


if __name__ == "__main__":
    unittest.main()
