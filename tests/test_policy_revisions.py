"""Frozen policy revisions and explicit refresh through production services.

Expected obligations, narrowings and retained results are literal values written
independently of the production comparison. These checks use supplied catalogue
bytes and runtime facts; they exercise no persistence or command-line adapter.
"""

from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.actions import (ActionDescriptor, prepare_action,
                                       validate_preparation)
from ledgislate.domain.contracts import (Candidate, Gate, Projection, Qualification, Result,
                                         Selection, evaluate, record, reset)
from ledgislate.domain.errors import Conflict, InvalidRequest, NotReady
from ledgislate.domain.policy import (GateRevision, Narrowing, PolicyRefresh, PolicySnapshot,
                                      ScopeDecision, compare_policies)
from ledgislate.domain.refresh import freeze_policy, refresh_policy
from ledgislate.services.policy import (capture_policy, create_qualification, preview_refresh,
                                        propose_refresh)

INPUTS = Projection((("source", "unchanged-input-bytes"),))


def gate(identity, *, title=None, text=None, **fields):
    return (f"- [ ] **{identity} — {title or 'Check ' + identity}**\n"
            f"<!-- gate: {json.dumps({'id': identity, **fields})} -->\n\n"
            f"{text or 'Exact instructions for ' + identity + '.'}\n\n").encode("utf-8")


def profile(members, *, title="Qualify commit", **fields):
    authored = {"id": "commit", "action": "git.commit", "gates": list(members), **fields}
    return (f"## Profile commit — {title}\n"
            f"<!-- profile: {json.dumps(authored)} -->\n\n").encode("utf-8")


BASE = gate("unit") + gate("integration") + profile(("unit", "integration"))


def created(source=BASE, rows=("unit", "integration"), **facts):
    """Create a frozen qualification and pass each named runtime gate."""
    empty = Qualification("qualification", Candidate("candidate", "content"), "unfrozen",
                          tuple(Gate(name, 0, INPUTS) for name in rows))
    value = create_qualification(empty, source, "commit", **facts)
    contracts = dict(value.policy.contracts)
    for name in rows:
        value = record(value, Result("result:" + name, name, "candidate", 0, "passed", INPUTS,
                                     contract=contracts[name]))
    return value


def refreshed(value, source, *, decision=None, reason="catalogue edited", **facts):
    return propose_refresh(value, source, reason=reason, expected_revision=value.revision,
                           expected_policy_id=value.policy.id, scope_decision=decision, **facts)


def states(value):
    return {item.gate_id: (item.outcome, item.applicability, item.ready)
            for item in evaluate(value).gates}


class PolicyCapture(unittest.TestCase):
    def test_creation_freezes_revision_population_graph_and_contracts(self):
        value = created()
        snapshot = value.policy
        self.assertEqual(value.policy_id, snapshot.id)
        self.assertRegex(snapshot.id, r"\Asha256:[0-9a-f]{64}\Z")
        self.assertEqual(tuple(item.instance_id for item in snapshot.gates),
                         ("integration", "unit"))
        self.assertEqual(snapshot.gates[1].description, "Exact instructions for unit.")
        self.assertEqual({gate.id: gate.contract for gate in value.gates},
                         dict(snapshot.contracts))
        self.assertEqual(states(value), {"integration": ("passed", "current", True),
                                         "unit": ("passed", "current", True)})
        self.assertTrue(evaluate(value).ready)

    def test_equal_sources_capture_equal_revisions_and_differ_from_edits(self):
        self.assertEqual(capture_policy(BASE, "commit"), capture_policy(bytes(BASE), "commit"))
        edited = BASE.replace(b"instructions for unit", b"instructions for the unit")
        self.assertNotEqual(capture_policy(BASE, "commit").id, capture_policy(edited, "commit").id)

    def test_snapshot_survives_later_catalogue_values(self):
        snapshot = capture_policy(BASE, "commit")
        capture_policy(gate("unit", text="Different.") + profile(("unit",)), "commit")
        self.assertEqual(snapshot.gates[1].description, "Exact instructions for unit.")
        with self.assertRaises(FrozenInstanceError):
            snapshot.id = "sha256:forged"

    def test_forged_or_inconsistent_snapshot_rejects(self):
        snapshot = capture_policy(BASE, "commit")
        with self.assertRaisesRegex(InvalidRequest, "identity differs"):
            replace(snapshot, id="sha256:" + "0" * 64)
        with self.assertRaisesRegex(InvalidRequest, "exactly the active population"):
            replace(snapshot, gates=snapshot.gates[:1], id="", presentation_id="")
        changed = replace(snapshot.gates[0], description="Weaker.")
        with self.assertRaisesRegex(InvalidRequest, "identity differs"):
            replace(snapshot, gates=(changed, snapshot.gates[1]))

    def test_ordinary_replacement_cannot_swap_or_drop_the_frozen_policy(self):
        value = created()
        other = capture_policy(gate("unit", text="Weaker.") + gate("integration")
                               + profile(("unit", "integration")), "commit")
        for fields in ({"policy": other}, {"policy": None}, {"policy_id": other.id},
                       {"policy": other, "policy_id": other.id}):
            with self.subTest(fields=tuple(fields)):
                with self.assertRaises(InvalidRequest):
                    replace(value, **fields)
        with self.assertRaisesRegex(InvalidRequest, "contract differs"):
            replace(value, gates=tuple(replace(g, contract="v1") for g in value.gates))

    def test_freeze_only_at_creation(self):
        value = created()
        with self.assertRaisesRegex(Conflict, "already has a frozen policy"):
            freeze_policy(value, value.policy)
        unfrozen = Qualification(
            "qualification", Candidate("candidate", "content"), "unfrozen",
            (Gate("unit", 0, INPUTS, selected="old"),),
            (Result("old", "unit", "candidate", 0, "passed", INPUTS),))
        with self.assertRaisesRegex(Conflict, "before results"):
            freeze_policy(unfrozen, capture_policy(gate("unit") + profile(("unit",)), "commit"))
        with self.assertRaisesRegex(InvalidRequest, "outside the frozen policy"):
            create_qualification(Qualification(
                "qualification", Candidate("candidate", "content"), "unfrozen",
                (Gate("other", 0, INPUTS),)), BASE, "commit")

    def test_result_under_another_contract_is_stale_not_current(self):
        empty = Qualification("qualification", Candidate("candidate", "content"), "unfrozen",
                              (Gate("unit", 0, INPUTS),))
        value = create_qualification(empty, gate("unit") + profile(("unit",)), "commit")
        value = record(value, Result("legacy", "unit", "candidate", 0, "passed", INPUTS))
        self.assertEqual(states(value), {"unit": ("passed", "stale", False)})

    def test_rule_and_runner_facts_must_name_profile_content(self):
        declared = (gate("unit", inputs={"mode": "declared", "sets": ["source"]})
                    + profile(("unit",)))
        snapshot = capture_policy(declared, "commit", input_rules=(("source", "rule:1"),),
                                  runners=(("unit", "runner:1"),))
        self.assertEqual(snapshot.gates[0].input_rules, (("source", "rule:1"),))
        self.assertEqual(snapshot.gates[0].runner, "runner:1")
        self.assertEqual(capture_policy(declared, "commit").gates[0].input_rules,
                         (("source", None),))
        with self.assertRaisesRegex(InvalidRequest, "not declared by any active gate"):
            capture_policy(declared, "commit", input_rules=(("other", "rule:1"),))
        with self.assertRaisesRegex(InvalidRequest, "outside the profile"):
            capture_policy(declared, "commit", runners=(("other", "runner:1"),))
        with self.assertRaisesRegex(InvalidRequest, "duplicate key"):
            capture_policy(declared, "commit",
                           input_rules=(("source", "a"), ("source", "b")))


class PolicyRefreshes(unittest.TestCase):
    def test_display_title_edit_is_presentation_only_and_retains_results(self):
        value = created()
        source = (gate("unit", title="Unit suite") + gate("integration")
                  + profile(("unit", "integration"), title="Qualify a commit"))
        change = preview_refresh(value, source)
        self.assertEqual(change.kind, "presentation")
        self.assertEqual([(c.gate_id, c.aspects, c.recertify) for c in change.changed],
                         [("unit", ("title",), False)])
        after = refreshed(value, source)
        self.assertEqual(after.policy_id, value.policy_id)
        self.assertNotEqual(after.policy.presentation_id, value.policy.presentation_id)
        self.assertEqual(after.gates, value.gates)
        self.assertEqual(states(after), states(value))
        self.assertEqual(after.policy_events[0].retained,
                         (("unit", "result:unit"), ("integration", "result:integration")))
        self.assertEqual(after.policy_events[0].recertify, ())

    def test_reordering_definitions_and_members_is_identical(self):
        value = created()
        source = gate("integration") + gate("unit") + profile(("integration", "unit"))
        self.assertEqual(preview_refresh(value, source).kind, "identical")
        self.assertIs(refreshed(value, source), value)

    def test_normative_description_edit_stales_only_that_gate(self):
        value = created()
        source = (gate("unit", text="Run the unit suite and the new linter.")
                  + gate("integration") + profile(("unit", "integration")))
        after = refreshed(value, source)
        self.assertNotEqual(after.policy_id, value.policy_id)
        self.assertEqual(states(after), {"integration": ("passed", "current", True),
                                         "unit": ("passed", "stale", False)})
        self.assertFalse(evaluate(after).ready)
        event = after.policy_events[0]
        self.assertEqual([(c.gate_id, c.aspects) for c in event.change.changed],
                         [("unit", ("description",))])
        self.assertEqual(event.retained, (("integration", "result:integration"),))
        self.assertEqual(event.recertify, (("unit", "result:unit"),))
        self.assertEqual(after.results, value.results)
        self.assertEqual(after.revision, value.revision + 1)

    def test_old_report_cannot_be_recorded_as_current_after_refresh(self):
        value = created()
        old_contract = dict(value.policy.contracts)["unit"]
        after = refreshed(value, gate("unit", text="Stricter.") + gate("integration")
                          + profile(("unit", "integration")))
        late = record(after, Result("late", "unit", "candidate", 0, "passed", INPUTS,
                                    contract=old_contract))
        self.assertEqual(states(late)["unit"], ("passed", "stale", False))
        current = record(late, Result("new", "unit", "candidate", 0, "passed", INPUTS,
                                      contract=dict(after.policy.contracts)["unit"]))
        self.assertEqual(states(current)["unit"], ("passed", "current", True))
        self.assertTrue(evaluate(current).ready)

    def test_input_rule_runner_inputs_and_evidence_changes_each_recertify(self):
        declared = dict(inputs={"mode": "declared", "sets": ["source"]})
        source = gate("unit", **declared) + profile(("unit",))
        facts = dict(input_rules=(("source", "rule:1"),), runners=(("unit", "runner:1"),))
        value = created(source, ("unit",), **facts)
        cases = (
            ("input_rules", source, dict(facts, input_rules=(("source", "rule:2"),))),
            ("runner", source, dict(facts, runners=(("unit", "runner:2"),))),
            ("runner", source, dict(input_rules=facts["input_rules"])),
            ("evidence", gate("unit", evidence={"accept": ["execution"]}, **declared)
             + profile(("unit",)), facts),
        )
        for aspect, edited, supplied in cases:
            with self.subTest(aspect=aspect):
                after = refreshed(value, edited, **supplied)
                self.assertEqual(after.policy_events[0].change.changed[0].aspects, (aspect,))
                self.assertEqual(states(after), {"unit": ("passed", "stale", False)})
        widened = gate("unit", inputs={"mode": "declared", "sets": ["source", "shared"]})
        after = refreshed(value, widened + profile(("unit",)),
                          input_rules=(("source", "rule:1"), ("shared", "rule:9")),
                          runners=facts["runners"])
        self.assertEqual(after.policy_events[0].change.changed[0].aspects,
                         ("inputs", "input_rules"))
        self.assertEqual(states(after), {"unit": ("passed", "stale", False)})

    def test_added_gate_is_a_missing_obligation(self):
        value = created()
        source = BASE[:BASE.index(b"## Profile")] + gate("review") + profile(
            ("unit", "integration", "review"))
        change = preview_refresh(value, source)
        self.assertEqual((change.added, change.removed, change.narrowings),
                         ((("review", "required"),), (), ()))
        after = refreshed(value, source)
        evaluation = evaluate(after)
        self.assertEqual(evaluation.missing_runtime, ("review",))
        self.assertFalse(evaluation.ready)
        self.assertEqual(states(after)["review"], (None, "missing", False))
        self.assertEqual(states(after)["unit"], ("passed", "current", True))

    def test_removing_a_required_gate_needs_the_exact_scope_decision(self):
        value = created()
        source = gate("unit") + gate("integration") + profile(("unit",))
        narrowing = Narrowing("gate_removed", "integration")
        self.assertEqual(preview_refresh(value, source).narrowings, (narrowing,))
        with self.assertRaisesRegex(Conflict, "undecided: gate_removed integration"):
            refreshed(value, source)
        with self.assertRaisesRegex(Conflict, "undecided: gate_removed integration"):
            refreshed(value, source, decision=ScopeDecision(
                "wrong gate", (Narrowing("gate_removed", "unit"),)))
        with self.assertRaisesRegex(Conflict, "not narrowed: requirement_weakened unit"):
            refreshed(value, source, decision=ScopeDecision("too broad", (
                narrowing, Narrowing("requirement_weakened", "unit"))))
        decision = ScopeDecision("integration suite retired by owner", (narrowing,))
        after = refreshed(value, source, decision=decision)
        self.assertEqual(tuple(g.id for g in after.gates), ("unit",))
        self.assertTrue(evaluate(after).ready)
        event = after.policy_events[0]
        self.assertEqual((event.scope_decision, event.retired, event.change.removed),
                         (decision, (("integration", 0),), (("integration", "required"),)))
        self.assertIn("result:integration", {r.id for r in after.results})
        self.assertEqual(event.previous, value.policy)

    def test_weakening_disabling_and_allowing_empty_are_narrowings(self):
        value = created()
        weakened = gate("unit") + gate("integration", required=False) + profile(
            ("unit", "integration"))
        self.assertEqual(preview_refresh(value, weakened).narrowings,
                         (Narrowing("requirement_weakened", "integration"),))
        with self.assertRaises(Conflict):
            refreshed(value, weakened)
        after = refreshed(value, weakened, decision=ScopeDecision(
            "advisory only", (Narrowing("requirement_weakened", "integration"),)))
        self.assertEqual(states(after)["integration"], ("passed", "current", True))
        self.assertFalse(after.gates[1].required)
        disabled = gate("unit") + gate("integration", required=False) + profile(
            ("unit", "integration"), requirements={"integration": "disabled"})
        self.assertEqual(preview_refresh(value, disabled).narrowings,
                         (Narrowing("gate_removed", "integration"),))
        permissive = BASE[:BASE.index(b"## Profile")] + profile(
            ("unit", "integration"), allow_empty=True)
        self.assertEqual(preview_refresh(value, permissive).narrowings,
                         (Narrowing("empty_profile_allowed", "commit"),))

    def test_optional_removal_and_tightening_need_no_decision(self):
        source = gate("unit") + gate("lint", required=False) + profile(("unit", "lint"))
        value = created(source, ("unit", "lint"))
        tightened = refreshed(value, gate("unit") + gate("lint") + profile(("unit", "lint")))
        self.assertTrue(tightened.gates[1].required)
        self.assertEqual(tightened.policy_events[0].change.changed[0].aspects, ("requirement",))
        self.assertEqual(states(tightened)["lint"], ("passed", "current", True))
        removed = refreshed(value, gate("unit") + gate("lint", required=False)
                            + profile(("unit",)))
        self.assertEqual(removed.policy_events[0].change.removed, (("lint", "optional"),))
        self.assertIsNone(removed.policy_events[0].scope_decision)

    def test_relationship_changes_are_exact_and_removed_obligations_need_decisions(self):
        source = gate("build") + gate("test", requires=["build"], after=["build"]) + profile(
            ("build", "test"))
        value = created(source, ("build", "test"))
        without_order = gate("build") + gate("test", requires=["build"]) + profile(
            ("build", "test"))
        change = preview_refresh(value, without_order)
        self.assertEqual(change.narrowings, ())
        self.assertEqual([(e.dependent, e.prerequisite, e.kind) for e in change.removed_edges],
                         [("test", "build", "after")])
        independent = gate("build") + gate("test") + profile(("build", "test"))
        narrowing = Narrowing("relationship_removed", "test requires build")
        self.assertEqual(preview_refresh(value, independent).narrowings, (narrowing,))
        with self.assertRaises(Conflict):
            refreshed(value, independent)
        after = refreshed(value, independent, decision=ScopeDecision("decoupled", (narrowing,)))
        self.assertEqual(after.gates[1].requires, ())
        self.assertEqual(states(after)["test"], ("passed", "current", True))

    def test_new_consumes_edge_stales_the_uncertified_dependent(self):
        source = gate("build") + gate("test") + profile(("build", "test"))
        value = created(source, ("build", "test"))
        after = refreshed(value, gate("build") + gate("test", consumes=["build"])
                          + profile(("build", "test")))
        self.assertEqual(states(after), {"build": ("passed", "current", True),
                                         "test": ("passed", "stale", False)})
        self.assertEqual(after.policy_events[0].recertify, (("test", "result:test"),))
        certified = record(after, Result(
            "certified", "test", "candidate", 0, "passed", INPUTS,
            contract=dict(after.policy.contracts)["test"],
            consumed=(Selection("build", "result:build", 0),)))
        self.assertTrue(evaluate(certified).ready)

    def test_restored_gate_resumes_beyond_its_retired_epoch(self):
        value = reset(created(), ("integration",), reason="rerun", expected_revision=2)
        narrowing = Narrowing("gate_removed", "integration")
        removed = refreshed(value, gate("unit") + gate("integration") + profile(("unit",)),
                            decision=ScopeDecision("paused", (narrowing,)))
        self.assertEqual(removed.policy_events[0].retired, (("integration", 1),))
        restored = refreshed(removed, BASE)
        row = next(g for g in restored.gates if g.id == "integration")
        self.assertEqual((row.epoch, row.selected, row.projection.complete), (2, None, False))
        self.assertEqual(states(restored)["integration"], (None, "missing", False))
        contract = dict(restored.policy.contracts)["integration"]
        late = record(restored, Result("pre-removal", "integration", "candidate", 1, "passed",
                                       INPUTS, contract=contract))
        self.assertEqual(states(late)["integration"], (None, "missing", False))
        self.assertEqual(restored.policy_id, value.policy_id)
        self.assertEqual(len(restored.policy_events), 2)

    def test_profile_identity_and_action_cannot_change_by_refresh(self):
        value = created()
        other = (gate("unit") + gate("integration")
                 + profile(("unit", "integration")).replace(b"git.commit", b"git.merge"))
        with self.assertRaisesRegex(InvalidRequest, "keeps its profile and action"):
            refreshed(value, other)

    def test_concurrent_refreshes_and_edits_conflict_without_changing_inputs(self):
        value = created()
        first = gate("unit", text="First edit.") + gate("integration") + profile(
            ("unit", "integration"))
        second = gate("unit", text="Second edit.") + gate("integration") + profile(
            ("unit", "integration"))
        base = dict(reason="edit", expected_revision=value.revision,
                    expected_policy_id=value.policy.id)
        winner = propose_refresh(value, first, **base)
        with self.assertRaisesRegex(Conflict, "revision changed"):
            propose_refresh(winner, second, **base)
        with self.assertRaisesRegex(Conflict, "policy revision changed"):
            propose_refresh(winner, second, reason="edit", expected_revision=winner.revision,
                            expected_policy_id=value.policy.id)
        recorded = record(value, Result("extra", "unit", "candidate", 0, "failed", INPUTS,
                                        contract=dict(value.policy.contracts)["unit"]))
        with self.assertRaisesRegex(Conflict, "revision changed"):
            propose_refresh(recorded, first, **base)
        self.assertEqual(winner.policy_events[0].revision, value.revision + 1)
        self.assertEqual(value.policy_events, ())
        with self.assertRaises(Conflict):
            propose_refresh(value, first, reason="edit", expected_revision=True,
                            expected_policy_id=value.policy.id)

    def test_invalid_refresh_requests_reject(self):
        value = created()
        with self.assertRaisesRegex(InvalidRequest, "frozen policy"):
            propose_refresh(Qualification("q", Candidate("c", "x"), "p", ()), BASE, reason="r",
                            expected_revision=0, expected_policy_id="p")
        edited = gate("unit", text="Edit.") + gate("integration") + profile(
            ("unit", "integration"))
        with self.assertRaisesRegex(InvalidRequest, "refresh reason"):
            refreshed(value, edited, reason=" ")
        with self.assertRaisesRegex(InvalidRequest, "ScopeDecision"):
            refreshed(value, edited, decision="yes")
        with self.assertRaisesRegex(Conflict, "not narrowed"):
            refreshed(value, BASE, decision=ScopeDecision(
                "nothing", (Narrowing("gate_removed", "unit"),)))
        with self.assertRaises(InvalidRequest):
            ScopeDecision("empty", ())
        with self.assertRaises(InvalidRequest):
            Narrowing("gate_forgotten", "unit")
        cyclic = gate("unit", requires=["integration"]) + gate(
            "integration", requires=["unit"]) + profile(("unit", "integration"))
        with self.assertRaises(InvalidRequest):
            refreshed(value, cyclic)


class HistoricalMeaning(unittest.TestCase):
    def test_closed_qualification_keeps_its_policy(self):
        value = replace(created(), closed=True)
        edited = gate("unit", text="Edit.") + gate("integration") + profile(
            ("unit", "integration"))
        with self.assertRaisesRegex(Conflict, "explicit successor"):
            refreshed(value, edited)
        self.assertEqual(value.policy, capture_policy(BASE, "commit"))

    def test_prepared_action_keeps_its_original_snapshot_after_refresh(self):
        value = created()
        prepared = prepare_action(value, "action", ActionDescriptor("git.commit", "candidate"))
        original = capture_policy(BASE, "commit")
        edited = gate("unit", text="Stricter.") + gate("integration") + profile(("unit",))
        after = refreshed(value, edited, decision=ScopeDecision(
            "retired", (Narrowing("gate_removed", "integration"),)))
        self.assertEqual(prepared.qualification.policy, original)
        self.assertEqual(prepared.qualification.policy_events, ())
        self.assertEqual(after.policy_events[0].previous, original)
        with self.assertRaisesRegex(Conflict, "changed"):
            validate_preparation(prepared, after)
        with self.assertRaises(NotReady):
            prepare_action(after, "next", ActionDescriptor("git.commit", "candidate"))

    def test_receipts_are_permanent_ordered_and_immutable(self):
        value = created()
        one = refreshed(value, gate("unit", text="One.") + gate("integration")
                        + profile(("unit", "integration")), reason="first")
        two = refreshed(one, gate("unit", text="Two.") + gate("integration")
                        + profile(("unit", "integration")), reason="second")
        self.assertEqual([(e.reason, e.revision) for e in two.policy_events],
                         [("first", 3), ("second", 4)])
        self.assertEqual([e.previous.id for e in two.policy_events],
                         [value.policy.id, one.policy.id])
        self.assertEqual(two.policy_events[0], one.policy_events[0])
        for fields in ({"policy_events": ()}, {"policy_events": two.policy_events[:1]},
                       {"policy_events": two.policy_events[::-1]}):
            with self.assertRaisesRegex(InvalidRequest, "explicit refresh"):
                replace(two, **fields)
        with self.assertRaises(FrozenInstanceError):
            two.policy_events[0].reason = "rewritten"
        with self.assertRaisesRegex(InvalidRequest, "exactly its narrowings"):
            replace(two.policy_events[0], scope_decision=ScopeDecision(
                "invented", (Narrowing("gate_removed", "unit"),)))
        with self.assertRaisesRegex(InvalidRequest, "require a frozen policy"):
            Qualification("q", Candidate("c", "x"), "p", (), policy_events=two.policy_events)

    def test_reset_and_record_preserve_policy_and_receipts(self):
        value = refreshed(created(), gate("unit", text="One.") + gate("integration")
                          + profile(("unit", "integration")))
        after = reset(value, ("unit",), reason="rerun", expected_revision=value.revision)
        self.assertEqual((after.policy, after.policy_events),
                         (value.policy, value.policy_events))
        self.assertEqual(after.gates[0].contract, dict(value.policy.contracts)["unit"])

    def test_comparison_requires_snapshots(self):
        with self.assertRaisesRegex(InvalidRequest, "two snapshots"):
            compare_policies(capture_policy(BASE, "commit"), "new")
        self.assertIsInstance(capture_policy(BASE, "commit").gates[0], GateRevision)
        self.assertIsInstance(capture_policy(BASE, "commit"), PolicySnapshot)
        self.assertEqual(PolicyRefresh.__dataclass_params__.frozen, True)


if __name__ == "__main__":
    unittest.main()
