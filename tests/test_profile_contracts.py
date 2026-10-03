"""Frozen profile obligations exercised through shared production operations."""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import pickle
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.actions import ActionDescriptor, prepare_action, validate_preparation
from ledgislate.domain.contracts import (
    Candidate, Gate, Projection, Qualification, Result, evaluate, record, reset,
)
from ledgislate.domain.errors import Conflict, InvalidRequest, NotReady
from ledgislate.domain.population import ProfileInstance, ProfilePopulation, instance_id


def member(name, requirement="required", dimensions=()):
    return ProfileInstance(instance_id(name, dimensions), name, dimensions, requirement)


def population(*instances, allow_empty=False):
    return ProfilePopulation("commit", "git.commit",
                             tuple(sorted({item.definition_id for item in instances})),
                             instances, allow_empty)


def qualified(*additional):
    projection = Projection((("source", "bytes-v1"),))
    result = Result("result-unit", "unit", "candidate", 2, "passed", projection)
    frozen = population(member("unit"), *additional)
    return Qualification("q", Candidate("candidate", "tree"), "policy-1",
                         (Gate("unit", 2, projection, selected=result.id),),
                         (result,), population=frozen)


class ProfileContracts(unittest.TestCase):
    def test_instance_ids_use_exact_canonical_utf8_encoding(self):
        self.assertEqual(instance_id("test/unit", ()), "test/unit")
        self.assertEqual(instance_id("test/unit", (("python", "3.11"), ("os", "linux"))),
                         "test/unit[os=linux,python=3.11]")
        self.assertEqual(instance_id("test/unit", (("os", "雪/[=,%]"),)),
                         "test/unit[os=%E9%9B%AA%2F%5B%3D%2C%25%5D]")
        self.assertNotEqual(instance_id("g", (("axis", "é"),)),
                            instance_id("g", (("axis", "e\u0301"),)))
        self.assertNotEqual(instance_id("g", (("axis", "%2F"),)),
                            instance_id("g", (("axis", "/"),)))

    def test_population_canonical_order_uses_definition_and_raw_dimensions(self):
        items = (member("z"), member("a", dimensions=(("os", "雪"),)),
                 member("a", dimensions=(("os", "linux"),)),
                 member("a", dimensions=(("python", "3.11"), ("os", "bsd"))))
        frozen = population(*items)
        self.assertEqual(frozen.members, ("a", "z"))
        self.assertEqual(tuple(item.id for item in frozen.instances),
                         ("a[os=bsd,python=3.11]", "a[os=linux]", "a[os=%E9%9B%AA]", "z"))
        self.assertEqual(frozen.instances[0].dimensions, (("os", "bsd"), ("python", "3.11")))
        self.assertEqual(population(*reversed(items)), frozen)

    def test_population_values_are_immutable_and_validate_exact_members(self):
        frozen = population(member("unit"))
        with self.assertRaises(FrozenInstanceError):
            frozen.members = ()
        with self.assertRaises(FrozenInstanceError):
            frozen.instances[0].requirement = "optional"
        for changes in (
            {"members": []}, {"instances": []}, {"members": ("unit", "unit")},
            {"instances": frozen.instances * 2}, {"members": ()},
            {"members": ("unit", "missing")}, {"profile_id": "Bad_Profile"},
            {"action": "git commit"}, {"allow_empty": "true"}, {"allow_empty": 1},
        ):
            with self.subTest(changes=changes), self.assertRaises(InvalidRequest):
                replace(frozen, **changes)

    def test_invalid_dimensions_and_forged_instance_ids_reject(self):
        for dimensions in (
            [], (("os", "linux"), ("os", "bsd")), (("OS", "linux"),),
            (("1axis", "linux"),), (("os", ""),), (("os", "two words"),),
            (("os", "line\nfeed"),), (("os", "\ud800"),), (("os", "nul\x00"),),
            (("os", "nb\u00a0space"),), (("os", 3),), (("os",),), (["os", "linux"],),
        ):
            with self.subTest(dimensions=dimensions), self.assertRaises(InvalidRequest):
                instance_id("unit", dimensions)
        for gate_id in ("a/../b", "a//b", "a[b]", "", None):
            with self.subTest(gate_id=gate_id), self.assertRaises(InvalidRequest):
                instance_id(gate_id, ())
        with self.assertRaises(InvalidRequest):
            ProfileInstance("other", "unit", (), "required")
        with self.assertRaises(InvalidRequest):
            member("unit", "waived")

    def test_missing_runtime_rows_remain_complete_visible_obligations(self):
        q = qualified()
        partial = qualified(member("integration"))
        decision = evaluate(partial)
        self.assertEqual(decision.profile_id, "commit")
        self.assertEqual(decision.missing_runtime, ("integration",))
        self.assertEqual(tuple(item.gate_id for item in decision.gates), ("integration", "unit"))
        self.assertEqual(decision.gates[0].applicability, "missing")
        self.assertIsNone(decision.gates[0].outcome)
        self.assertFalse(decision.ready)
        self.assertFalse(decision.empty)
        self.assertEqual(partial.gates, q.gates)

    def test_dropping_a_previously_passing_runtime_row_cannot_prepare_action(self):
        q = qualified()
        self.assertTrue(evaluate(q).ready)
        dropped = replace(q, gates=())
        decision = evaluate(dropped)
        self.assertEqual(decision.missing_runtime, ("unit",))
        self.assertFalse(decision.ready)
        self.assertEqual(decision.gates[0].applicability, "missing")
        self.assertIsNone(decision.gates[0].outcome)
        with self.assertRaises(NotReady):
            prepare_action(dropped, "action", ActionDescriptor("git.commit", "candidate"))

    def test_missing_optional_rows_are_visible_without_becoming_required(self):
        q = qualified(member("lint", "optional"))
        decision = evaluate(q)
        self.assertTrue(decision.ready)
        self.assertEqual(decision.missing_runtime, ("lint",))
        self.assertEqual(decision.gates[0].applicability, "missing")
        self.assertFalse(decision.gates[0].ready)

    def test_disabled_optional_instances_are_explicit_and_not_runtime_rows(self):
        q = qualified(member("lint", "disabled"))
        decision = evaluate(q)
        self.assertTrue(decision.ready)
        self.assertEqual(decision.disabled, ("lint",))
        self.assertEqual(decision.missing_runtime, ())
        self.assertEqual(tuple(item.gate_id for item in decision.gates), ("unit",))
        with self.assertRaises(InvalidRequest):
            replace(q, gates=q.gates + (Gate("lint", 0, Projection(), required=False),))

    def test_runtime_rows_cannot_change_requirement_or_empty_policy(self):
        q = qualified()
        with self.assertRaises(InvalidRequest):
            replace(q, gates=(replace(q.gates[0], required=False),))
        with self.assertRaises(InvalidRequest):
            replace(q, allow_empty=True)
        with self.assertRaises(InvalidRequest):
            replace(q, gates=q.gates + (Gate("outsider", 0, Projection()),))
        optional = Qualification("q", q.candidate, "policy-optional", (),
                                 population=population(member("lint", "optional")))
        with self.assertRaises(InvalidRequest):
            replace(optional, gates=(Gate("lint", 0, Projection(), required=True),))

    def test_bound_population_cannot_be_removed_or_substituted_by_transition(self):
        q = qualified()
        for frozen in (None, population(), population(member("unit", "optional")),
                       replace(q.population, action="publish")):
            with self.subTest(population=frozen), self.assertRaises(InvalidRequest):
                replace(q, population=frozen)
        with self.assertRaises(InvalidRequest):
            replace(q, gates=(), population=population(allow_empty=True), allow_empty=True)
        self.assertTrue(evaluate(replace(q, population=replace(q.population))).ready)

    def test_explicit_admitted_legacy_facts_can_be_bound_once(self):
        q = qualified()
        legacy = Qualification(q.id, q.candidate, q.policy_id, q.gates, q.results)
        self.assertIsNone(legacy.population)
        self.assertTrue(evaluate(legacy).ready)
        bound = replace(legacy, population=q.population)
        self.assertEqual(bound, q)
        self.assertIs(bound._captured_population, q.population)
        with self.assertRaises(InvalidRequest):
            replace(bound, population=None)

    def test_empty_profiles_report_the_explicit_policy(self):
        for allowed in (False, True):
            with self.subTest(allowed=allowed):
                frozen = population(allow_empty=allowed)
                q = Qualification("q", Candidate("candidate", "tree"), "empty", (),
                                  allow_empty=allowed, population=frozen)
                decision = evaluate(q)
                self.assertEqual(decision.ready, allowed)
                self.assertTrue(decision.empty)
                self.assertEqual(decision.allow_empty, allowed)
                self.assertEqual(decision.reasons,
                                 ("empty_profile_allowed" if allowed else "empty_profile_forbidden",))
                if allowed:
                    prepare_action(q, "action", ActionDescriptor("git.commit", "candidate"))
                else:
                    with self.assertRaises(NotReady):
                        prepare_action(q, "action", ActionDescriptor("git.commit", "candidate"))

    def test_all_disabled_profile_is_empty_and_does_not_default_to_ready(self):
        for allowed in (False, True):
            frozen = population(member("lint", "disabled"), allow_empty=allowed)
            q = Qualification("q", Candidate("candidate", "tree"), "disabled", (),
                              allow_empty=allowed, population=frozen)
            decision = evaluate(q)
            self.assertEqual(decision.ready, allowed)
            self.assertTrue(decision.empty)
            self.assertEqual(decision.disabled, ("lint",))
            self.assertEqual(decision.gates, ())

    def test_empty_admission_cannot_waive_missing_required_instances(self):
        frozen = population(member("unit"), allow_empty=True)
        q = Qualification("q", Candidate("candidate", "tree"), "missing", (),
                          allow_empty=True, population=frozen)
        decision = evaluate(q)
        self.assertFalse(decision.ready)
        self.assertFalse(decision.empty)
        self.assertEqual(decision.missing_runtime, ("unit",))
        self.assertEqual(decision.reasons, ())

    def test_missing_matrix_row_cannot_be_replaced_by_another_environment_pass(self):
        linux = member("unit", dimensions=(("os", "linux"),))
        mac = member("unit", dimensions=(("os", "macos"),))
        frozen = population(linux, mac)
        result = Result("linux-pass", linux.id, "candidate", 0, "passed", Projection())
        q = Qualification("q", Candidate("candidate", "tree"), "matrix",
                          (Gate(linux.id, 0, Projection(), selected=result.id),),
                          (result,), population=frozen)
        decision = evaluate(q)
        self.assertFalse(decision.ready)
        self.assertEqual(decision.missing_runtime, ("unit[os=macos]",))
        self.assertEqual(tuple(item.ready for item in decision.gates), (True, False))

    def test_action_preparation_checks_frozen_action_and_population(self):
        q = qualified()
        prepared = prepare_action(q, "action", ActionDescriptor("git.commit", "candidate"))
        self.assertIs(prepared.qualification.population, q.population)
        validate_preparation(prepared, q)
        with self.assertRaises(Conflict):
            prepare_action(q, "action", ActionDescriptor("publish", "candidate"))
        with self.assertRaises(Conflict):
            validate_preparation(prepared, replace(q, gates=()))

    def test_record_and_reset_preserve_frozen_membership_and_history(self):
        q = qualified()
        reset_q = reset(q, ("unit",), reason="manual invalidation", expected_revision=0)
        self.assertIs(reset_q.population, q.population)
        self.assertFalse(evaluate(reset_q).ready)
        self.assertEqual(reset_q.results, q.results)
        late = record(reset_q, replace(q.results[0], id="late"))
        self.assertFalse(evaluate(late).ready)
        self.assertIs(late.population, q.population)
        fresh = record(late, replace(q.results[0], id="fresh", epoch=3))
        self.assertTrue(evaluate(fresh).ready)
        self.assertEqual(fresh.results, q.results + (late.results[-1], fresh.results[-1]))

    def test_missing_runtime_rows_are_not_admitted_by_record_or_reset(self):
        q = replace(qualified(), gates=())
        before = pickle.dumps(q)
        with self.assertRaises(InvalidRequest):
            record(q, replace(q.results[0], id="new"))
        with self.assertRaises(InvalidRequest):
            reset(q, ("unit",), reason="no runtime row", expected_revision=0)
        self.assertEqual(pickle.dumps(q), before)
        self.assertEqual(evaluate(q).missing_runtime, ("unit",))

    def test_evaluation_remains_read_only_and_canonical_under_runtime_reorder(self):
        q = qualified(member("lint", "optional"))
        optional = Gate("lint", 0, Projection(), required=False)
        q = replace(q, gates=q.gates + (optional,))
        before = pickle.dumps(q)
        decision = evaluate(q)
        self.assertEqual(evaluate(q), decision)
        self.assertEqual(evaluate(replace(q, gates=tuple(reversed(q.gates)))), decision)
        self.assertEqual(pickle.dumps(q), before)


if __name__ == "__main__":
    unittest.main()
