"""Task 10.04: actual product report imports, strict coverage and negative controls.

Expected cases/rows are independent literal fixtures. Hand-built JSON manifests
use hashlib rather than the product serializer to avoid circular validation.
Real captures and shared publications exercise the same domain result path used
by existing clients; later run CLI/result-selection workflow work is not assumed.
"""

from copy import deepcopy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests")]

from ledgislate.domain.cases import CaseBook, open_case, refresh_candidate
from ledgislate.domain.codec import decode, encode
from ledgislate.domain.contracts import Gate, Projection, Qualification, Result, evaluate, record, reset
from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest
from ledgislate.domain.identity import TypedID, canonical_json, digest_bytes
from ledgislate.domain.provenance import Origin
from ledgislate.domain.report_contract import (MAX_BYTES, ReportBinding, ReportCheck, ReportPlan,
    ReportPolicy, ReportShard, ShardPlan, TestInstance, TestOutcome, check_report, report_document)
from ledgislate.domain.reports import (prepare_validation, record_validation, ticket_report_binding)
from ledgislate.domain.results import EvidenceRef, record_result, select_result
from ledgislate.domain.tickets import issue_ticket, record_ticket_result
from ledgislate.execution import reports as report_service
from ledgislate.services.policy import capture_policy, create_qualification, propose_refresh
from ledgislate.storage.cases import load_cases
from ledgislate.storage.files import acquire_writer_lock
from ledgislate.storage.inspection import evidence_ref
from ledgislate.storage.lifetimes import reclaim
from ledgislate.storage.snapshots import snapshot
from test_execution_runner import ExecutionFixture
from test_policy_revisions import gate, profile
from platform_support import requires_execution_capture


LINUX = (TestInstance("linux-py311", "suite.test_a"), TestInstance("linux-py311", "suite.test_b"))
MAC = (TestInstance("macos-py312", "suite.test_a"),)
STRICT = ReportPolicy(required_rows=("linux-py311",))
PLAN = ReportPlan("ci/original-run-1", (ShardPlan("one", LINUX), ShardPlan("two", MAC)))
BINDING = ReportBinding("tkt_" + "1" * 32, PLAN.run_id, "qual_" + "2" * 32,
                        "candidate-original", "check", 0, "contract-original",
                        "sha256:" + "3" * 64, PLAN.digest)
IMPORTED = Origin("imported_report", actor="external CI", attached_at="2030-01-02T03:04:05Z")


def sha(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def seal(report):
    report["manifest"]["shards"] = [{"id": shard["id"], "digest": sha(shard)} for shard in report["shards"]]
    return report


def document(plan=PLAN, binding=BINDING):
    bound = {name: getattr(binding, name) for name in
             ("ticket", "run", "qualification", "candidate", "gate", "epoch", "contract", "inputs", "plan")}
    shards = []
    for planned in plan.shards:
        cases = [[i.row, i.case] for i in planned.expected]
        shards.append({"id": planned.id, "binding": dict(bound), "expected": deepcopy(cases),
                       "discovered": deepcopy(cases), "executed": deepcopy(cases),
                       "outcomes": [{"instance": i, "outcome": "passed", "reason": ""} for i in cases],
                       "inventory_complete": True, "complete": True, "exit_status": 0})
    return seal({"format": "ledgislate.test-report", "schema_version": 1,
                 "manifest": {"binding": bound, "complete": True, "shards": []}, "shards": shards})


def bytes_of(report):
    return json.dumps(report, ensure_ascii=False, indent=2).encode()


def check(report, *, plan=PLAN, binding=BINDING, policy=STRICT):
    return check_report(bytes_of(report), plan=plan, binding=binding, policy=policy)


class ReportContract(unittest.TestCase):
    def test_plan_digest_and_canonical_identity_are_independent_of_order(self):
        expected = {"run_id": "ci/original-run-1", "inventory_complete": True,
                    "shards": [{"id": "one", "expected": [["linux-py311", "suite.test_a"],
                                                               ["linux-py311", "suite.test_b"]]},
                               {"id": "two", "expected": [["macos-py312", "suite.test_a"]]}]}
        self.assertEqual(PLAN.digest, sha(["ledgislate.report-plan.v1", expected]))
        self.assertEqual(PLAN, ReportPlan(PLAN.run_id, tuple(reversed(PLAN.shards))))
        self.assertNotEqual(PLAN.digest, replace(PLAN, run_id="another-run").digest)
        self.assertNotEqual(PLAN.digest, replace(PLAN, inventory_complete=False).digest)

    def test_complete_merged_shards_keep_same_case_name_distinct_by_row(self):
        result = check(document())
        self.assertEqual((result.status, result.reasons), ("valid", ()))
        self.assertEqual(tuple(s.id for s in result.shards), ("one", "two"))
        self.assertEqual(tuple(o.instance for s in result.shards for o in s.outcomes), LINUX + MAC)
        product = report_document(BINDING, result.shards)
        self.assertEqual(check(product), result)
        self.assertEqual(decode(encode(result)), result)

    def test_zero_cases_never_pass_even_with_exit_zero(self):
        plan = ReportPlan(PLAN.run_id, (ShardPlan("empty", ()),))
        bound = replace(BINDING, plan=plan.digest)
        result = check(document(plan, bound), plan=plan, binding=bound)
        self.assertEqual(result.status, "invalid")
        self.assertIn("zero expected test cases", result.reasons)
        self.assertIn("zero executed test cases", result.reasons)
        plan = ReportPlan(PLAN.run_id, ())
        bound = replace(BINDING, plan=plan.digest)
        self.assertEqual(check(document(plan, bound), plan=plan, binding=bound).status, "invalid")

    def test_expected_inventory_cannot_be_removed_or_redefined_by_reporter(self):
        for fields in (("discovered",), ("executed",), ("outcomes",),
                       ("expected", "discovered", "executed", "outcomes")):
            with self.subTest(fields=fields):
                report = document()
                for name in fields:
                    report["shards"][0][name].pop()
                self.assertEqual(check(seal(report)).status, "invalid")
        report = document()
        report["shards"][0]["discovered"].append(["linux-py311", "not-expected"])
        self.assertEqual(check(seal(report)).status, "invalid")

    def test_duplicate_ids_and_contradictory_outcomes_are_not_deduplicated(self):
        for name in ("expected", "discovered", "executed", "outcomes"):
            with self.subTest(name=name):
                report = document()
                report["shards"][0][name].append(deepcopy(report["shards"][0][name][0]))
                result = check(seal(report))
                self.assertEqual(result.status, "invalid")
                self.assertIn("duplicate", " ".join(result.reasons))
        report = document()
        duplicate = deepcopy(report["shards"][0]["outcomes"][0])
        duplicate["outcome"] = "failed"
        report["shards"][0]["outcomes"].append(duplicate)
        self.assertEqual(check(seal(report)).status, "invalid")

    def test_cross_shard_duplicates_and_invented_shards_fail(self):
        report = document()
        for name in ("expected", "discovered", "executed", "outcomes"):
            report["shards"][1][name] = deepcopy(report["shards"][0][name])
        self.assertIn("duplicate", " ".join(check(seal(report)).reasons))
        report = document()
        report["shards"][1]["id"] = "unexpected"
        self.assertIn("missing or unexpected planned shards", check(seal(report)).reasons)
        report = document()
        report["shards"].pop()
        self.assertEqual(check(seal(report)).status, "invalid")
        report = document()
        report["shards"].append(deepcopy(report["shards"][0]))
        self.assertEqual(check(seal(report)).status, "invalid")

    def test_missing_failed_skipped_interrupted_and_not_run_do_not_pass(self):
        for outcome in ("failed", "error", "skipped", "interrupted", "not_run"):
            with self.subTest(outcome=outcome):
                report = document()
                report["shards"][0]["outcomes"][0]["outcome"] = outcome
                result = check(seal(report))
                self.assertEqual(result.status, "invalid")
                self.assertTrue(all(s.exit_status == 0 for s in result.shards))
        report = document()
        report["shards"][0]["exit_status"] = 1
        self.assertEqual(check(seal(report)).status, "invalid")
        report["shards"][0]["exit_status"] = None
        self.assertEqual(check(seal(report)).status, "invalid")

    def test_no_skips_and_required_matrix_rows_are_independent(self):
        report = document()
        report["shards"][1]["executed"] = []
        report["shards"][1]["outcomes"][0]["outcome"] = "skipped"
        report["shards"][1]["outcomes"][0]["reason"] = "optional platform unavailable"
        policy = replace(STRICT, no_skips=False)
        self.assertEqual(check(seal(report), policy=policy).status, "valid")
        self.assertEqual(check(report).status, "invalid")
        policy = replace(policy, required_rows=("macos-py312",))
        self.assertEqual(check(report, policy=policy).status, "invalid")
        self.assertEqual(check(document(), policy=replace(STRICT, required_rows=("missing-platform",))).status,
                         "invalid")

    def test_all_skips_cannot_launder_zero_execution_as_started_cases(self):
        report = document()
        for shard in report["shards"]:
            for item in shard["outcomes"]:
                item["outcome"] = "skipped"
        result = check(seal(report), policy=ReportPolicy(no_skips=False))
        self.assertEqual(result.status, "invalid")
        self.assertIn("zero passing executed test cases", result.reasons)

    def test_complete_inventory_flag_does_not_make_known_obligations_optional(self):
        report = document()
        report["shards"][0]["inventory_complete"] = False
        self.assertEqual(check(seal(report)).status, "invalid")
        self.assertEqual(check(report, policy=replace(STRICT, complete_inventory=False)).status, "valid")
        plan = replace(PLAN, inventory_complete=False)
        bound = replace(BINDING, plan=plan.digest)
        self.assertEqual(check(document(plan, bound), plan=plan, binding=bound).status, "invalid")
        report = document()
        report["shards"][0]["executed"].pop()
        self.assertEqual(check(seal(report), policy=ReportPolicy(False, False)).status, "invalid")

    def test_wrong_original_binding_fields_fail_even_with_resealed_manifest(self):
        for field in ("ticket", "run", "qualification", "candidate", "gate", "epoch", "contract", "inputs", "plan"):
            with self.subTest(field=field):
                report = document()
                old = report["manifest"]["binding"][field]
                changed = 10 if field == "epoch" else "sha256:" + "a" * 64 if field in ("inputs", "plan") else old + "-wrong"
                report["manifest"]["binding"][field] = changed
                for shard in report["shards"]:
                    shard["binding"][field] = changed
                self.assertEqual(check(seal(report)).status, "invalid")
        report = document()
        report["shards"][1]["binding"]["run"] = "another shard attempt"
        self.assertIn("merged shard belongs to another original binding", check(seal(report)).reasons)

    def test_truncation_and_corrupted_manifests_fail(self):
        report = document()
        report["manifest"]["complete"] = False
        self.assertEqual(check(report).status, "invalid")
        report = document()
        report["shards"][1]["complete"] = False
        self.assertEqual(check(seal(report)).status, "invalid")
        for change in (lambda r: r["manifest"]["shards"].pop(),
                       lambda r: r["manifest"]["shards"].append(r["manifest"]["shards"][0]),
                       lambda r: r["manifest"]["shards"][0].update(digest="sha256:" + "0" * 64),
                       lambda r: r["manifest"]["shards"][0].update(extra="unrecognized"),
                       lambda r: r["shards"][0]["outcomes"][0].update(outcome="failed")):
            report = document()
            change(report)
            self.assertEqual(check(report).status, "invalid")
        data = bytes_of(document())
        for prefix in (b"", data[:2], data[:-10], data + b"garbage"):
            self.assertEqual(check_report(prefix, plan=PLAN, binding=BINDING, policy=STRICT).status, "invalid")

    def test_parser_refuses_unknown_fields_duplicate_json_keys_types_and_resources(self):
        for change in (lambda r: r.update(unrecognized=True),
                       lambda r: r["manifest"].update(complete=1),
                       lambda r: r["shards"][0].update(exit_status=False),
                       lambda r: r["shards"][0].update(outcomes={}),
                       lambda r: r["shards"][0]["outcomes"][0].update(outcome="unknown"),
                       lambda r: r["shards"][0]["discovered"][0].__setitem__(1, "\ud800")):
            report = document()
            change(report)
            # ASCII escaping permits a deliberately invalid Unicode value; the
            # decoder must refuse it rather than crash or normalize its identity.
            data = json.dumps(report, ensure_ascii=True).encode()
            self.assertEqual(check_report(data, plan=PLAN, binding=BINDING, policy=STRICT).status, "invalid")
        for data in (b'{"format":"ledgislate.test-report","format":"other"}',
                     b'{"format":"ledgislate.test-report","schema_version":NaN}',
                     b'{"format":"ledgislate.test-report","schema_version":1,"manifest":'
                     + b"[" * 1500 + b"]" * 1500 + b"}", b"x" * (MAX_BYTES + 1)):
            self.assertEqual(check_report(data, plan=PLAN, binding=BINDING, policy=STRICT).status, "invalid")

    def test_unsupported_formats_versions_and_absent_plan_are_not_passes(self):
        for data in (b'{"tests":10,"failures":0}', b'[]',
                     b'{"format":"ledgislate.test-report","schema_version":2}'):
            self.assertEqual(check_report(data, plan=PLAN, binding=BINDING, policy=STRICT).status, "unsupported")
        self.assertEqual(check(document(), plan=None, binding=None).status, "invalid")

    def test_immutable_values_refuse_ambiguous_plan_and_policy(self):
        with self.assertRaises(InvalidRequest):
            ReportPlan("run", (PLAN.shards[0], PLAN.shards[0]))
        with self.assertRaises(InvalidRequest):
            ReportPlan("run", (PLAN.shards[0], ShardPlan("different", LINUX)))
        for build in (lambda: ReportPolicy(no_skips=1), lambda: ReportPolicy(required_rows=("linux", "linux")),
                      lambda: TestInstance("", "case"), lambda: ShardPlan("x", list(LINUX)),
                      lambda: ReportPlan("run", ("not-a-shard",)),
                      lambda: ReportCheck("valid", (), None, ())):
            with self.assertRaises(InvalidRequest):
                build()


class ReportFixture(ExecutionFixture):
    def opened(self, *, policy=STRICT, plan=None, local=False, with_plan=True):
        _, candidate = self.snapshot(name="work-" + str(next(self.numbers)))
        case_id, ticket_id = self.fresh_id("qualification"), self.fresh_id("ticket")
        plan = plan or replace(PLAN, run_id=str(ticket_id) if local else PLAN.run_id)
        source = (gate("check", evidence={"accept": ["file"], "report": policy.document()})
                  + profile(("check",)))
        qualification = create_qualification(Qualification(
            str(case_id), candidate.admitted(), "unfrozen",
            (Gate("check", 0, Projection((("candidate", str(candidate.content_id)),))),)), source, "commit")

        def change(book):
            book = open_case(book, qualification, "none:reports-" + str(case_id), case_id=case_id)
            book = self.with_case(book, replace(book.get(case_id), candidates=(candidate,)))
            return issue_ticket(book, case_id, "check", ticket_id=ticket_id, request="fixture-report-ticket",
                                report_plan=plan if with_plan else None)[0]

        book = self.publish(change)
        return case_id, book.get(case_id).tickets[0]

    def captured(self, data):
        path = self.base / ("report-" + str(next(self.numbers)) + ".json")
        path.write_bytes(data)
        return self.ledger.capture_evidence(self.root, "file", str(path))

    def imported(self, case_id, ticket, report=None, *, data=None, origin=IMPORTED, operation=None):
        if data is None:
            data = bytes_of(report or document(ticket.report_plan, ticket_report_binding(ticket)))
        ref = self.captured(data)
        operation = operation or self.fresh_id("operation")
        validation = self.ledger.validate_report(self.root, case_id, ticket.id, ref.capture,
                                                  operation=operation, origin=origin)
        return ref, validation, operation

    def finish(self, case_id, ticket, ref, validation, *, outcome="passed", select=True):
        result = "report-result-" + str(next(self.numbers))
        book = self.publish(lambda book: record_result(book, case_id, ticket.id, result_id=result,
            outcome=outcome, evidence=(ref,), origin=validation.origin, select=select,
            report_validation=validation.id))
        return book, result


class ReportPublication(ReportFixture):
    def test_import_retains_original_bytes_claims_and_validation_without_selection(self):
        case_id, ticket = self.opened()
        ref, validation, operation = self.imported(case_id, ticket)
        case = load_cases(self.root).get(case_id)
        self.assertEqual(validation.check.status, "valid")
        self.assertEqual(case.reports, (validation,))
        self.assertEqual(case.qualification.results, ())
        self.assertFalse(evaluate(case.qualification).ready)
        self.assertEqual(validation.origin.kind, "imported_report")
        self.assertEqual(validation.origin.claimed_run, PLAN.run_id)
        self.assertEqual(validation.origin.attached_at, IMPORTED.attached_at)
        self.assertIsNone(validation.origin.execution)
        self.assertEqual(decode(encode(validation)), validation)
        view = snapshot(self.root, history=True, verify_objects=True)
        self.assertEqual(view.problems, ())
        self.assertTrue(any(r.kind == "object" and str(r.digest) == validation.object_id
                            for rec in view.envelope.records for r in rec.references))
        book, result = self.finish(case_id, ticket, ref, validation, select=False)
        self.assertFalse(evaluate(book.get(case_id).qualification).ready)
        book = self.publish(lambda book: select_result(book, case_id, "check", result,
            expected_revision=book.get(case_id).qualification.revision))
        self.assertTrue(evaluate(book.get(case_id).qualification).ready)
        self.assertEqual(book.get(case_id).evidence[-1].report_validation, validation.id)
        self.assertEqual(load_cases(self.root), book)

    def test_shared_recorders_and_low_level_evaluation_cannot_bypass_report_requirement(self):
        case_id, ticket = self.opened()
        ref = self.captured(b"exit zero but no report")
        book = load_cases(self.root)
        with self.assertRaisesRegex(InvalidRequest, "valid structured report"):
            record_result(book, case_id, ticket.id, result_id="manual", outcome="passed",
                          evidence=(ref,), origin=Origin("manual_assertion"))
        with self.assertRaisesRegex(InvalidRequest, "valid structured report"):
            record_ticket_result(book, case_id, ticket.id, result_id="direct", outcome="passed")
        q = book.get(case_id).qualification
        direct = record(q, Result("raw", ticket.gate, ticket.candidate, ticket.epoch,
                                 "passed", ticket.projection, ticket.contract))
        self.assertFalse(evaluate(direct).ready)
        self.assertIn("structured_report_required", evaluate(direct).gates[0].reasons)
        from ledgislate.domain.readiness import assess
        unchecked = self.with_case(book, replace(book.get(case_id), qualification=direct))
        self.assertFalse(assess(unchecked, case_id, now=0).ready)
        self.assertEqual(assess(unchecked, case_id, now=0).gates[0].satisfied_by, "unsatisfied")
        self.assertFalse(evaluate(load_cases(self.root).get(case_id).qualification).ready)

    def test_invalid_reports_publish_diagnostics_and_failure_evidence_but_no_pass(self):
        case_id, ticket = self.opened()
        for bad in ("missing", "failed", "skipped", "truncated", "wrong-candidate", "bad-manifest"):
            with self.subTest(bad=bad):
                report = document(ticket.report_plan, ticket_report_binding(ticket))
                if bad == "missing":
                    report["shards"][0]["executed"].pop()
                elif bad in ("failed", "skipped"):
                    report["shards"][0]["outcomes"][0]["outcome"] = bad
                elif bad == "truncated":
                    report["shards"][0]["complete"] = False
                elif bad == "wrong-candidate":
                    report["shards"][0]["binding"]["candidate"] = "another-candidate"
                seal(report)
                if bad == "bad-manifest":
                    report["manifest"]["shards"][0]["digest"] = "sha256:" + "0" * 64
                ref, validation, _ = self.imported(case_id, ticket, report)
                self.assertEqual(validation.check.status, "invalid")
                before = load_cases(self.root)
                with self.assertRaisesRegex(InvalidRequest, "valid structured report"):
                    self.finish(case_id, ticket, ref, validation)
                self.assertEqual(load_cases(self.root), before)
                failed, _ = self.finish(case_id, ticket, ref, validation, outcome="failed")
                self.assertFalse(evaluate(failed.get(case_id).qualification).ready)
        self.assertEqual(len(load_cases(self.root).get(case_id).reports), 6)

    def test_unsupported_report_is_retained_as_attachment_not_a_validated_pass(self):
        case_id, ticket = self.opened()
        ref, validation, _ = self.imported(case_id, ticket, data=b'{"format":"vendor-report","passed":true}')
        self.assertEqual(validation.check.status, "unsupported")
        self.assertEqual(evidence_ref(self.root, TypedID("capture", ref.capture[4:])).availability,
                         "owned_original")
        with self.assertRaisesRegex(InvalidRequest, "valid structured report"):
            self.finish(case_id, ticket, ref, validation)
        book, _ = self.finish(case_id, ticket, ref, validation, outcome="not_run")
        self.assertFalse(evaluate(book.get(case_id).qualification).ready)

    def test_caller_cannot_relabel_import_provenance_or_substitute_attachment(self):
        case_id, ticket = self.opened()
        ref, validation, _ = self.imported(case_id, ticket)
        other = self.captured(b"other attachment")
        for evidence, origin in (((ref,), Origin("manual_assertion")), ((other,), validation.origin)):
            with self.assertRaises(InvalidRequest):
                record_result(load_cases(self.root), case_id, ticket.id, result_id="forged", outcome="passed",
                              evidence=evidence, origin=origin, report_validation=validation.id)
        before = load_cases(self.root)
        with self.assertRaisesRegex(InvalidRequest, "contradicts"):
            self.ledger.validate_report(self.root, case_id, ticket.id, ref.capture,
                operation=self.fresh_id("operation"), origin=replace(IMPORTED, claimed_candidate="current-other"))
        self.assertEqual(load_cases(self.root), before)
        other_case, other_ticket = self.opened()
        with self.assertRaises(InvalidRequest):
            record_result(load_cases(self.root), other_case, other_ticket.id, result_id="wrong-ticket",
                          outcome="passed", evidence=(ref,), origin=validation.origin,
                          report_validation=validation.id)

    def test_old_report_cannot_bind_a_new_ticket_even_on_equal_source(self):
        case_id, ticket = self.opened()
        report = document(ticket.report_plan, ticket_report_binding(ticket))
        ticket2 = self.fresh_id("ticket")
        book = self.publish(lambda book: issue_ticket(book, case_id, "check", ticket_id=ticket2,
            request="new-attempt", report_plan=ticket.report_plan)[0])
        newer = book.get(case_id).tickets[-1]
        ref, validation, _ = self.imported(case_id, newer, report)
        self.assertEqual(validation.check.status, "invalid")
        self.assertEqual(validation.check.binding.ticket, str(ticket.id))
        with self.assertRaises(InvalidRequest):
            self.finish(case_id, newer, ref, validation)

    def test_late_validation_and_result_keep_original_epoch_after_reset(self):
        case_id, ticket = self.opened()
        self.publish(lambda book: self.with_case(book, replace(book.get(case_id), qualification=reset(
            book.get(case_id).qualification, ("check",), reason="new epoch",
            expected_revision=book.get(case_id).qualification.revision))))
        ref, validation, _ = self.imported(case_id, ticket)
        self.assertEqual(validation.check.status, "valid")
        book, _ = self.finish(case_id, ticket, ref, validation)
        case = book.get(case_id)
        self.assertEqual(case.qualification.results[-1].epoch, 0)
        self.assertEqual(case.qualification.gates[0].epoch, 1)
        self.assertIsNone(case.qualification.gates[0].selected)
        self.assertFalse(evaluate(case.qualification).ready)

    def test_refresh_reuses_only_original_projection_never_relabels_candidate(self):
        case_id, ticket = self.opened()
        ref, validation, _ = self.imported(case_id, ticket)
        book, _ = self.finish(case_id, ticket, ref, validation)
        old_candidate = book.get(case_id).candidates[0]
        from ledgislate.adapters.files.workspace import capture_fileset
        workspace = self.base / "changed-work"
        workspace.mkdir()
        (workspace / "input").write_text("changed")
        candidate = capture_fileset(self.fresh_id("candidate"), workspace, ("input",), store=self.root)
        self.publish(lambda book: refresh_candidate(book, case_id, candidate,
            (("check", Projection((("candidate", str(candidate.content_id)),))),),
            expected_revision=book.get(case_id).qualification.revision))
        case = load_cases(self.root).get(case_id)
        self.assertEqual(case.reports[0].check.binding.candidate, str(old_candidate.id))
        self.assertEqual(evaluate(case.qualification).gates[0].applicability, "stale")
        self.assertFalse(evaluate(case.qualification).ready)

    def test_exact_retry_replays_original_after_payload_loss_and_changed_retry_conflicts(self):
        case_id, ticket = self.opened()
        ref, validation, operation = self.imported(case_id, ticket)
        prior = snapshot(self.root).pointer
        self.assertEqual(self.ledger.validate_report(self.root, case_id, ticket.id, ref.capture,
            operation=operation, origin=IMPORTED), validation)
        self.assertEqual(snapshot(self.root).pointer, prior)
        (self.root.path / "objects" / "sha256" / validation.object_id.split(":")[1]).unlink()
        self.assertEqual(self.ledger.validate_report(self.root, case_id, ticket.id, ref.capture,
            operation=operation, origin=IMPORTED), validation)
        with self.assertRaises(Conflict):
            self.ledger.validate_report(self.root, case_id, ticket.id, ref.capture, operation=operation,
                origin=replace(IMPORTED, actor="different"))
        with self.assertRaises((IntegrityFailure, InvalidRequest)):
            self.ledger.validate_report(self.root, case_id, ticket.id, ref.capture,
                operation=self.fresh_id("operation"), origin=IMPORTED)
        self.assertEqual(len(load_cases(self.root).get(case_id).reports), 1)

    def test_case_decode_refuses_report_policy_substitution(self):
        case_id, ticket = self.opened()
        _, validation, _ = self.imported(case_id, ticket)
        case = load_cases(self.root).get(case_id)
        forged = replace(validation, policy=ReportPolicy(no_skips=False))
        with self.assertRaisesRegex(InvalidRequest, "issued ticket"):
            replace(case, reports=(forged,))

    def test_corrupted_owned_bytes_and_metadata_are_not_a_report_validation(self):
        case_id, ticket = self.opened()
        ref = self.captured(bytes_of(document(ticket.report_plan, ticket_report_binding(ticket))))
        metadata_path = self.root.path / "staging" / (ref.capture + ".json")
        metadata = json.loads(metadata_path.read_bytes())
        object_path = self.root.path / "objects" / "sha256" / metadata["object"].split(":")[1]
        original = object_path.read_bytes()
        object_path.write_bytes(original[:-5])
        before = snapshot(self.root).pointer
        with self.assertRaises(IntegrityFailure):
            self.ledger.validate_report(self.root, case_id, ticket.id, ref.capture,
                operation=self.fresh_id("operation"), origin=IMPORTED)
        self.assertEqual(snapshot(self.root).pointer, before)
        object_path.write_bytes(original)
        metadata["size"] += 1
        metadata_path.write_bytes(canonical_json(metadata))
        with self.assertRaises(IntegrityFailure):
            self.ledger.validate_report(self.root, case_id, ticket.id, ref.capture,
                operation=self.fresh_id("operation"), origin=IMPORTED)
        self.assertEqual(load_cases(self.root).get(case_id).reports, ())

    def test_validated_reports_are_reachable_without_selecting_a_result(self):
        case_id, ticket = self.opened()
        ref, validation, _ = self.imported(case_id, ticket)
        result = reclaim(self.root, now=10**12, grace=0)
        self.assertNotIn(ref.capture, result.abandoned_captures)
        self.assertTrue((self.root.path / "objects" / "sha256" / validation.object_id.split(":")[1]).is_file())
        self.assertEqual(self.ledger.evidence_status(self.root, (ref.capture,))[ref.capture], "owned_original")

    def test_validation_parsing_is_outside_writer_lock(self):
        case_id, ticket = self.opened()
        original = report_service.prepare_validation
        invoked = []
        def unlocked(*args, **kwargs):
            with acquire_writer_lock(self.root) as lock:
                self.assertTrue(lock.held)
            invoked.append(True)
            return original(*args, **kwargs)
        with mock.patch.object(report_service, "prepare_validation", unlocked):
            _, validation, _ = self.imported(case_id, ticket)
        self.assertEqual(invoked, [True])
        self.assertEqual(validation.check.status, "valid")

    def test_missing_preissued_plan_and_changed_ticket_retry_are_refused(self):
        case_id, ticket = self.opened(with_plan=False)
        _, validation, _ = self.imported(case_id, ticket, document())
        self.assertEqual(validation.check.status, "invalid")
        with self.assertRaises(Conflict):
            issue_ticket(load_cases(self.root), case_id, "check", ticket_id=ticket.id,
                         request=ticket.request, report_plan=PLAN)


class ReportsWithRealProcesses(ReportFixture):
    @requires_execution_capture
    def test_observed_exit_zero_is_not_report_coverage_but_complete_report_can_qualify(self):
        for missing in (True, False):
            with self.subTest(missing=missing):
                case_id, ticket = self.opened(local=True)
                report = document(ticket.report_plan, ticket_report_binding(ticket))
                if missing:
                    report["shards"][0]["executed"].pop()
                report = seal(report)
                path = self.base / ("process-report-" + str(next(self.numbers)) + ".json")
                command = self.script("from pathlib import Path; Path(" + repr(str(path))
                                      + ").write_bytes(" + repr(bytes_of(report)) + "); print('exit zero')")
                run = self.run_private(case_id, ticket, command)
                self.assertEqual(run.returncode, 0)
                self.assertEqual(run.state, "finished")
                ref = self.ledger.capture_evidence(self.root, "file", str(path))
                validation = self.ledger.validate_report(self.root, case_id, ticket.id, ref.capture,
                    operation=self.fresh_id("operation"), origin=IMPORTED)
                self.assertEqual(validation.check.status, "invalid" if missing else "valid")
                if missing:
                    with self.assertRaises(InvalidRequest):
                        self.finish(case_id, ticket, ref, validation)
                else:
                    book, _ = self.finish(case_id, ticket, ref, validation)
                    self.assertTrue(evaluate(book.get(case_id).qualification).ready)
                    self.assertEqual(validation.origin.kind, "imported_report")

    @requires_execution_capture
    def test_captured_failure_or_source_drift_cannot_be_hidden_by_passing_report(self):
        for script in ("raise SystemExit(7)", "from pathlib import Path; Path('pkg/input.txt').write_text('drift')"):
            with self.subTest(script=script):
                case_id, ticket = self.opened(local=True)
                run = self.run_private(case_id, ticket, self.script(script))
                self.assertTrue(run.returncode != 0 or run.source_binding == "changed")
                ref, validation, _ = self.imported(case_id, ticket)
                self.assertEqual(validation.check.status, "invalid")
                with self.assertRaises(InvalidRequest):
                    self.finish(case_id, ticket, ref, validation)

    @requires_execution_capture
    def test_imported_attempt_cannot_later_be_reused_for_a_contradictory_local_run(self):
        case_id, ticket = self.opened(local=True)
        ref, validation, _ = self.imported(case_id, ticket)
        self.assertEqual(validation.check.status, "valid")
        marker = self.base / "must-not-launch"
        with self.assertRaisesRegex(Conflict, "already has an imported report"):
            self.run_private(case_id, ticket, self.script(
                "from pathlib import Path; Path(" + repr(str(marker)) + ").touch()"))
        self.assertFalse(marker.exists())
        self.assertEqual(load_cases(self.root).get(case_id).executions, ())

    @requires_execution_capture
    def test_concurrent_identical_import_returns_the_winning_publication_not_stale_success(self):
        case_id, ticket = self.opened(local=True)
        ref = self.captured(bytes_of(document(ticket.report_plan, ticket_report_binding(ticket))))
        operation = self.fresh_id("operation")
        original = report_service.transact
        winners = []

        def race(*args, **kwargs):
            # This invocation already prepared a valid external import, but a
            # real failed execution and a second identical import publish first.
            self.run_private(case_id, ticket, self.script("raise SystemExit(7)"))
            with mock.patch.object(report_service, "transact", original):
                winners.append(self.ledger.validate_report(self.root, case_id, ticket.id,
                    ref.capture, operation=operation, origin=IMPORTED))
            return original(*args, **kwargs)

        with mock.patch.object(report_service, "transact", race):
            result = self.ledger.validate_report(self.root, case_id, ticket.id, ref.capture,
                operation=operation, origin=IMPORTED)
        self.assertEqual(result, winners[0])
        self.assertEqual(result.check.status, "invalid")
        self.assertEqual(load_cases(self.root).get(case_id).reports, (result,))

    @requires_execution_capture
    def test_a_run_appearing_after_validation_preparation_is_fenced(self):
        case_id, ticket = self.opened(local=True)
        data = bytes_of(document(ticket.report_plan, ticket_report_binding(ticket)))
        ref = self.captured(data)
        prepared = prepare_validation(ticket, data, capture=ref.capture, origin=IMPORTED)
        self.run_private(case_id, ticket, self.script("pass"))
        with self.assertRaisesRegex(Conflict, "changed during report validation"):
            self.publish(lambda book: record_validation(book, case_id, prepared, ticket=ticket))
        self.assertEqual(load_cases(self.root).get(case_id).reports, ())


class ReportPolicyCapture(unittest.TestCase):
    def source(self, policy):
        return gate("check", evidence={"accept": ["file"], "report": policy}) + profile(("check",))

    def test_authored_contract_freezes_all_report_policy_fields(self):
        before = capture_policy(self.source({}), "commit")
        self.assertEqual(before.gates[0].evidence.report, ReportPolicy())
        self.assertEqual(decode(encode(before)), before)
        for change in ({"no_skips": False}, {"complete_inventory": False}, {"required_rows": ["linux"]}):
            later = capture_policy(self.source(change), "commit")
            self.assertNotEqual(before.gates[0].contract, later.gates[0].contract)
            self.assertNotEqual(before.id, later.id)
        source = gate("check", evidence={"accept": ["file"]}) + profile(("check",))
        historical = capture_policy(source, "commit")
        self.assertIsNone(historical.gates[0].evidence.report)
        encoded = encode(historical)
        def omit_defaults(value):
            if type(value) is dict:
                if value.get("$type") == "EvidencePolicy":
                    value.pop("report", None)
                for child in value.values():
                    omit_defaults(child)
            elif type(value) is list:
                for child in value:
                    omit_defaults(child)
        omit_defaults(encoded)
        self.assertEqual(decode(encoded), historical)

    def test_policy_parser_refuses_unknown_fields_bad_booleans_and_duplicate_rows(self):
        for policy in ({"no_skips": 1}, {"complete_inventory": "true"}, {"required_rows": ["x", "x"]},
                       {"required_rows": [""]}, {"required_rows": "linux"}, {"unknown": True}, None):
            with self.subTest(policy=policy), self.assertRaises(InvalidRequest):
                capture_policy(self.source(policy), "commit")


if __name__ == "__main__":
    unittest.main()
