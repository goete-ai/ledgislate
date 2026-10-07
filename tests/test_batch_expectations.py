"""Granular batch preconditions over exact snapshots and independent gate state.

Process races and durable retry receipts live in the batch concurrency tests.
These checks exercise the shared parser/domain validator and the supported API
where snapshots, caller-owned dictionaries and sequential operations meet.
"""

from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from ledgislate.domain.candidates import (CapturedCandidate, Inventory, InventoryEntry,
                                          Provenance)
from ledgislate.domain.cases import refresh_candidate
from ledgislate.domain.codec import decode, encode
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import new_id
from ledgislate.domain.results import select_result
from ledgislate.domain.revisions import (candidate_epoch, consumed_closure, gate_revisions,
                                         policy_epoch, population_revision)
from ledgislate.domain.satisfaction import (Decision, PredicateFact, decide, record_predicate,
                                           revoke)
from ledgislate.domain.tickets import attempt_event, issue_ticket
from ledgislate.domain.withdrawal import withdraw_results
from ledgislate.services.batches import change_for, parse_request, to_json
from ledgislate.services.expectations import (expected_fields, expected_json, parse_expected,
                                              validate_expected)
from ledgislate.services.policy import propose_refresh
from test_cli_recording import RecordingFixture
from test_policy_revisions import gate, profile
from test_qualification_readiness import CASE, INPUTS, Runner, book
from test_qualification_tickets import tid

SOURCE = gate("unit") + gate("other") + profile(("unit", "other"))


def reset_op(*gates):
    return {"op": "reset", "qualification": str(CASE), "gates": list(gates),
            "reason": "requalify inspected gates"}


def record_op(name):
    return {"op": "record", "qualification": str(CASE), "gate": name, "outcome": "failed"}


def request(value, *operations, fields=None, targets=("unit",), request_id="fields"):
    case = value.get(CASE)
    return parse_request(json.dumps({
        "schema": 1, "request_id": request_id,
        "expected": {str(CASE): expected_fields(case, targets) if fields is None else fields},
        "operations": list(operations) or [reset_op(*targets)],
    }).encode("utf-8"))


def with_qualification(value, qualification):
    return replace(value, cases=(replace(value.get(CASE), qualification=qualification),))


class Parsing(unittest.TestCase):
    def setUp(self):
        self.value = book(SOURCE, ("unit", "other"))
        self.fields = expected_fields(self.value.get(CASE), ("unit",))

    def test_round_trip_and_integer_compatibility(self):
        parsed = request(self.value, fields=self.fields)
        self.assertEqual(to_json(parsed)["expected"], {str(CASE): self.fields})
        self.assertEqual(expected_json(dict(parsed.expected)[str(CASE)]), self.fields)
        conservative = request(self.value, fields=0)
        self.assertEqual(to_json(conservative)["expected"], {str(CASE): 0})
        changed = change_for(conservative, [])(self.value)
        self.assertEqual(next(g.epoch for g in changed.get(CASE).qualification.gates
                              if g.id == "unit"), 1)
        both = {**self.fields, "revision": 0}
        self.assertEqual(to_json(request(self.value, fields=both))["expected"][str(CASE)], both)

    def test_required_fields_and_closed_nested_schema(self):
        variants = []
        for missing in self.fields:
            changed = deepcopy(self.fields)
            del changed[missing]
            variants.append((f"missing {missing}", changed))
        variants.append(("unknown expected field", {**self.fields, "ignore_conflicts": True}))
        for missing in ("epoch", "revision"):
            changed = deepcopy(self.fields)
            del changed["gates"]["unit"][missing]
            variants.append((f"missing gate {missing}", changed))
        changed = deepcopy(self.fields)
        changed["gates"]["unit"]["selected"] = None
        variants.append(("unknown gate field", changed))
        for label, fields in variants:
            with self.subTest(case=label), self.assertRaises(InvalidRequest):
                request(self.value, fields=fields)

    def test_malformed_granular_values_are_not_wildcards(self):
        variants = [("expected scalar", value) for value in (True, False, -1, 1.5, "0", [])]
        for field in ("candidate_epoch", "policy_epoch", "revision"):
            for invalid in (True, False, -1, 0.5, "0", None):
                variants.append((f"{field}={invalid!r}", {**self.fields, field: invalid}))
        for field in ("candidate_id", "policy_revision"):
            for invalid in ("", " ", 0, None, "\ud800"):
                variants.append((f"invalid {field}", {**self.fields, field: invalid}))
        for invalid in ({}, [], None, {"unit": None}, {"unit": 0}):
            variants.append(("invalid gates", {**self.fields, "gates": invalid}))
        for invalid in (True, -1, "0", None):
            changed = deepcopy(self.fields)
            changed["gates"]["unit"]["epoch"] = invalid
            variants.append(("invalid gate epoch", changed))
        for invalid in ("", "sha256:" + "0" * 63, "sha1:" + "0" * 40, "*", None):
            variants.append(("invalid population token",
                             {**self.fields, "population_revision": invalid}))
            changed = deepcopy(self.fields)
            changed["gates"]["unit"]["revision"] = invalid
            variants.append(("invalid gate token", changed))
        for label, fields in variants:
            with self.subTest(case=label), self.assertRaises(InvalidRequest):
                # None is not passed through the request helper's optional default.
                parse_expected(fields, "expected[qualification]")

    def test_parsed_fields_and_exports_do_not_alias_input(self):
        parsed = request(self.value, fields=self.fields)
        original = to_json(parsed)
        self.fields["gates"]["unit"]["epoch"] = 50
        self.fields["gates"].clear()
        exported = to_json(parsed)
        exported["expected"][str(CASE)]["gates"]["unit"]["revision"] = "forged"
        exported["operations"][0]["gates"].append("other")
        self.assertEqual(to_json(parsed), original)


class ReadSets(unittest.TestCase):
    def test_missing_target_and_unknown_binding_refuse_before_any_effect(self):
        value = book(SOURCE, ("unit", "other"))
        fields = expected_fields(value.get(CASE), ("other",))
        effects = []
        with self.assertRaisesRegex(InvalidRequest, "missing unit"):
            change_for(request(value, reset_op("unit"), fields=fields), effects)(value)
        self.assertEqual(effects, [])
        fields = expected_fields(value.get(CASE), ("unit",))
        fields["gates"]["ghost"] = dict(fields["gates"]["unit"])
        with self.assertRaisesRegex(InvalidRequest, "unknown gate ghost"):
            change_for(request(value, fields=fields), [])(value)

    def test_consumes_closure_and_missing_prerequisites(self):
        source = (gate("base") + gate("mid", consumes=["base"])
                  + gate("ready") + gate("order")
                  + gate("leaf", consumes=["mid"], requires=["ready"], after=["order"])
                  + profile(("base", "mid", "ready", "order", "leaf")))
        run = Runner(book(source, ("base", "mid", "ready", "order", "leaf")))
        run.pass_("base").pass_("mid")
        case = run.value.get(CASE)
        self.assertEqual(consumed_closure(case, ("leaf", "leaf")), ("base", "leaf", "mid"))
        fields = expected_fields(case, ("leaf",))
        self.assertEqual(set(fields["gates"]), {"base", "mid", "leaf"})
        for omitted in ("base", "mid", "leaf"):
            missing = deepcopy(fields)
            del missing["gates"][omitted]
            with self.subTest(omitted=omitted), self.assertRaisesRegex(
                    InvalidRequest, f"missing {omitted}"):
                change_for(request(run.value, record_op("leaf"), fields=missing), [])(run.value)
        # The synthetic record ticket binds exactly the consumed result inspected.
        applied = change_for(request(run.value, record_op("leaf"), fields=fields), [])(run.value)
        result = applied.get(CASE).qualification.results[-1]
        self.assertEqual([(s.gate_id, s.result_id) for s in result.consumed],
                         [("mid", "mid-2")])
        run.pass_("base")
        with self.assertRaisesRegex(Conflict, "gate base revision changed"):
            change_for(request(run.value, record_op("leaf"), fields=fields), [])(run.value)

    def test_finish_binds_the_stored_tickets_gate(self):
        value = book(SOURCE, ("unit", "other"))
        value, ticket = issue_ticket(value, CASE, "unit", ticket_id=tid(1), request="run")
        operation = {"op": "finish", "qualification": str(CASE), "ticket": str(ticket.id),
                     "outcome": "failed"}
        with self.assertRaisesRegex(InvalidRequest, "missing unit"):
            change_for(request(value, operation, targets=("other",)), [])(value)
        applied = change_for(request(value, operation), [])(value)
        self.assertEqual(applied.get(CASE).qualification.results[-1].gate_id, "unit")

    def test_matrix_ids_are_exact_and_definitions_are_not_expanded(self):
        source = gate("unit", matrix={"os": ["linux", "mac"]}) + profile(("unit",))
        members = ("unit[os=linux]", "unit[os=mac]")
        value = book(source, members)
        self.assertEqual(consumed_closure(value.get(CASE), members), members)
        effects = []
        applied = change_for(request(value, reset_op(members[0]), targets=(members[0],)),
                             effects)(value)
        self.assertEqual(effects[0].facts, ((members[0], "0->1"),))
        self.assertEqual({g.id: g.epoch for g in applied.get(CASE).qualification.gates},
                         {members[0]: 1, members[1]: 0})
        fields = expected_fields(value.get(CASE), members)
        with self.assertRaisesRegex(InvalidRequest, "unknown exact gate unit"):
            change_for(request(value, reset_op("unit"), fields=fields), [])(value)
        for selector in ("all", "unit*", "unit[os=*]", "unit[linux]"):
            with self.subTest(selector=selector), self.assertRaises(InvalidRequest):
                request(value, reset_op(selector), fields=fields)

    def test_missing_consumed_runtime_row_cannot_be_silently_omitted(self):
        source = gate("base") + gate("leaf", consumes=["base"]) + profile(("base", "leaf"))
        case = book(source, ("leaf",)).get(CASE)
        with self.assertRaisesRegex(InvalidRequest, "unknown gate.*base"):
            expected_fields(case, ("leaf",))


class EpochsAndPopulation(unittest.TestCase):
    def test_candidate_refresh_and_content_revert_keep_distinct_epochs(self):
        def captured(number, byte):
            return CapturedCandidate(
                new_id("candidate", number.to_bytes(16, "big")), "fileset",
                Inventory((InventoryEntry(b"source", "file", identity="sha256:" + byte * 64),),
                          True), Provenance("fixture", "1", "immutable"))

        first = captured(1, "a")
        value = book(SOURCE, ("unit", "other"))
        case = value.get(CASE)
        value = replace(value, cases=(replace(case, candidates=(first,),
                                             qualification=replace(case.qualification,
                                                                   candidate=first.admitted())),))
        fields = expected_fields(value.get(CASE), ("unit",))
        self.assertEqual(candidate_epoch(value.get(CASE)), 1)
        for candidate in (captured(2, "b"), captured(3, "a")):
            q = value.get(CASE).qualification
            value = refresh_candidate(value, CASE, candidate,
                                      tuple((g.id, g.projection) for g in q.gates),
                                      expected_revision=q.revision)
            with self.assertRaisesRegex(Conflict, "candidate_id changed"):
                change_for(request(value, fields=fields), [])(value)
        current = value.get(CASE)
        self.assertEqual(current.qualification.candidate.content_id, str(first.content_id))
        self.assertEqual(candidate_epoch(current), 3)
        # Even if a caller supplies today's ID, the explicitly stale epoch is checked.
        stale_epoch = {**fields, "candidate_id": current.qualification.candidate.id}
        with self.assertRaisesRegex(Conflict, "candidate_epoch changed"):
            change_for(request(value, fields=stale_epoch), [])(value)
        q = current.qualification
        unchanged = refresh_candidate(value, CASE, captured(4, "a"),
                                      tuple((g.id, g.projection) for g in q.gates),
                                      expected_revision=q.revision)
        self.assertIs(unchanged, value)
        self.assertEqual(candidate_epoch(unchanged.get(CASE)), 3)

    def test_policy_a_b_a_cannot_reuse_earlier_preconditions(self):
        value = book(SOURCE, ("unit", "other"))
        before = value.get(CASE)
        fields = expected_fields(before, ("unit",))
        changed = gate("unit", text="Run additional assertions.") + gate("other") + profile(
            ("unit", "other"))
        for source in (changed, SOURCE):
            q = value.get(CASE).qualification
            value = with_qualification(value, propose_refresh(
                q, source, reason="policy review", expected_revision=q.revision,
                expected_policy_id=q.policy_id))
        current = value.get(CASE)
        self.assertEqual(current.qualification.policy_id, before.qualification.policy_id)
        self.assertEqual(policy_epoch(current), 2)
        self.assertNotEqual(population_revision(current), population_revision(before))
        with self.assertRaisesRegex(Conflict, "policy_epoch changed"):
            change_for(request(value, fields=fields), [])(value)

    def test_population_token_covers_missing_disabled_and_runtime_members(self):
        source = (gate("unit") + gate("other")
                  + gate("parked", required=False, matrix={"os": ["linux"]})
                  + profile(("unit", "other", "parked"), requirements={"parked": "disabled"}))
        sparse = book(source, ("unit",)).get(CASE)
        full = book(source, ("unit", "other")).get(CASE)
        self.assertEqual(sparse.qualification.population, full.qualification.population)
        self.assertEqual(sparse.qualification.policy_id, full.qualification.policy_id)
        self.assertNotEqual(population_revision(sparse), population_revision(full))
        changed = source.replace(b'"os": ["linux"]', b'"os": ["linux", "mac"]')
        expanded_disabled = book(changed, ("unit",)).get(CASE)
        self.assertEqual([g.id for g in expanded_disabled.qualification.gates], ["unit"])
        self.assertEqual(len(expanded_disabled.qualification.population.instances), 4)
        self.assertNotEqual(population_revision(sparse), population_revision(expanded_disabled))
        fields = expected_fields(full, ("unit",))
        fields["population_revision"] = population_revision(sparse)
        with self.assertRaisesRegex(Conflict, "population_revision changed"):
            validate_expected(full, parse_expected(fields, "expected"), ("unit",))

    def test_all_matrix_population_change_is_detected_before_reset(self):
        source = gate("unit", matrix={"os": ["linux", "mac"]}) + profile(("unit",))
        members = ("unit[os=linux]", "unit[os=mac]")
        value = book(source, members)
        fields = expected_fields(value.get(CASE), members)
        q = value.get(CASE).qualification
        expanded = source.replace(b'"linux", "mac"', b'"linux", "mac", "windows"')
        value = with_qualification(value, propose_refresh(
            q, expanded, reason="new platform", expected_revision=q.revision,
            expected_policy_id=q.policy_id))
        effects = []
        with self.assertRaises(Conflict):
            change_for(request(value, reset_op(*members), fields=fields), effects)(value)
        self.assertEqual(effects, [])
        self.assertTrue(all(g.epoch == 0 for g in value.get(CASE).qualification.gates))
        self.assertIn("unit[os=windows]", {
            g.id for g in value.get(CASE).qualification.population.instances})


class GateTokens(unittest.TestCase):
    def test_preexisting_selection_a_b_a_invalidates_the_captured_gate(self):
        run = Runner(book(SOURCE, ("unit", "other")))
        run.pass_("unit").pass_("other").pass_("unit")
        value = run.value
        q = value.get(CASE).qualification
        value = select_result(value, CASE, "unit", "unit-1", expected_revision=q.revision)
        before = value.get(CASE)
        fields = expected_fields(before, ("unit",))
        tokens = gate_revisions(before)
        for result_id in ("unit-3", "unit-1"):
            q = value.get(CASE).qualification
            value = select_result(value, CASE, "unit", result_id, expected_revision=q.revision)
        current = value.get(CASE)
        # Both passes predate the snapshot: no appended history can accidentally
        # hide a missing selection transition counter in this A -> B -> A case.
        self.assertEqual(current.qualification.results, before.qualification.results)
        self.assertEqual(current.evidence, before.evidence)
        self.assertEqual(current.qualification.candidate, before.qualification.candidate)
        self.assertEqual(current.qualification.policy, before.qualification.policy)
        self.assertEqual(population_revision(current), population_revision(before))
        self.assertEqual([(g.id, g.epoch, g.selected) for g in current.qualification.gates],
                         [(g.id, g.epoch, g.selected) for g in before.qualification.gates])
        after_tokens = gate_revisions(current)
        self.assertNotEqual(after_tokens["unit"], tokens["unit"],
                            "reselecting the original pass must not restore its old token")
        self.assertEqual(after_tokens["other"], tokens["other"])
        with self.assertRaisesRegex(Conflict, "gate unit revision changed"):
            change_for(request(value, fields=fields), [])(value)
        # Selecting the already selected pass is a true no-op, not a new epoch.
        unchanged = select_result(value, CASE, "unit", "unit-1",
                                  expected_revision=current.qualification.revision)
        self.assertIs(unchanged, value)
        self.assertEqual(gate_revisions(unchanged.get(CASE)), after_tokens)

    def test_selection_revision_codec_defaults_and_round_trips(self):
        run = Runner(book(SOURCE, ("unit", "other"))).pass_("unit").pass_("unit")
        q = run.value.get(CASE).qualification
        selected = select_result(run.value, CASE, "unit", "unit-1", expected_revision=q.revision)
        row = next(g for g in selected.get(CASE).qualification.gates if g.id == "unit")
        legacy = encode(row)
        legacy.pop("selection_revision", None)
        decoded = decode(legacy)
        self.assertEqual(getattr(decoded, "selection_revision", None), 0,
                         "stored gates predating the field need a zero selection revision")
        self.assertGreater(getattr(row, "selection_revision", 0), 0)
        restored = decode(encode(row))
        self.assertEqual(restored, row)
        self.assertEqual(restored.selection_revision, row.selection_revision)
        for invalid in (-1, True, "1", None):
            with self.subTest(invalid=invalid), self.assertRaises(InvalidRequest):
                decode({**legacy, "selection_revision": invalid})

    def test_own_results_change_tokens_without_cross_gate_coupling_or_selection_aba(self):
        run = Runner(book(SOURCE, ("unit", "other"))).pass_("unit").pass_("other")
        first = gate_revisions(run.value.get(CASE))
        run.pass_("unit")
        second = gate_revisions(run.value.get(CASE))
        self.assertNotEqual(first["unit"], second["unit"])
        self.assertEqual(first["other"], second["other"])
        q = run.value.get(CASE).qualification
        restored = select_result(run.value, CASE, "unit", "unit-1", expected_revision=q.revision)
        third = gate_revisions(restored.get(CASE))
        self.assertNotEqual(third["unit"], second["unit"])
        self.assertNotEqual(third["unit"], first["unit"])  # Own result history still advanced.
        self.assertEqual(third["other"], first["other"])
        # Returned token dictionaries cannot mutate subsequent reports.
        first["other"] = "forged"
        self.assertEqual(gate_revisions(restored.get(CASE))["other"], third["other"])

    def test_decisions_revocations_and_predicates_fence_their_gate(self):
        source = (gate("unit", satisfaction=["waiver", "not_applicable"])
                  + gate("other") + profile(("unit", "other")))
        value = book(source, ("unit", "other"))
        original = value.get(CASE)
        old = gate_revisions(original)
        q = original.qualification
        value = decide(value, CASE, Decision("waive-unit", "waiver", "unit", 0, q.policy_id,
                                              "temporary exception", "reviewer"))
        decided = gate_revisions(value.get(CASE))
        self.assertEqual(value.get(CASE).qualification.revision, q.revision)
        self.assertNotEqual(decided["unit"], old["unit"])
        self.assertEqual(decided["other"], old["other"])
        value = revoke(value, CASE, "waive-unit", "exception ended")
        revoked = gate_revisions(value.get(CASE))
        self.assertNotEqual(revoked["unit"], decided["unit"])
        self.assertEqual(revoked["other"], old["other"])
        value = record_predicate(value, CASE, PredicateFact("unit", "applicable", 0,
                                                            INPUTS, False))
        evaluated = gate_revisions(value.get(CASE))
        self.assertNotEqual(evaluated["unit"], revoked["unit"])
        self.assertEqual(evaluated["other"], old["other"])
        fields = expected_fields(original, ("unit",))
        with self.assertRaisesRegex(Conflict, "gate unit revision changed"):
            change_for(request(value, fields=fields), [])(value)

    def test_result_withdrawal_and_unavailability_change_only_own_token(self):
        run = Runner(book(SOURCE, ("unit", "other"))).pass_("unit").pass_("other")
        case = run.value.get(CASE)
        initial = gate_revisions(case)
        q = case.qualification
        for replacement in (withdraw_results(q, ("unit-1",), expected_revision=q.revision),
                            replace(q, unavailable=("unit-1",))):
            current = gate_revisions(replace(case, qualification=replacement))
            self.assertNotEqual(current["unit"], initial["unit"])
            self.assertEqual(current["other"], initial["other"])

    def test_attempt_events_and_global_revision_do_not_change_gate_tokens(self):
        value = book(SOURCE, ("unit", "other"))
        original = value.get(CASE)
        tokens = gate_revisions(original)
        value, ticket = issue_ticket(value, CASE, "unit", ticket_id=tid(1), request="pending")
        value = attempt_event(value, CASE, ticket.id, "cancelled", "runner was not needed")
        self.assertEqual(gate_revisions(value.get(CASE)), tokens)
        q = value.get(CASE).qualification
        self.assertEqual(gate_revisions(replace(value.get(CASE), qualification=replace(
            q, revision=q.revision + 1))), tokens)
        fields = expected_fields(original, ("unit",))
        applied = change_for(request(value, fields=fields), [])(value)
        self.assertEqual(next(g.epoch for g in applied.get(CASE).qualification.gates
                              if g.id == "unit"), 1)


class PublicSnapshots(RecordingFixture):
    def snapshot(self):
        return api.Ledger.open(str(self.state)).qualification(self.case).snapshot()

    def remove_unit_from_population(self):
        catalogue = self.base / "without-unit.md"
        source = (self.state / "GATES.md").read_text(encoding="utf-8")
        self.assertIn('"test/unit",', source)
        catalogue.write_text(source.replace('"test/unit",', "", 1), encoding="utf-8")
        preview = self.cli("policy", "refresh", "--qualification", self.case,
                           "--catalogue", str(catalogue), "--reason", "remove unit obligation",
                           "--dry-run")["result"]
        accepted = tuple(value for narrowing in preview["change"]["narrowings"]
                         for value in ("--accept-narrowing", narrowing))
        self.cli("policy", "refresh", "--qualification", self.case,
                 "--catalogue", str(catalogue), "--reason", "remove unit obligation",
                 "--expect-revision", str(preview["expected_revision"]),
                 "--expect-policy", preview["expected_policy"],
                 "--request-id", "remove-unit-population", *accepted)
        self.assertNotIn("test/unit", {gate.id for gate in self.snapshot().gates})

    def test_removed_population_target_conflicts_with_captured_expectations(self):
        ledger = api.Ledger.open(str(self.state))
        before = ledger.qualification(self.case).snapshot()
        names = tuple(gate.id for gate in before.gates)
        self.assertIn("test/unit", names)
        requests = []
        for mode, expected in (("granular", before.expected(names)),
                               ("whole-revision", before.revision)):
            batch = ledger.batch(request_id=f"captured-all-{mode}",
                                 expected={self.case: expected})
            batch.reset(qualification=self.case, gates=names,
                        reason="reset the exact inspected population")
            requests.append((mode, batch))
        self.remove_unit_from_population()
        root_before = (self.state / "root.json").read_bytes()
        transactions_before = sorted(path.name for path in (self.state / "transactions").iterdir())
        current = self.snapshot()
        for mode, batch in requests:
            for operation in ("preview", "apply"):
                with self.subTest(mode=mode, operation=operation):
                    # This was a valid all-population request when captured.
                    # Report its changed binding before treating a removed
                    # target as a caller typo in the current population.
                    with self.assertRaises(api.Conflict):
                        getattr(batch, operation)()
                    self.assertEqual((self.state / "root.json").read_bytes(), root_before)
                    self.assertEqual(sorted(path.name for path in
                                            (self.state / "transactions").iterdir()),
                                     transactions_before)
                    self.assertEqual(self.snapshot(), current)

    def test_current_population_unknown_target_remains_invalid_without_publication(self):
        self.remove_unit_from_population()
        ledger = api.Ledger.open(str(self.state))
        current = ledger.qualification(self.case).snapshot()
        names = tuple(gate.id for gate in current.gates)
        root_before = (self.state / "root.json").read_bytes()
        transactions_before = sorted(path.name for path in (self.state / "transactions").iterdir())
        for mode, expected in (("granular", current.expected(names)),
                               ("whole-revision", current.revision)):
            batch = ledger.batch(request_id=f"current-unknown-{mode}",
                                 expected={self.case: expected})
            batch.reset(qualification=self.case, gates=("test/unit",),
                        reason="this target is absent from the inspected population")
            for operation in ("preview", "apply"):
                with self.subTest(mode=mode, operation=operation):
                    with self.assertRaisesRegex(InvalidRequest, "unknown exact gate test/unit"):
                        getattr(batch, operation)()
                    self.assertEqual((self.state / "root.json").read_bytes(), root_before)
                    self.assertEqual(sorted(path.name for path in
                                            (self.state / "transactions").iterdir()),
                                     transactions_before)
                    self.assertEqual(self.snapshot(), current)

    def test_receipt_bindings_are_frozen_detached_and_replayed_from_durable_facts(self):
        ledger = api.Ledger.open(str(self.state))
        snapshot = ledger.qualification(self.case).snapshot()
        batch = ledger.batch(request_id="detached-receipt-bindings",
                             expected={self.case: snapshot.expected(("test/unit",))})
        batch.record(qualification=self.case, gate="test/unit", outcome="failed")
        first = batch.apply()
        self.assertEqual(first.state, "published")
        self.assertEqual(len(first.bindings), 1)
        original_bindings, original_effects = deepcopy(first.bindings), deepcopy(first.effects)
        binding = first.bindings[0]
        self.assertEqual(binding.qualification, self.case)
        self.assertEqual(len(binding.gates), 1)
        gate_binding = binding.gates[0]
        self.assertEqual(gate_binding.gate, "test/unit")
        with self.assertRaises(FrozenInstanceError):
            binding.candidate_id = "forged"
        with self.assertRaises(FrozenInstanceError):
            gate_binding.epoch = 999
        # A client bypassing frozen dataclasses still holds only its detached
        # report. Neither the stored receipt nor another report can be changed.
        object.__setattr__(binding, "candidate_id", "forged")
        object.__setattr__(gate_binding, "epoch", 999)
        object.__setattr__(first.effects[0], "facts", (("outcome", "forged"),))
        replayed = batch.apply()
        self.assertEqual((replayed.state, replayed.generation, replayed.sequence,
                          replayed.fingerprint),
                         ("replayed", first.generation, first.sequence, first.fingerprint))
        self.assertEqual(replayed.bindings, original_bindings)
        self.assertEqual(replayed.effects, original_effects)
        self.assertIsNot(replayed.bindings[0], binding)
        self.assertIsNot(replayed.bindings[0].gates[0], gate_binding)
        self.assertIsNot(replayed.effects[0], first.effects[0])
        object.__setattr__(replayed.bindings[0].gates[0], "revision", "forged-again")
        another = batch.apply()
        self.assertEqual(another.bindings, original_bindings)
        self.assertEqual(another.effects, original_effects)
        self.assertIsNot(another.bindings[0].gates[0], replayed.bindings[0].gates[0])
        self.assertEqual(len(self.snapshot().results), 1)

    def test_cli_status_tokens_and_granular_resolution_match_snapshot_and_apply(self):
        snapshot = self.snapshot()
        names = tuple(g.id for g in snapshot.gates)
        expected = snapshot.expected(names)
        status = self.cli("status", *self.here())["result"]
        for field, value in expected.items():
            if field != "gates":
                self.assertEqual(status[field], value, field)
        self.assertEqual({g["gate"]: {"epoch": g["epoch"], "revision": g["revision"]}
                          for g in status["gates"]}, expected["gates"])
        self.assertEqual({g["gate"]: tuple(g["consumes"]) for g in status["gates"]},
                         {g.id: g.consumes for g in snapshot.gates})
        before = (self.state / "root.json").read_bytes()
        resolved = self.cli("request", "resolve", *self.here(), "--select", "all",
                            "--granular", "--reason", "requalify exact population",
                            "--request-id", "resolved-granular")["result"]
        self.assertEqual((self.state / "root.json").read_bytes(), before)
        self.assertEqual(resolved["matched"], len(names))
        proposal = resolved["request"]
        self.assertEqual(proposal["expected"], {self.case: expected})
        self.assertEqual(len(proposal["operations"]), 1)
        operation = proposal["operations"][0]
        self.assertEqual((operation["op"], operation["qualification"]), ("reset", self.case))
        self.assertCountEqual(operation["gates"], names)
        self.assertEqual(operation["expected_epochs"], {g.id: g.epoch for g in snapshot.gates})
        path = self.base / "granular-request.json"
        path.write_text(json.dumps(proposal))
        applied = self.cli("apply", "--request", str(path))["result"]
        self.assertEqual(applied["state"], "published")
        current = self.snapshot()
        self.assertEqual(current.revision, snapshot.revision + 1)
        self.assertEqual({g.id: g.epoch for g in current.gates},
                         {g.id: g.epoch + 1 for g in snapshot.gates})

    def test_expected_and_batch_inputs_are_deeply_detached(self):
        ledger = api.Ledger.open(str(self.state))
        snapshot = ledger.qualification(self.case).snapshot()
        fields = snapshot.expected(("test/unit",))
        original = deepcopy(fields)
        batch = ledger.batch(request_id="detached", expected={self.case: fields})
        batch.record(qualification=self.case, gate="test/unit", outcome="failed")
        original_request = batch.request()
        fields["gates"]["test/unit"]["epoch"] = 100
        fields["policy_epoch"] = 100
        exported = batch.request()
        exported["expected"][self.case]["gates"].clear()
        exported["operations"][0]["gate"] = "test/integration"
        self.assertEqual(batch.request(), original_request)
        self.assertEqual(snapshot.expected(("test/unit",)), original)
        self.assertEqual(self.snapshot().expected(("test/unit",)), original)
        with self.assertRaises(FrozenInstanceError):
            snapshot.gate("test/unit").revision = "forged"
        object.__setattr__(snapshot.gate("test/unit"), "revision", "forged")
        self.assertEqual(self.snapshot().gate("test/unit").revision,
                         original["gates"]["test/unit"]["revision"])
        receipt = batch.apply()
        self.assertEqual(dict(receipt.effects[0].facts)["gate"], "test/unit")

    def test_optional_whole_revision_adds_conservative_conflict(self):
        ledger = api.Ledger.open(str(self.state))
        snapshot = ledger.qualification(self.case).snapshot()
        fields = snapshot.expected(("test/unit",))
        both = {**deepcopy(fields), "revision": snapshot.revision}
        strict = ledger.batch(request_id="whole-and-fields", expected={self.case: both})
        strict.record(qualification=self.case, gate="test/unit", outcome="failed")
        granular = ledger.batch(request_id="fields-only", expected={self.case: fields})
        granular.record(qualification=self.case, gate="test/unit", outcome="failed")
        self.cli("record", *self.here(), "--gate", "test/integration", "--outcome", "failed",
                 "--request-id", "independent")
        with self.assertRaisesRegex(api.Conflict, "is at revision"):
            strict.apply()
        self.assertEqual(granular.apply().state, "published")
        after = self.snapshot()
        self.assertEqual((after.gate("test/unit").outcome,
                          after.gate("test/integration").outcome), ("failed", "failed"))
        self.assertEqual(len(after.results), 2)

    def test_same_batch_reset_then_new_record_checks_initial_fields_once(self):
        ledger = api.Ledger.open(str(self.state))
        snapshot = ledger.qualification(self.case).snapshot()
        batch = ledger.batch(request_id="reset-and-new-result",
                             expected={self.case: snapshot.expected(("test/unit",))})
        batch.reset(qualification=self.case, gates=("test/unit",), reason="fixed runner",
                    expected_epochs={"test/unit": 0})
        batch.record(qualification=self.case, gate="test/unit", outcome="passed",
                     messages=("fresh execution after repairing the runner",))
        preview = batch.preview()
        self.assertEqual(preview.effects[0].facts, (("test/unit", "0->1"),))
        self.assertEqual(dict(preview.effects[1].facts)["epoch"], "1")
        receipt = batch.apply(expected_preview=preview.fingerprint)
        self.assertEqual(receipt.effects, preview.effects)
        current = self.snapshot().gate("test/unit")
        self.assertEqual((current.epoch, current.outcome, current.ready), (1, "passed", True))

    def test_snapshot_expected_never_refreshes_itself(self):
        before = self.snapshot()
        self.cli("record", *self.here(), "--gate", "test/unit", "--outcome", "failed",
                 "--request-id", "advance")
        fields = before.expected(("test/unit",))
        self.assertEqual(fields["gates"]["test/unit"]["revision"], before.gate("test/unit").revision)
        self.assertNotEqual(fields["gates"]["test/unit"]["revision"],
                            self.snapshot().gate("test/unit").revision)
        batch = api.Ledger.open(str(self.state)).batch(request_id="stale-snapshot",
                                                      expected={self.case: fields})
        batch.reset(qualification=self.case, gates=("test/unit",), reason="inspected earlier")
        with self.assertRaisesRegex(api.Conflict, "gate test/unit revision changed"):
            batch.apply()


if __name__ == "__main__":
    unittest.main()
