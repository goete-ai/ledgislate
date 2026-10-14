"""Task 22.02: literal ceiling, population, revision and scope-decision contracts."""

from dataclasses import FrozenInstanceError, replace
import unittest

from test_policy_revisions import created, gate, profile, refreshed
from ledgislate.domain.catalogue import CatalogueError, parse_catalogue, replace_definition
from ledgislate.domain.codec import decode, encode
from ledgislate.domain.contracts import Candidate, Qualification, evaluate, reset
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.policy import Narrowing, ScopeDecision
from ledgislate.domain.refresh import freeze_policy
from ledgislate.domain.weight_limits import WeightLimitEntry, WeightLimitReport
from ledgislate.services.authoring import Change, propose_changes, propose_import, validate_catalogue
from ledgislate.services.policy import capture_policy, preview_refresh
from ledgislate.services.profiles import bind_profile, resolve_profile


ABSENT = object()


def source(weight=10, maximum=ABSENT, *, matrix=None, optional=False):
    metadata = {"required": not optional}
    if weight is not None:
        metadata["weight"] = {"duration_ms": weight}
    if matrix is not None:
        metadata["matrix"] = matrix
    ceiling = {} if maximum is ABSENT else {"max_gate_weight_ms": maximum}
    return gate("check", **metadata) + profile(("check",), **ceiling)


class WeightLimitSchema(unittest.TestCase):
    def test_absent_and_explicit_zero_are_distinct(self):
        self.assertIsNone(parse_catalogue(source()).profiles[0].max_gate_weight_ms)
        for maximum in (0, 1, 100000000000000000000):
            with self.subTest(maximum=maximum):
                self.assertEqual(parse_catalogue(source(0, maximum)).profiles[0].max_gate_weight_ms,
                                 maximum)

    def test_ceiling_is_strict_integer_not_null_boolean_fraction_or_object(self):
        for value in (None, False, True, -1, 1.0, "10", [], {}, {"total": 10}):
            with self.subTest(value=value), self.assertRaisesRegex(CatalogueError,
                    "max_gate_weight_ms must be a nonnegative integer"):
                parse_catalogue(source(0, value))
        with self.assertRaises(CatalogueError):
            parse_catalogue(gate("check", max_gate_weight_ms=5))
        with self.assertRaises(CatalogueError):
            parse_catalogue(source(0, 5).replace(b'"max_gate_weight_ms": 5',
                b'"max_gate_weight_ms": 5, "max_gate_weight_ms": 5'))

    def test_localized_edit_keeps_other_profile_limit_and_nonascii_crlf_bytes(self):
        raw = (source(2, 5) + profile(("check",), max_gate_weight_ms=7).replace(
            b"commit", b"publish")).replace(b"\n", b"\r\n") + "\r\n# Fin — τέλος\r\n".encode()
        before = parse_catalogue(raw)
        edited = replace_definition(before, "gate", "check", title="A revised title")
        self.assertEqual([row.max_gate_weight_ms for row in edited.profiles], [5, 7])
        self.assertEqual(edited.source, raw.replace(b"Check check", b"A revised title"))

    def test_snapshot_ceiling_cannot_be_forged_under_an_old_identity(self):
        snapshot = capture_policy(source(5, 10), "commit")
        with self.assertRaisesRegex(InvalidRequest, "identity differs"):
            replace(snapshot, max_gate_weight_ms=11)
        for value in (False, -1, "10"):
            with self.subTest(value=value), self.assertRaises(InvalidRequest):
                replace(snapshot, max_gate_weight_ms=value, id="")


class WeightLimitPopulation(unittest.TestCase):
    def test_below_at_and_above_are_inclusive_and_never_filter(self):
        for duration, expected in ((0, "within_limit"), (9, "within_limit"),
                                   (10, "within_limit"), (11, "exceeded")):
            with self.subTest(duration=duration):
                raw = source(duration, 10)
                resolved = resolve_profile(raw, "commit")
                self.assertEqual(resolved.weight_limit.status, expected)
                self.assertEqual(resolved.weight_limit.scope, "each_required_instance")
                self.assertEqual([g.id for g in resolved.population.instances], ["check"])
                if expected == "exceeded":
                    self.assertEqual(resolved.weight_limit.exceeded, ("check",))
                    with self.assertRaisesRegex(InvalidRequest, "check=11 ms"):
                        capture_policy(raw, "commit")
                    with self.assertRaises(InvalidRequest):
                        bind_profile(resolved, Qualification("q", Candidate("c", "bytes"), "p", ()))
                else:
                    self.assertEqual(capture_policy(raw, "commit").max_gate_weight_ms, 10)

    def test_unknown_is_not_zero_and_empty_permission_does_not_waive_it(self):
        for raw in (source(None, 0), source(None, 100).replace(
                b'"max_gate_weight_ms": 100', b'"max_gate_weight_ms": 100, "allow_empty": true')):
            with self.subTest(raw=raw):
                resolved = resolve_profile(raw, "commit")
                self.assertEqual(resolved.weight_limit.status, "unknown")
                self.assertEqual(resolved.weight_limit.unknown, ("check",))
                self.assertIsNone(resolved.weight_limit.gates[0].duration_ms)
                with self.assertRaisesRegex(InvalidRequest, "unknown: check"):
                    capture_policy(raw, "commit")
        self.assertEqual(capture_policy(source(0, 0), "commit").max_gate_weight_ms, 0)
        self.assertEqual(resolve_profile(source(None), "commit").weight_limit.status, "unlimited")

    def test_limit_is_per_instance_not_sum_and_includes_every_matrix_cell(self):
        raw = (gate("a", weight={"duration_ms": 60}, matrix={"os": ["β", "a"]})
               + gate("b", weight={"duration_ms": 60})
               + profile(("a", "b"), max_gate_weight_ms=60))
        resolved = resolve_profile(raw, "commit")
        self.assertEqual([r.gate_id for r in resolved.weight_limit.gates],
                         ["a[os=a]", "a[os=%CE%B2]", "b"])
        self.assertEqual([r.duration_ms for r in resolved.weight_limit.gates], [60, 60, 60])
        self.assertEqual(resolved.weight_limit.status, "within_limit")
        self.assertEqual(len(capture_policy(raw, "commit").gates), 3)
        bad = resolve_profile(raw.replace(b'"duration_ms": 60', b'"duration_ms": 61', 1), "commit")
        self.assertEqual(bad.weight_limit.exceeded, ("a[os=a]", "a[os=%CE%B2]"))
        self.assertEqual(len(bad.population.instances), 3)

    def test_optional_disabled_and_promoted_dispositions_are_explicit(self):
        definitions = (gate("required", weight={"duration_ms": 5})
                       + gate("optional", required=False, weight={"duration_ms": 1000})
                       + gate("unknown", required=False))
        raw = definitions + profile(("required", "optional", "unknown"),
            requirements={"unknown": "disabled"}, max_gate_weight_ms=5)
        snapshot = capture_policy(raw, "commit")
        self.assertEqual([g.instance_id for g in snapshot.gates], ["optional", "required"])
        self.assertEqual([g.id for g in snapshot.population.instances],
                         ["optional", "required", "unknown"])
        self.assertEqual([r.gate_id for r in resolve_profile(raw, "commit").weight_limit.gates],
                         ["required"])
        promoted = definitions + profile(("required", "optional", "unknown"),
            requirements={"unknown": "required", "optional": "required"}, max_gate_weight_ms=5)
        report = resolve_profile(promoted, "commit").weight_limit
        self.assertEqual((report.exceeded, report.unknown), (("optional",), ("unknown",)))
        with self.assertRaisesRegex(InvalidRequest, "exceeded: optional=1000 ms; unknown: unknown"):
            capture_policy(promoted, "commit")

    def test_empty_weight_population_does_not_change_empty_readiness(self):
        for allow in (False, True):
            raw = profile((), max_gate_weight_ms=0, allow_empty=allow)
            self.assertEqual(resolve_profile(raw, "commit").weight_limit.status, "within_limit")
            value = created(raw, rows=())
            self.assertEqual(evaluate(value).ready, allow)

    def test_sparse_runtime_is_not_the_population_used_to_check_a_snapshot(self):
        snapshot = capture_policy(source(10), "commit")
        unsupported = replace(snapshot, max_gate_weight_ms=9, id="")
        value = Qualification("q", Candidate("c", "bytes"), "p", ())
        with self.assertRaisesRegex(InvalidRequest, "check=10 ms"):
            freeze_policy(value, unsupported)


class WeightLimitRevisions(unittest.TestCase):
    def test_ceiling_is_semantic_but_does_not_change_contract_results_or_readiness(self):
        before = created(source(10), rows=("check",))
        after = refreshed(before, source(10, 10))
        self.assertNotEqual(before.policy_id, after.policy_id)
        self.assertEqual(before.policy.contracts, after.policy.contracts)
        self.assertEqual(before.gates, after.gates)
        self.assertEqual(before.results, after.results)
        self.assertTrue(evaluate(after).ready)
        event = after.policy_events[-1]
        self.assertEqual(event.change.weight_limit_change, (None, 10))
        self.assertEqual(event.change.weight_limit.status, "within_limit")
        self.assertEqual(event.recertify, ())
        self.assertEqual(event.retained, (("check", "result:check"),))
        self.assertEqual(decode(encode(after)), after)
        self.assertFalse(evaluate(reset(after, ("check",), reason="ordinary reset",
                                        expected_revision=after.revision)).ready)

    def test_weight_growth_is_previewable_but_refused_even_without_membership_change(self):
        before = created(source(10, 10), rows=("check",))
        change = preview_refresh(before, source(11, 10))
        self.assertEqual(change.kind, "presentation")
        self.assertEqual(change.weight_limit.exceeded, ("check",))
        self.assertEqual(change.removed, ())
        self.assertEqual(change.narrowings, ())
        with self.assertRaisesRegex(InvalidRequest, "check=11 ms"):
            refreshed(before, source(11, 10))
        self.assertTrue(evaluate(before).ready)
        self.assertEqual(before.policy_events, ())

    def test_explicit_weight_selection_requires_exact_scope_decision_on_refresh(self):
        defs = gate("cheap", weight={"duration_ms": 5}) + gate("costly", weight={"duration_ms": 50})
        before = created(defs + profile(("cheap", "costly")), rows=("cheap", "costly"))
        target = defs + profile(("cheap",), max_gate_weight_ms=5)
        change = preview_refresh(before, target)
        self.assertEqual(change.removed, (("costly", "required"),))
        self.assertEqual(change.narrowings, (Narrowing("gate_removed", "costly"),))
        with self.assertRaisesRegex(Conflict, "undecided: gate_removed costly"):
            refreshed(before, target)
        decision = ScopeDecision("Move costly work to the full profile", change.narrowings)
        after = refreshed(before, target, decision=decision)
        self.assertEqual([g.id for g in after.gates], ["cheap"])
        self.assertEqual(before.results, after.results)
        self.assertEqual(after.policy_events[-1].scope_decision, decision)
        self.assertEqual(after.policy_events[-1].change.weight_limit.status, "within_limit")
        self.assertEqual(after.policy_events[-1].previous, before.policy)
        self.assertEqual(decode(encode(after)), after)

    def test_matrix_removal_decision_names_each_exact_required_instance(self):
        raw = source(10, matrix={"os": ["linux", "windows"]})
        before = created(raw, rows=("check[os=linux]", "check[os=windows]"))
        target = profile((), max_gate_weight_ms=0, allow_empty=True)
        change = preview_refresh(before, target)
        self.assertEqual(change.narrowings, (
            Narrowing("empty_profile_allowed", "commit"),
            Narrowing("gate_removed", "check[os=linux]"),
            Narrowing("gate_removed", "check[os=windows]")))
        with self.assertRaises(Conflict):
            refreshed(before, target, decision=ScopeDecision("incomplete", change.narrowings[:2]))
        after = refreshed(before, target, decision=ScopeDecision("explicitly remove both", change.narrowings))
        self.assertEqual(after.policy.gates, ())
        self.assertEqual(after.results, before.results)

    def test_relaxing_or_removing_ceiling_needs_a_receipted_decision(self):
        before = created(source(10, 10), rows=("check",))
        for target, maximum in ((source(10, 20), 20), (source(10), None)):
            with self.subTest(maximum=maximum):
                change = preview_refresh(before, target)
                self.assertEqual(change.weight_limit_change, (10, maximum))
                self.assertEqual(change.narrowings, (Narrowing("weight_limit_relaxed", "commit"),))
                with self.assertRaises(Conflict):
                    refreshed(before, target)
                after = refreshed(before, target, decision=ScopeDecision("accept cost scope", change.narrowings))
                self.assertEqual(after.policy.max_gate_weight_ms, maximum)
                self.assertEqual(after.results, before.results)
                self.assertTrue(evaluate(after).ready)

    def test_scope_decision_cannot_authorize_unknown_or_excessive_target_weights(self):
        before = created(source(10, 10), rows=("check",))
        decision = ScopeDecision("raise ceiling", (Narrowing("weight_limit_relaxed", "commit"),))
        for target in (source(None, 20), source(21, 20)):
            with self.subTest(target=target), self.assertRaises(InvalidRequest):
                refreshed(before, target, decision=decision)

    def test_legacy_snapshot_without_new_fields_decodes_with_original_identity(self):
        value = created(source(), rows=("check",))
        data = encode(value.policy)
        del data["max_gate_weight_ms"]
        recovered = decode(data)
        self.assertEqual(recovered, value.policy)
        self.assertEqual(recovered.id, value.policy_id)
        self.assertIsNone(recovered.max_gate_weight_ms)

    def test_report_validation_and_roundtrip_do_not_trust_claimed_status(self):
        entry = WeightLimitEntry("check", 11, "authored", "authored_fallback")
        report = WeightLimitReport("commit", 10, (entry,))
        self.assertEqual(decode(encode(report)), report)
        with self.assertRaises(FrozenInstanceError):
            report.status = "within_limit"
        with self.assertRaises(InvalidRequest):
            replace(report, status="within_limit")
        with self.assertRaises(InvalidRequest):
            replace(report, gates=(entry, entry))
        with self.assertRaises(InvalidRequest):
            replace(entry, source="unknown")


class WeightLimitAuthoring(unittest.TestCase):
    def test_authoring_refuses_overweight_or_unknown_without_touching_source(self):
        raw = source(10, 10)
        for metadata in ({"id": "check", "weight": {"duration_ms": 11}}, {"id": "check"}):
            with self.subTest(metadata=metadata), self.assertRaises(InvalidRequest):
                propose_changes(raw, (Change("edit", "gate", "check", metadata=metadata),))
        self.assertEqual(parse_catalogue(raw).gates[0].weight.duration_ms, 10)
        self.assertEqual(parse_catalogue(raw).profiles[0].gates, ("check",))

    def test_explicit_repair_from_overweight_source_keeps_removal_preview(self):
        defs = gate("cheap", weight={"duration_ms": 5}) + gate("costly", weight={"duration_ms": 50})
        raw = defs + profile(("cheap", "costly"), max_gate_weight_ms=5)
        with self.assertRaises(InvalidRequest):
            validate_catalogue(parse_catalogue(raw))
        proposal = propose_changes(raw, (Change("edit", "profile", "commit", metadata={
            "id": "commit", "action": "git.commit", "gates": ["cheap"], "max_gate_weight_ms": 5}),))
        self.assertEqual(proposal.preview[0].change.removed, (("costly", "required"),))
        self.assertEqual(proposal.preview[0].change.narrowings, (Narrowing("gate_removed", "costly"),))
        self.assertEqual(proposal.after.gates, parse_catalogue(raw).gates)
        self.assertEqual(proposal.before.source, raw)

    def test_final_batch_is_checked_not_invalid_intermediate_states(self):
        raw = source(10, 10)
        proposal = propose_changes(raw, (
            Change("edit", "gate", "check", metadata={"id": "check", "weight": {"duration_ms": 20}}),
            Change("edit", "profile", "commit", metadata={"id": "commit", "action": "git.commit",
                "gates": ["check"], "max_gate_weight_ms": 20})))
        self.assertEqual(proposal.preview[0].change.weight_limit.status, "within_limit")
        self.assertEqual(proposal.preview[0].change.narrowings, (Narrowing("weight_limit_relaxed", "commit"),))

    def test_imported_limited_profile_is_validated_as_authored_policy(self):
        for duration in (None, 6):
            with self.subTest(duration=duration), self.assertRaises(InvalidRequest):
                propose_import(gate("check", **({"weight": {"duration_ms": duration}}
                    if duration is not None else {})), profile(("check",), max_gate_weight_ms=5),
                    (("profile", "commit"),))


if __name__ == "__main__":
    unittest.main()
