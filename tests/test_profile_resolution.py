"""Authored profile populations through production resolution and qualification.

Expected instance identities and dispositions below are literal independent
fixtures. No production ID formatter or matrix expansion supplies the oracle.
"""

from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.actions import ActionDescriptor, prepare_action
from ledgislate.domain.catalogue import parse_catalogue, replace_definition
from ledgislate.domain.contracts import Candidate, Gate, Projection, Qualification, Result, evaluate
from ledgislate.domain.errors import Conflict, InvalidRequest, NotReady
from ledgislate.domain.profiles import resolve_profile
from ledgislate.services.profiles import bind_profile, resolve_profile as resolve_source


def metadata(value):
    """Escape authored JSON independently of the production serializer."""
    return json.dumps(value, ensure_ascii=True).replace("<", "\\u003c").replace(
        ">", "\\u003e").replace("--", "\\u002d\\u002d")


def gate(identity="unit", *, checked=False, **fields):
    return (f"- [{'x' if checked else ' '}] **{identity} — Check {identity}**\n"
            f"<!-- gate: {metadata({'id': identity, **fields})} -->\n\n"
            f"Exact instructions for {identity}.\n\n").encode("utf-8")


def profile(identity="commit", members=("unit",), *, action="git.commit", **fields):
    authored = {"id": identity, "action": action, "gates": list(members), **fields}
    return (f"## Profile {identity} — Qualify {identity}\n"
            f"<!-- profile: {metadata(authored)} -->\n\n").encode("utf-8")


def qualification(rows=()):
    """Runtime rows are explicit tuples of instance ID, required flag, outcome."""
    gates, results = [], []
    projection = Projection((("source", "unchanged-input-bytes"),))
    for identity, required, outcome in rows:
        selected = None if outcome is None else "result:" + identity
        gates.append(Gate(identity, 0, projection, required=required, selected=selected))
        if selected:
            results.append(Result(selected, identity, "candidate", 0, outcome, projection))
    return Qualification("qualification", Candidate("candidate", "content"), "policy",
                         tuple(gates), tuple(results))


def instance_rows(resolved):
    return tuple((value.id, value.definition_id, value.dimensions, value.requirement)
                 for value in resolved.population.instances)


class ProfileResolution(unittest.TestCase):
    def test_named_profiles_select_exact_independent_members_and_actions(self):
        source = (gate("publish") + gate("test/unit") + gate("test/unit-extra")
                  + profile("commit", ("test/unit",))
                  + profile("release", ("publish",), action="artifact.publish"))
        catalogue = parse_catalogue(source)
        commit = resolve_profile(catalogue, "commit")
        release = resolve_profile(catalogue, "release")
        self.assertEqual(commit.population.profile_id, "commit")
        self.assertEqual(commit.population.action, "git.commit")
        self.assertEqual(commit.population.members, ("test/unit",))
        self.assertEqual(instance_rows(commit), (("test/unit", "test/unit", (), "required"),))
        self.assertEqual(release.population.action, "artifact.publish")
        self.assertEqual(release.population.members, ("publish",))
        self.assertEqual(instance_rows(release), (("publish", "publish", (), "required"),))
        self.assertEqual(tuple(item.id for item in commit.definitions), ("test/unit",))
        self.assertEqual(commit.catalogue.source, source)

    def test_shared_definition_can_have_independent_profile_dispositions(self):
        catalogue = parse_catalogue(
            gate("review", required=False)
            + profile("advisory", ("review",))
            + profile("release", ("review",), requirements={"review": "required"})
            + profile("disabled", ("review",), requirements={"review": "disabled"}))
        optional = resolve_profile(catalogue, "advisory")
        required = resolve_profile(catalogue, "release")
        disabled = resolve_profile(catalogue, "disabled")
        self.assertEqual(optional.definitions, required.definitions)
        self.assertEqual(optional.definitions, disabled.definitions)
        self.assertEqual(instance_rows(optional), (("review", "review", (), "optional"),))
        self.assertEqual(instance_rows(required), (("review", "review", (), "required"),))
        self.assertEqual(instance_rows(disabled), (("review", "review", (), "disabled"),))
        self.assertFalse(catalogue.gates[0].required)

    def test_unknown_profile_never_chooses_default_or_prefix_match(self):
        catalogue = parse_catalogue(gate() + profile("commit"))
        for identity in ("missing", "Commit", "comm", "", " commit", None, 1):
            with self.subTest(identity=identity), self.assertRaises(InvalidRequest):
                resolve_profile(catalogue, identity)

    def test_missing_member_cannot_be_hidden_by_empty_policy_or_disabled_disposition(self):
        for fields in ({}, {"allow_empty": True},
                       {"requirements": {"missing": "disabled"}},
                       {"allow_empty": True, "requirements": {"missing": "disabled"}}):
            with self.subTest(fields=fields), self.assertRaises(InvalidRequest):
                resolve_source(gate() + profile(members=("unit", "missing"), **fields), "commit")

    def test_requirement_for_unselected_known_or_unknown_definition_is_rejected(self):
        for identity in ("other", "missing"):
            for disposition in ("required", "optional", "disabled"):
                source = (gate() + gate("other", required=False)
                          + profile(requirements={identity: disposition}))
                with self.subTest(identity=identity, disposition=disposition):
                    with self.assertRaises(InvalidRequest):
                        resolve_source(source, "commit")

    def test_required_definition_cannot_be_disabled_or_downgraded(self):
        for disposition in ("disabled", "optional"):
            with self.subTest(disposition=disposition), self.assertRaises(InvalidRequest):
                resolve_source(gate() + profile(requirements={"unit": disposition}), "commit")
        explicit = resolve_source(gate() + profile(requirements={"unit": "required"}), "commit")
        self.assertEqual(instance_rows(explicit), (("unit", "unit", (), "required"),))

    def test_cartesian_population_has_all_required_instances_and_sorted_dimensions(self):
        resolved = resolve_source(
            gate("test", matrix={"python": ["3.14", "3.11"], "os": ["windows", "linux"]})
            + profile(members=("test",)), "commit")
        self.assertEqual(instance_rows(resolved), (
            ("test[os=linux,python=3.11]", "test", (("os", "linux"), ("python", "3.11")), "required"),
            ("test[os=linux,python=3.14]", "test", (("os", "linux"), ("python", "3.14")), "required"),
            ("test[os=windows,python=3.11]", "test", (("os", "windows"), ("python", "3.11")), "required"),
            ("test[os=windows,python=3.14]", "test", (("os", "windows"), ("python", "3.14")), "required"),
        ))

    def test_matrix_dispositions_apply_to_every_instance_including_disabled_rows(self):
        source = (gate("required", matrix={"os": ["b", "a"]})
                  + gate("optional", required=False, matrix={"os": ["b", "a"]})
                  + gate("disabled", required=False, matrix={"os": ["b", "a"]})
                  + profile(members=("required", "optional", "disabled"),
                            requirements={"disabled": "disabled"}))
        self.assertEqual(instance_rows(resolve_source(source, "commit")), (
            ("disabled[os=a]", "disabled", (("os", "a"),), "disabled"),
            ("disabled[os=b]", "disabled", (("os", "b"),), "disabled"),
            ("optional[os=a]", "optional", (("os", "a"),), "optional"),
            ("optional[os=b]", "optional", (("os", "b"),), "optional"),
            ("required[os=a]", "required", (("os", "a"),), "required"),
            ("required[os=b]", "required", (("os", "b"),), "required"),
        ))

    def test_definition_membership_axes_values_and_metadata_order_do_not_change_population(self):
        first = (gate("z") + gate("a", matrix={"y": ["2", "1"], "x": ["b", "a"]})
                 + profile(members=("z", "a")))
        second = (gate("a", matrix={"x": ["a", "b"], "y": ["1", "2"]}) + gate("z")
                  + profile(members=("a", "z")))
        a, b = resolve_source(first, "commit"), resolve_source(second, "commit")
        self.assertEqual(a.population, b.population)
        self.assertEqual(a.population.members, ("a", "z"))
        self.assertEqual(tuple(value.id for value in a.definitions), ("a", "z"))
        self.assertEqual(tuple(value.id for value in a.population.instances),
                         ("a[x=a,y=1]", "a[x=a,y=2]", "a[x=b,y=1]", "a[x=b,y=2]", "z"))

    def test_instance_ids_encode_delimiters_and_utf8_without_unicode_normalization(self):
        resolved = resolve_source(
            gate("test/unit", matrix={"variant": ["🧪", "é", "e\u0301", "a,b=c[]%", "A", "/", "%"]})
            + profile(members=("test/unit",)), "commit")
        self.assertEqual(tuple(value.id for value in resolved.population.instances), (
            "test/unit[variant=%25]", "test/unit[variant=%2F]", "test/unit[variant=A]",
            "test/unit[variant=a%2Cb%3Dc%5B%5D%25]", "test/unit[variant=e%CC%81]",
            "test/unit[variant=%C3%A9]", "test/unit[variant=%F0%9F%A7%AA]",
        ))
        self.assertEqual(tuple(value.dimensions for value in resolved.population.instances),
                         ((("variant", "%"),), (("variant", "/"),), (("variant", "A"),),
                          (("variant", "a,b=c[]%"),), (("variant", "e\u0301"),),
                          (("variant", "é"),), (("variant", "🧪"),)))

    def test_percent_spelling_cannot_collide_with_encoded_raw_value(self):
        resolved = resolve_source(gate(matrix={"value": ["%2F", "/", "%", "%25"]}) + profile(), "commit")
        self.assertEqual(tuple(item.id for item in resolved.population.instances),
                         ("unit[value=%25]", "unit[value=%2525]", "unit[value=%252F]", "unit[value=%2F]"))

    def test_presentation_edits_and_template_checks_do_not_change_instance_ids(self):
        source = gate(matrix={"os": ["windows", "linux"]}) + profile()
        original = resolve_source(source, "commit")
        renamed = replace_definition(original.catalogue, "gate", "unit", title="Renamed display label")
        checked = renamed.source.replace(b"- [ ]", b"- [x]", 1)
        edited = resolve_source(checked, "commit")
        self.assertEqual(original.population, edited.population)
        self.assertEqual(tuple(item.id for item in edited.population.instances),
                         ("unit[os=linux]", "unit[os=windows]"))
        self.assertTrue(edited.definitions[0].template_checked)
        self.assertEqual(edited.definitions[0].title, "Renamed display label")

    def test_case_sensitive_gate_ids_and_plain_matrix_ids_remain_distinct(self):
        source = (gate("Unit") + gate("unit") + gate("unit/child", matrix={"os": ["linux"]})
                  + profile(members=("unit/child", "unit", "Unit")))
        self.assertEqual(tuple(item.id for item in resolve_source(source, "commit").population.instances),
                         ("Unit", "unit", "unit/child[os=linux]"))

    def test_gate_relationships_reject_missing_members_without_implicit_population_expansion(self):
        source = (gate("build") + gate("review", requires=["build"], after=["build"], consumes=["build"])
                  + profile(members=("review",)))
        with self.assertRaisesRegex(InvalidRequest, "outside the profile"):
            resolve_source(source, "commit")
        self.assertEqual(parse_catalogue(source).profiles[0].gates, ("review",))

    def test_definition_metadata_and_description_remain_captured(self):
        source = (gate(inputs={"mode": "declared", "sets": ["source"], "context": ["compiler"]},
                       evidence={"accept": ["execution"]}) + profile())
        resolved = resolve_source(source, "commit")
        self.assertEqual(resolved.definitions, parse_catalogue(source).gates)
        self.assertEqual(resolved.definitions[0].description, "Exact instructions for unit.")
        self.assertEqual(resolved.definitions[0].inputs.sets, ("source",))
        self.assertEqual(resolved.definitions[0].inputs.context, ("compiler",))
        self.assertEqual(resolved.definitions[0].evidence.accept, ("execution",))

    def test_resolved_snapshot_and_nested_population_are_frozen(self):
        resolved = resolve_source(gate(matrix={"os": ["linux"]}) + profile(), "commit")
        for value, attribute, replacement in (
                (resolved, "definitions", ()), (resolved, "catalogue", None),
                (resolved.population, "members", ()), (resolved.population, "allow_empty", True),
                (resolved.population.instances[0], "requirement", "disabled")):
            with self.subTest(attribute=attribute), self.assertRaises(FrozenInstanceError):
                setattr(value, attribute, replacement)
        with self.assertRaises(TypeError):
            resolved.population.instances[0].dimensions[0] = ("os", "windows")

    def test_later_authored_edits_do_not_rewrite_frozen_population(self):
        catalogue = parse_catalogue(gate() + gate("review") + profile())
        original = resolve_profile(catalogue, "commit")
        amended = replace_definition(catalogue, "profile", "commit", metadata={
            "id": "commit", "action": "git.commit", "gates": ["unit", "review"]})
        current = resolve_profile(amended, "commit")
        self.assertEqual(original.catalogue.source, catalogue.source)
        self.assertEqual(original.population.members, ("unit",))
        self.assertEqual(current.population.members, ("review", "unit"))

    def test_catalogue_values_must_match_source_before_resolution(self):
        catalogue = parse_catalogue(gate() + profile())
        for forged in (replace(catalogue, gates=()),
                       replace(catalogue, gates=(replace(catalogue.gates[0], required=False),)),
                       replace(catalogue, profiles=(replace(catalogue.profiles[0], gates=()),)),
                       replace(catalogue, source=gate() + profile(members=()))):
            with self.subTest(forged=forged), self.assertRaises(InvalidRequest):
                resolve_profile(forged, "commit")

    def test_service_and_domain_resolution_return_identical_snapshots(self):
        source = gate(matrix={"os": ["linux", "windows"]}) + profile()
        self.assertEqual(resolve_source(source, "commit"), resolve_profile(parse_catalogue(source), "commit"))
        for value in (None, "not bytes", 1):
            with self.subTest(value=value), self.assertRaises(InvalidRequest):
                resolve_source(value, "commit")


class ProfileQualification(unittest.TestCase):
    def test_binding_uses_authored_dispositions_and_preserves_runtime_facts(self):
        resolved = resolve_source(gate() + gate("review", required=False)
                                  + profile(members=("review", "unit")), "commit")
        original = qualification((("unit", True, "passed"), ("review", False, "failed")))
        bound = bind_profile(resolved, original)
        self.assertEqual(bound.population, resolved.population)
        self.assertEqual(bound.gates, original.gates)
        self.assertEqual(bound.results, original.results)
        self.assertEqual(bound.revision, original.revision)
        self.assertTrue(evaluate(bound).ready)
        prepared = prepare_action(bound, "action", ActionDescriptor("git.commit", "candidate"))
        self.assertEqual(prepared.qualification.population, resolved.population)
        self.assertEqual(prepared.qualification.results, original.results)

    def test_runtime_row_omission_does_not_remove_required_matrix_obligation(self):
        resolved = resolve_source(gate(matrix={"os": ["linux", "windows"]}) + profile(), "commit")
        partial = bind_profile(resolved, qualification((("unit[os=linux]", True, "passed"),)))
        decision = evaluate(partial)
        self.assertFalse(decision.ready)
        self.assertEqual(tuple(item.gate_id for item in decision.gates),
                         ("unit[os=linux]", "unit[os=windows]"))
        missing = decision.gates[1]
        self.assertEqual(decision.profile_id, "commit")
        self.assertEqual(decision.missing_runtime, ("unit[os=windows]",))
        self.assertFalse(decision.empty)
        self.assertEqual(missing.applicability, "missing")
        self.assertFalse(missing.ready)
        with self.assertRaises(NotReady):
            prepare_action(partial, "action", ActionDescriptor("git.commit", "candidate"))
        complete = bind_profile(resolved, qualification((
            ("unit[os=linux]", True, "passed"), ("unit[os=windows]", True, "passed"))))
        self.assertTrue(evaluate(complete).ready)
        prepare_action(complete, "action", ActionDescriptor("git.commit", "candidate"))

    def test_all_missing_required_rows_stay_nonready_even_with_allow_empty(self):
        resolved = resolve_source(gate() + profile(allow_empty=True), "commit")
        bound = bind_profile(resolved, qualification())
        decision = evaluate(bound)
        self.assertFalse(decision.ready)
        self.assertEqual(tuple(item.gate_id for item in decision.gates), ("unit",))
        self.assertEqual(decision.gates[0].applicability, "missing")
        with self.assertRaises(NotReady):
            prepare_action(bound, "action", ActionDescriptor("git.commit", "candidate"))

    def test_checked_template_does_not_supply_a_runtime_result(self):
        resolved = resolve_source(gate(checked=True) + profile(), "commit")
        bound = bind_profile(resolved, qualification())
        self.assertTrue(resolved.definitions[0].template_checked)
        self.assertEqual(bound.results, ())
        self.assertFalse(evaluate(bound).ready)

    def test_disabled_optional_row_is_retained_in_population(self):
        resolved = resolve_source(gate() + gate("review", required=False)
                                  + profile(members=("unit", "review"),
                                            requirements={"review": "disabled"}), "commit")
        bound = bind_profile(resolved, qualification((("unit", True, "passed"),)))
        self.assertEqual(instance_rows(resolved), (("review", "review", (), "disabled"),
                                                   ("unit", "unit", (), "required")))
        decision = evaluate(bound)
        self.assertTrue(decision.ready)
        self.assertEqual(decision.disabled, ("review",))
        self.assertEqual(tuple(item.gate_id for item in decision.gates), ("unit",))
        self.assertEqual(bound.population.members, ("review", "unit"))

    def test_unselected_disabled_or_mismatched_required_runtime_rows_reject(self):
        resolved = resolve_source(gate() + gate("review", required=False)
                                  + profile(members=("unit", "review"),
                                            requirements={"review": "disabled"}), "commit")
        for rows in ((("unit", False, "passed"),), (("unknown", True, "passed"),),
                     (("review", False, "passed"),), (("review", True, "passed"),)):
            with self.subTest(rows=rows), self.assertRaises(InvalidRequest):
                bind_profile(resolved, qualification(rows))

    def test_explicit_empty_policy_controls_empty_profile_readiness(self):
        for allowed in (False, True):
            with self.subTest(allowed=allowed):
                resolved = resolve_source(profile(members=(), allow_empty=allowed), "commit")
                bound = bind_profile(resolved, qualification())
                self.assertEqual(resolved.population.members, ())
                self.assertEqual(resolved.population.instances, ())
                self.assertEqual(bound.allow_empty, allowed)
                decision = evaluate(bound)
                self.assertEqual(decision.ready, allowed)
                self.assertEqual(decision.profile_id, "commit")
                self.assertTrue(decision.empty)
                self.assertEqual(decision.allow_empty, allowed)
                self.assertIn("empty_profile_allowed" if allowed else "empty_profile_forbidden",
                              decision.reasons)
                if allowed:
                    prepare_action(bound, "action", ActionDescriptor("git.commit", "candidate"))
                else:
                    with self.assertRaises(NotReady):
                        prepare_action(bound, "action", ActionDescriptor("git.commit", "candidate"))

    def test_all_disabled_population_also_requires_explicit_empty_policy(self):
        for allowed in (False, True):
            with self.subTest(allowed=allowed):
                resolved = resolve_source(gate(required=False) + profile(
                    requirements={"unit": "disabled"}, allow_empty=allowed), "commit")
                bound = bind_profile(resolved, qualification())
                self.assertEqual(len(bound.population.instances), 1)
                self.assertEqual(bound.population.instances[0].requirement, "disabled")
                decision = evaluate(bound)
                self.assertEqual(decision.ready, allowed)
                self.assertTrue(decision.empty)
                self.assertEqual(decision.disabled, ("unit",))
                self.assertEqual(decision.gates, ())
                self.assertIn("empty_profile_allowed" if allowed else "empty_profile_forbidden",
                              decision.reasons)

    def test_missing_optional_rows_are_visible_without_becoming_required(self):
        resolved = resolve_source(gate(required=False) + profile(), "commit")
        decision = evaluate(bind_profile(resolved, qualification()))
        self.assertTrue(decision.ready)
        self.assertEqual(tuple(item.gate_id for item in decision.gates), ("unit",))
        self.assertEqual(decision.missing_runtime, ("unit",))
        self.assertFalse(decision.empty)
        self.assertEqual(decision.gates[0].applicability, "missing")
        self.assertFalse(decision.gates[0].ready)

    def test_promoted_optional_definition_requires_its_missing_runtime_row(self):
        resolved = resolve_source(gate(required=False) + profile(requirements={"unit": "required"}), "commit")
        self.assertFalse(evaluate(bind_profile(resolved, qualification())).ready)
        with self.assertRaises(InvalidRequest):
            bind_profile(resolved, qualification((("unit", False, "passed"),)))
        self.assertTrue(evaluate(bind_profile(resolved, qualification((("unit", True, "passed"),)))).ready)

    def test_binding_captures_authored_dependency_graphs_without_runtime_rows(self):
        for edge in ("requires", "after", "consumes"):
            source = gate("build") + gate(**{edge: ["build"]}) + profile(members=("build", "unit"))
            with self.subTest(edge=edge):
                resolved = resolve_source(source, "commit")
                bound = bind_profile(resolved, qualification())
                self.assertEqual(bound.graph, resolved.graph)
                self.assertEqual(tuple((item.dependent, item.prerequisite, item.kind)
                                       for item in bound.graph.edges), (("unit", "build", edge),))
                self.assertFalse(evaluate(bound).ready)

    def test_binding_rejects_runtime_edges_not_mapped_from_authored_policy(self):
        resolved = resolve_source(gate("build") + gate() + profile(members=("build", "unit")), "commit")
        baseline = qualification((("build", True, "passed"), ("unit", True, "passed")))
        for edge in ("requires", "after", "consumes"):
            forged = replace(baseline, gates=(baseline.gates[0], replace(baseline.gates[1], **{edge: ("build",)})))
            with self.subTest(edge=edge), self.assertRaises(InvalidRequest):
                bind_profile(resolved, forged)

    def test_binding_revalidates_resolved_snapshot_against_original_catalogue(self):
        resolved = resolve_source(gate() + gate("other") + profile(), "commit")
        alternate = resolve_source(gate() + gate("other") + profile(members=("other",)), "commit")
        for forged in (replace(resolved, definitions=()),
                       replace(resolved, population=alternate.population),
                       replace(resolved, profile=replace(resolved.profile, allow_empty=True))):
            with self.subTest(forged=forged), self.assertRaises(InvalidRequest):
                bind_profile(forged, qualification())

    def test_runtime_empty_permission_cannot_override_authored_policy(self):
        resolved = resolve_source(profile(members=()), "commit")
        with self.assertRaises(InvalidRequest):
            bind_profile(resolved, replace(qualification(), allow_empty=True))

    def test_rebinding_to_changed_population_requires_explicit_policy_refresh(self):
        original = resolve_source(gate() + gate("review") + profile(), "commit")
        current = resolve_source(gate() + gate("review")
                                 + profile(members=("unit", "review")), "commit")
        bound = bind_profile(original, qualification((("unit", True, "passed"),)))
        self.assertEqual(bind_profile(original, bound), bound)
        with self.assertRaises(Conflict):
            bind_profile(current, bound)
        self.assertEqual(bound.population.members, ("unit",))
        self.assertTrue(evaluate(bound).ready)

    def test_preparation_cannot_substitute_another_profile_action(self):
        resolved = resolve_source(gate() + profile(), "commit")
        bound = bind_profile(resolved, qualification((("unit", True, "passed"),)))
        with self.assertRaises(Conflict):
            prepare_action(bound, "action", ActionDescriptor("artifact.publish", "candidate"))

    def test_existing_bound_qualification_is_unchanged_by_later_matrix_edits(self):
        source = gate(matrix={"os": ["linux"]}) + profile()
        original = resolve_source(source, "commit")
        bound = bind_profile(original, qualification((("unit[os=linux]", True, "passed"),)))
        prepared = prepare_action(bound, "action", ActionDescriptor("git.commit", "candidate"))
        expanded = replace_definition(original.catalogue, "gate", "unit", metadata={
            "id": "unit", "matrix": {"os": ["linux", "windows"]}})
        new_policy = resolve_profile(expanded, "commit")
        self.assertEqual(tuple(item.id for item in prepared.qualification.population.instances),
                         ("unit[os=linux]",))
        self.assertEqual(tuple(item.id for item in new_policy.population.instances),
                         ("unit[os=linux]", "unit[os=windows]"))
        self.assertTrue(evaluate(prepared.qualification).ready)
        self.assertFalse(evaluate(bind_profile(new_policy, qualification(
            (("unit[os=linux]", True, "passed"),)))).ready)

    def test_binding_rejects_wrong_value_types_with_application_error(self):
        resolved = resolve_source(gate() + profile(), "commit")
        for left, right in ((None, qualification()), (resolved, None),
                            (resolved.catalogue, qualification()), (resolved, ())):
            with self.subTest(left=left, right=right), self.assertRaises(InvalidRequest):
                bind_profile(left, right)


if __name__ == "__main__":
    unittest.main()
