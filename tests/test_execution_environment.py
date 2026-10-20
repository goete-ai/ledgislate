"""Task 10.03: non-file identities, privacy, real runs and published invalidation.

Expected gate states and dimension names are literal independent expectations.
A successful child is never used as an implicit result selection. Synthetic
secret sentinels are not credentials and must never reach the child or store.
"""

from dataclasses import FrozenInstanceError, replace
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.files.execution import CandidateExecutionSource
from ledgislate.adapters.files.workspace import capture_fileset
from ledgislate.domain.catalogue import InputContract
from ledgislate.domain.candidates import Inventory
from ledgislate.domain.cases import open_case
from ledgislate.domain.codec import decode, encode
from ledgislate.domain.contracts import Gate, Projection, Qualification, evaluate
from ledgislate.domain.coverage import parse_input_policy
from ledgislate.domain.environments import (EnvironmentComparison, EnvironmentDeclarations,
    EnvironmentFact, EnvironmentSnapshot, compare_environment)
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.executions import (CapturePolicy, Command, ExecutionRun, OutputCapture,
                                         claim_execution, finish_execution)
from ledgislate.domain.fingerprints import ProjectionCache, project
from ledgislate.domain.identity import canonical_json, digest_bytes, parse_id
from ledgislate.domain.impact_index import SetIndex, project_indexed
from ledgislate.domain.tickets import issue_ticket, record_ticket_result
from ledgislate.execution import environment as observation_module
from ledgislate.execution import runner
from ledgislate.services.invalidation import gate_projections, refresh_with_policy
from ledgislate.services.policy import create_qualification
from ledgislate.storage.cases import transact
from ledgislate.storage.evidence import read_capture
from test_execution_runner import ExecutionFixture
from test_policy_revisions import gate, profile
from test_storage_files import listing
from platform_support import requires_execution_capture

DECLARATIONS = EnvironmentDeclarations(
    toolchain=(("python", "declared-python-A"),), platform=(("target", "target-A"),),
    runner_flags=(("mode", "strict"),), services=(("database", "service-A"),),
    data=(("corpus", "corpus-A"),))
VARIABLES = (("MODE", "one"),)
DIMENSIONS = (
    "environment:declared:variable:MODE", "environment:declared:toolchain:python",
    "environment:declared:platform:target", "environment:declared:runner:mode",
    "environment:declared:service:database", "environment:declared:data:corpus")
POLICY = parse_input_policy({"schema": 1, "input_sets": {"all": {"include": ["pkg/**"]}}})


def snapshot(declarations=DECLARATIONS, variables=VARIABLES):
    return declarations.snapshot(variables=variables)


def projected(environment, dimensions=DIMENSIONS, *, mode="declared"):
    return project(Inventory((), True), "contract", InputContract(mode=mode,
        sets=("all",) if mode == "declared" else None, context=dimensions),
        sets=POLICY.by_name, candidate_content="same-source", environment=environment)


class EnvironmentValues(unittest.TestCase):
    def test_declarations_sort_round_trip_and_are_not_observations(self):
        declarations = EnvironmentDeclarations(toolchain=(("z", "last"), ("a", "first")))
        self.assertEqual(declarations.toolchain, (("a", "first"), ("z", "last")))
        for value in (declarations, snapshot(), EnvironmentComparison(matched=(DIMENSIONS[0],))):
            self.assertEqual(decode(encode(value)), value)
        with self.assertRaises(FrozenInstanceError):
            declarations.toolchain = ()
        self.assertTrue(all(f.dimension.startswith("environment:declared:") for f in snapshot().facts))

    def test_literal_hash_binds_claim_method_and_namespace_not_its_truth(self):
        name = "environment:declared:toolchain:python"
        fact = EnvironmentFact(name, "claimed-version", "declaration_v1")
        raw = json.dumps(["ledgislate.environment-fact.v1", name, "declaration_v1", "claimed-version"],
                         separators=(",", ":"), ensure_ascii=False).encode()
        self.assertEqual(fact.identity, "sha256:" + hashlib.sha256(raw).hexdigest())
        observed = EnvironmentFact("environment:observed:toolchain:python", "claimed-version", "probe_v1")
        self.assertNotEqual(fact.identity, observed.identity)
        self.assertNotEqual(observed.identity, replace(observed, method="probe_v2").identity)

    def test_missing_material_values_make_all_projection_modes_incomplete(self):
        missing = "environment:observed:service:database"
        for mode in ("declared", "candidate", "artifact"):
            with self.subTest(mode=mode):
                value = projected(snapshot(), (missing,), mode=mode)
                self.assertFalse(value.complete)
                self.assertNotIn("context:" + missing, dict(value.entries))
                self.assertEqual(compare_environment(value, (missing,), snapshot()).unknown, (missing,))

    def test_empty_variable_is_known_and_not_equivalent_to_missing(self):
        empty = snapshot(variables=(("MODE", ""),))
        present = projected(empty, (DIMENSIONS[0],))
        absent = projected(snapshot(variables=()), (DIMENSIONS[0],))
        self.assertTrue(present.complete)
        self.assertFalse(absent.complete)
        self.assertNotEqual(present, absent)

    def test_secret_declarations_are_removed_before_any_value_digest(self):
        sentinel = "synthetic-value-never-store-8261"
        value = EnvironmentDeclarations(
            services=(("api_token", sentinel), ("database", "version")),
            data=(("opaque", sentinel),), redacted=("data:opaque",))
        facts = value.snapshot()
        stored = canonical_json(encode(value)) + canonical_json(encode(facts))
        self.assertNotIn(sentinel.encode(), stored)
        self.assertNotIn(hashlib.sha256(sentinel.encode()).hexdigest().encode(), stored)
        self.assertEqual(value.services, (("database", "version"),))
        self.assertEqual(value.data, ())
        self.assertEqual({f.limitation for f in facts.facts if f.value is None}, {"redacted"})
        self.assertFalse(projected(facts, ("environment:declared:data:opaque",)).complete)
        self.assertEqual(value, decode(encode(value)))
        changed_secret = EnvironmentDeclarations(services=(("api_token", "another-discarded-value"),
            ("database", "version")), redacted=("data:opaque",))
        self.assertEqual(value, changed_secret)

    def test_direct_secret_fact_redaction_has_no_equality_identity(self):
        fact = EnvironmentFact("environment:observed:variable:ACCESS_TOKEN", "not-a-credential", "launch_environment_v1")
        self.assertEqual((fact.value, fact.limitation, fact.identity), (None, "redacted", None))
        self.assertEqual(decode(encode(fact)), fact)

    def test_context_cannot_inject_untyped_environment_identities(self):
        with self.assertRaisesRegex(InvalidRequest, "typed EnvironmentSnapshot"):
            project(Inventory((), True), "contract", InputContract(), sets={},
                    candidate_content="source", context=((DIMENSIONS[0], "forged"),))
        with self.assertRaisesRegex(InvalidRequest, "EnvironmentSnapshot"):
            projected({"toolchain": "not-a-snapshot"})

    def test_values_reject_ambiguous_names_whitelist_and_false_provenance(self):
        fact = EnvironmentFact("environment:observed:platform:system", "OS", "runtime_platform_v1")
        invalid = (
            lambda: EnvironmentDeclarations(toolchain=(("x", "one"), ("x", "two"))),
            lambda: EnvironmentDeclarations(toolchain=[("x", "one")]),
            lambda: EnvironmentDeclarations(data=(("x", 12),)),
            lambda: EnvironmentDeclarations(redacted=("unknown:name",)),
            lambda: EnvironmentDeclarations(redacted=("data:x", "data:x")),
            lambda: EnvironmentFact("environment:unknown:platform:os", "x", "probe"),
            lambda: EnvironmentFact("environment:observed:platform:os", "x", "declaration_v1"),
            lambda: EnvironmentFact("environment:declared:platform:os", "x", "observed_v1"),
            lambda: EnvironmentFact("environment:declared:platform:os", None, "declaration_v1"),
            lambda: EnvironmentFact("environment:declared:platform:os", "x", "declaration_v1", "unknown"),
            lambda: EnvironmentSnapshot((fact, fact)),
            lambda: EnvironmentSnapshot([fact]),
            lambda: EnvironmentSnapshot(whitelist=("MODE", "MODE")),
            lambda: EnvironmentSnapshot(whitelist=("PASSWORD",)),
            lambda: EnvironmentSnapshot((EnvironmentFact(DIMENSIONS[0], "one", "declaration_v1"),)),
            lambda: EnvironmentComparison(matched=(DIMENSIONS[0],), changed=(DIMENSIONS[0],)),
        )
        for factory in invalid:
            with self.subTest(factory=factory), self.assertRaises(InvalidRequest):
                factory()

    def test_index_and_cache_preserve_selected_dimensions_and_unknowns(self):
        cache, indexed_cache = ProjectionCache({}), {}
        inventory = Inventory((), True)
        index = SetIndex.build(inventory, POLICY.by_name)
        contract = InputContract("declared", ("all",), DIMENSIONS)
        values = (snapshot(), snapshot(variables=(("MODE", "two"),)),
                  snapshot(replace(DECLARATIONS, toolchain=(("python", "B"),))),
                  snapshot(replace(DECLARATIONS, services=())), None)
        results = []
        for environment in values + values[::-1]:
            plain = project(inventory, "contract", contract, sets=POLICY.by_name, environment=environment)
            cached = cache.get(inventory, "contract", contract, sets=POLICY.by_name, environment=environment)
            indexed = project_indexed(index, "contract", contract, sets=POLICY.by_name,
                                       environment=environment, cache=indexed_cache)
            self.assertEqual((cached, indexed), (plain, plain))
            results.append(plain)
        self.assertEqual(len(set(results)), len(values))
        unrelated = snapshot(replace(DECLARATIONS, data=DECLARATIONS.data + (("unused", "new"),)))
        self.assertEqual(projected(snapshot()), projected(unrelated))
        # An observed value with the same text is not a missing declared one.
        claim = snapshot(replace(DECLARATIONS, toolchain=()))
        observed = EnvironmentFact("environment:observed:toolchain:python", "declared-python-A", "probe_v1")
        self.assertFalse(projected(replace(claim, facts=claim.facts + (observed,))).complete)

    def test_mixed_changed_unknown_comparison_retains_both_reasons(self):
        actual = snapshot(replace(DECLARATIONS, services=()), (("MODE", "changed"),))
        result = compare_environment(projected(snapshot()), DIMENSIONS, actual)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.changed, (DIMENSIONS[0],))
        self.assertEqual(result.unknown, (DIMENSIONS[4],))
        self.assertEqual(set(result.matched), set(DIMENSIONS) - {DIMENSIONS[0], DIMENSIONS[4]})


class BoundFixture(ExecutionFixture):
    def open_bound(self, candidate, environment=None, *, dimensions=DIMENSIONS):
        environment = snapshot() if environment is None else environment
        source = (gate("check", inputs={"mode": "declared", "sets": ["all"], "context": list(dimensions)})
                  + gate("source", inputs={"mode": "candidate"}) + profile(("check", "source")))
        case_id, ticket_id = self.fresh_id("qualification"), self.fresh_id("ticket")
        q = create_qualification(Qualification(str(case_id), candidate.admitted(), "unfrozen",
            (Gate("check", 0, Projection()), Gate("source", 0, Projection()))), source, "commit")

        def change(book):
            book = open_case(book, q, "none:environment-" + str(case_id), case_id=case_id)
            case = replace(book.get(case_id), candidates=(candidate,))
            projections = dict(gate_projections(case, candidate, POLICY, environment=environment))
            case = replace(case, qualification=replace(case.qualification, gates=tuple(
                replace(g, projection=projections[g.id]) for g in case.qualification.gates)))
            book = self.with_case(book, case)
            return issue_ticket(book, case_id, "check", ticket_id=ticket_id, request="issue-env")[0]

        book = self.publish(change)
        return case_id, next(t for t in book.get(case_id).tickets if t.id == ticket_id)

    def execute_bound(self, case_id, ticket, *, declarations=DECLARATIONS, variables=VARIABLES,
                      code="print('observed')", workspace=None, destination=None):
        command = self.script(code, environment=variables)
        options = {"workspace": workspace, "require_immutable": False} if workspace is not None else {
            "destination": destination or self.destination()}
        return self.ledger.run_candidate(self.root, case_id, ticket.id, command,
                                          environment=declarations, **options)

    def pass_bound(self, case_id, ticket):
        def change(book):
            book = record_ticket_result(book, case_id, ticket.id, result_id="env-result", outcome="passed")
            book, source_ticket = issue_ticket(book, case_id, "source", ticket_id=self.fresh_id("ticket"),
                                               request="source-ticket")
            return record_ticket_result(book, case_id, source_ticket.id, result_id="source-result", outcome="passed")
        self.publish(change)

    def refresh_environment(self, case_id, work, environment):
        candidate = capture_fileset(self.fresh_id("candidate"), work, ("pkg",), store=self.root)
        return self.publish(lambda book: refresh_with_policy(book, case_id, candidate, POLICY,
            expected_revision=book.get(case_id).qualification.revision, environment=environment)).get(case_id)

    def output_bytes(self, output):
        record = read_capture(self.root, parse_id(output.capture_id, "capture"))
        self.assertEqual((str(record.object), record.size), (output.object_id, output.size))
        return (self.root.path / "objects" / record.object.algorithm / record.object.hex).read_bytes()

    def states(self, case_id):
        return {row.gate_id: row.applicability for row in evaluate(
            self.ledger.load_cases(self.root).get(case_id).qualification).gates}


class PublishedEnvironment(BoundFixture):
    def test_each_declared_dimension_invalidates_without_any_source_change(self):
        work, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate)
        self.pass_bound(case_id, ticket)
        self.assertEqual(self.states(case_id), {"check": "current", "source": "current"})
        changes = (
            snapshot(variables=(("MODE", "two"),)),
            snapshot(replace(DECLARATIONS, toolchain=(("python", "declared-python-B"),))),
            snapshot(replace(DECLARATIONS, platform=(("target", "target-B"),))),
            snapshot(replace(DECLARATIONS, runner_flags=(("mode", "relaxed"),))),
            snapshot(replace(DECLARATIONS, services=(("database", "service-B"),))),
            snapshot(replace(DECLARATIONS, data=(("corpus", "corpus-B"),))),
        )
        for changed in changes:
            with self.subTest(environment=changed):
                case = self.refresh_environment(case_id, work, changed)
                self.assertEqual(case.candidates[-1].content_id, candidate.content_id)
                self.assertEqual(self.states(case_id), {"check": "stale", "source": "current"})
                self.assertEqual({r.candidate_id for r in case.qualification.results}, {str(candidate.id)})
                self.assertEqual(case.tickets[0], ticket)
                self.refresh_environment(case_id, work, snapshot())
                self.assertEqual(self.states(case_id), {"check": "current", "source": "current"})

    def test_missing_or_redacted_dimensions_invalidate_as_unknown_not_equal(self):
        work, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate)
        self.pass_bound(case_id, ticket)
        missing = (snapshot(variables=()), snapshot(replace(DECLARATIONS, toolchain=())),
                   snapshot(replace(DECLARATIONS, services=())),
                   snapshot(replace(DECLARATIONS, data=(), redacted=("data:corpus",))), None)
        for environment in missing:
            with self.subTest(environment=environment):
                self.refresh_environment(case_id, work, environment)
                self.assertEqual(self.states(case_id), {"check": "unknown", "source": "current"})
                self.refresh_environment(case_id, work, snapshot())
                self.assertEqual(self.states(case_id), {"check": "current", "source": "current"})

    def test_undeclared_dimensions_do_not_invalidate_a_source_only_contract(self):
        work, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate, dimensions=())
        self.pass_bound(case_id, ticket)
        self.refresh_environment(case_id, work, snapshot(replace(DECLARATIONS, services=())))
        self.assertEqual(self.states(case_id), {"check": "current", "source": "current"})
        self.assertEqual(ticket.environment_dimensions, ())


class EnvironmentExecution(BoundFixture):
    @requires_execution_capture
    def test_real_run_records_declarations_and_separate_runner_observations(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate)
        run = self.execute_bound(case_id, ticket, code="import os; print(os.environ['MODE'])")
        self.assertEqual((run.state, run.returncode), ("finished", 0))
        self.assertEqual(self.output_bytes(run.stdout), b"one\n")
        self.assertEqual(run.environment_binding.status, "matched")
        self.assertEqual(set(run.environment_binding.matched), set(DIMENSIONS))
        self.assertEqual(ticket.environment_dimensions, tuple(sorted(DIMENSIONS)))
        facts = {f.dimension: f for f in run.environment_snapshot.facts}
        self.assertEqual(facts["environment:declared:service:database"].value, "service-A")
        self.assertNotIn("environment:observed:service:database", facts)
        self.assertNotIn("environment:observed:toolchain:python", facts)
        self.assertEqual(facts["environment:observed:toolchain:runner_python"].value, platform.python_version())
        self.assertEqual(facts["environment:observed:platform:system"].value, platform.system())
        self.assertEqual(facts["environment:observed:variable:MODE"].method, "launch_environment_v1")
        self.assertEqual(facts["environment:observed:runner:version"].value, "3")
        self.assertEqual(facts["environment:observed:runner:timeout_ms"].value, "300000")
        self.assertEqual(facts["environment:observed:executable:path"].value, run.executable)
        self.assertEqual(run.environment_snapshot.whitelist, ("MODE",))
        self.assertEqual(decode(encode(run)), run)
        self.assertEqual(self.ledger.load_cases(self.root).get(case_id).executions[-1], run)
        self.assertEqual(self.states(case_id), {"check": "missing", "source": "missing"})

    @requires_execution_capture
    def test_changed_variable_and_toolchain_are_classified_even_when_child_exits_zero(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate)
        run = self.execute_bound(case_id, ticket, variables=(("MODE", "two"),),
                                 declarations=replace(DECLARATIONS, toolchain=(("python", "other"),)))
        self.assertEqual((run.state, run.returncode, run.source_binding), ("finished", 0, "matched"))
        self.assertEqual(run.environment_binding.status, "changed")
        self.assertEqual(set(run.environment_binding.changed), {DIMENSIONS[0], DIMENSIONS[1]})
        self.assertEqual(run.ticket, ticket)
        self.assertEqual(self.ledger.load_cases(self.root).get(case_id).qualification.results, ())

    @requires_execution_capture
    def test_missing_tool_service_and_observed_service_stay_unknown(self):
        _, candidate = self.snapshot()
        required = DIMENSIONS + ("environment:observed:service:database",)
        case_id, ticket = self.open_bound(candidate, dimensions=required)
        run = self.execute_bound(case_id, ticket,
                                 declarations=replace(DECLARATIONS, toolchain=(), services=()))
        self.assertEqual((run.state, run.returncode), ("finished", 0))
        self.assertEqual(set(run.environment_binding.unknown), {DIMENSIONS[1], DIMENSIONS[4], required[-1]})
        self.assertEqual(run.environment_binding.status, "unknown")

    @requires_execution_capture
    def test_known_actual_value_cannot_fill_an_unknown_original_ticket(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate, snapshot(replace(DECLARATIONS, services=())))
        run = self.execute_bound(case_id, ticket)
        self.assertFalse(ticket.projection.complete)
        self.assertIn(DIMENSIONS[4], dict(run.environment_snapshot.context))
        self.assertEqual(run.environment_binding.unknown, (DIMENSIONS[4],))
        self.assertEqual(run.environment_binding.status, "unknown")

    @requires_execution_capture
    def test_ambient_variables_are_neither_forwarded_nor_captured(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate)
        with mock.patch.dict(os.environ, {"UNREQUESTED": "ambient-sentinel-782", "API_TOKEN": "unused-785"}):
            run = self.execute_bound(case_id, ticket, code=(
                "import os,json; print(json.dumps([os.environ.get('UNREQUESTED'), os.environ.get('API_TOKEN')]))"))
        self.assertEqual(json.loads(self.output_bytes(run.stdout)), [None, None])
        raw = canonical_json(encode(run))
        for value in (b"ambient-sentinel-782", b"unused-785"):
            self.assertNotIn(value, raw)
        self.assertNotIn("UNREQUESTED", run.environment_snapshot.whitelist)

    @requires_execution_capture
    def test_secret_values_never_reach_child_requests_receipts_or_their_hashes(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate)
        sentinel = "synthetic-secret-not-a-credential-34912"
        command = self.script("import os,json; print(json.dumps([os.environ.get('API_TOKEN'), "
                              "os.environ.get('OPAQUE'), os.environ.get('MODE')]))",
            base_environment=(("API_TOKEN", sentinel), ("MODE", "base")),
            environment=(("API_TOKEN", "overlay-" + sentinel), ("OPAQUE", sentinel), ("MODE", "one")),
            redacted_environment=("OPAQUE",))
        declarations = replace(DECLARATIONS, services=DECLARATIONS.services + (("password", sentinel),))
        run = self.ledger.run_candidate(self.root, case_id, ticket.id, command,
                                         environment=declarations, destination=self.destination())
        self.assertEqual(json.loads(self.output_bytes(run.stdout)), [None, None, "one"])
        self.assertEqual(run.command.redacted_environment, ("API_TOKEN", "OPAQUE"))
        self.assertEqual(run.environment_snapshot.whitelist, ("MODE",))
        self.assertEqual(run.environment_binding.status, "matched")
        redacted = [f for f in run.environment_snapshot.facts if f.limitation == "redacted"]
        self.assertEqual(len(redacted), 5)  # declared/launch variables plus service password
        forbidden = (sentinel.encode(), ("overlay-" + sentinel).encode(),
                     hashlib.sha256(sentinel.encode()).hexdigest().encode())
        for path in self.root.path.rglob("*"):
            if path.is_file():
                raw = path.read_bytes()
                for value in forbidden:
                    self.assertNotIn(value, raw, str(path))

    def test_ticket_secret_names_are_refused_without_publication(self):
        _, candidate = self.snapshot()
        case_id, _ = self.open_bound(candidate)
        before = listing(self.root.path)
        with self.assertRaisesRegex(InvalidRequest, "secret-named"):
            self.publish(lambda book: issue_ticket(book, case_id, "check", ticket_id=self.fresh_id("ticket"),
                request="private", environment=(("TOKEN", "synthetic-not-credential"),))[0])
        self.assertEqual(listing(self.root.path), before)

    def test_caller_cannot_supply_observed_values_to_the_runner(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate)
        before, destination = listing(self.root.path), self.destination()
        with self.assertRaisesRegex(InvalidRequest, "not supplied observations"):
            self.ledger.run_candidate(self.root, case_id, ticket.id, self.script("pass"),
                                       environment=snapshot(), destination=destination)
        self.assertFalse(destination.exists())
        self.assertEqual(listing(self.root.path), before)

    @requires_execution_capture
    def test_terminal_retry_does_not_observe_or_rebind_environment(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate)
        destination = self.destination()
        first = self.execute_bound(case_id, ticket, destination=destination)
        shutil.rmtree(destination)
        before = listing(self.root.path)
        with mock.patch.object(runner, "observe_environment", side_effect=AssertionError("must not observe")):
            self.assertEqual(self.execute_bound(case_id, ticket, destination=destination), first)
            with self.assertRaises(Conflict):
                self.execute_bound(case_id, ticket, destination=destination,
                                   declarations=replace(DECLARATIONS, services=(("database", "new"),)))
        self.assertEqual(listing(self.root.path), before)
        self.assertFalse(destination.exists())

    @requires_execution_capture
    def test_stored_environment_cannot_disagree_with_receipt(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate)
        run = self.execute_bound(case_id, ticket)
        with self.assertRaisesRegex(InvalidRequest, "runner-issued receipt"):
            replace(run, environment_snapshot=snapshot(variables=(("MODE", "changed"),)))
        with self.assertRaisesRegex(InvalidRequest, "retained snapshot"):
            replace(run, environment_snapshot=None)

    @requires_execution_capture
    def test_workspace_drift_and_environment_changes_remain_separate_facts(self):
        work, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate)
        run = self.execute_bound(case_id, ticket, workspace=work, code=(
            "from pathlib import Path; Path('pkg/input.txt').write_text('changed')"))
        self.assertEqual((run.state, run.returncode), ("finished", 0))
        self.assertEqual((run.source_binding, run.environment_binding.status), ("changed", "matched"))
        self.assertEqual(run.inputs.consistency, "observation")
        self.assertEqual(run.drift, ("pkg/input.txt",))
        self.assertEqual(self.ledger.load_cases(self.root).get(case_id).qualification.results, ())

    @requires_execution_capture
    def test_equal_workspace_endpoints_do_not_claim_no_transient_edit(self):
        work, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate)
        run = self.execute_bound(case_id, ticket, workspace=work, code=(
            "from pathlib import Path; p=Path('pkg/input.txt'); old=p.read_bytes(); "
            "p.write_bytes(b'transient'); assert p.read_bytes()!=old; p.write_bytes(old)"))
        self.assertEqual((run.source_binding, run.environment_binding.status), ("matched", "matched"))
        self.assertEqual(run.drift, ())
        self.assertEqual(run.inputs.consistency, "observation")

    @requires_execution_capture
    def test_unavailable_workspace_after_inventory_is_unknown_not_clean(self):
        work, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate)
        run = self.execute_bound(case_id, ticket, workspace=work, code="import os; os.mkfifo('pkg/pipe')")
        self.assertEqual(run.returncode, 0)
        self.assertFalse(run.after.complete)
        self.assertEqual((run.source_binding, run.environment_binding.status), ("unknown", "matched"))
        self.assertEqual(run.inputs.consistency, "observation")

    @requires_execution_capture
    def test_observed_supervisor_flags_change_only_their_selected_projection(self):
        _, candidate = self.snapshot()
        command = self.script("pass", environment=VARIABLES)
        options = dict(runner_version="3", mode="private", require_immutable=True, executable=sys.executable)
        first = observation_module.observe_environment(command, DECLARATIONS, capture_policy=CapturePolicy(), **options)
        newer = observation_module.observe_environment(command, DECLARATIONS,
            capture_policy=CapturePolicy(timeout_ms=1234), **options)
        name = "environment:observed:runner:timeout_ms"
        self.assertNotEqual(projected(first, (name,)), projected(newer, (name,)))
        self.assertEqual(projected(first), projected(newer))
        case_id, ticket = self.open_bound(candidate, first, dimensions=(name,))
        run = self.ledger.run_candidate(self.root, case_id, ticket.id, command,
            destination=self.destination(), environment=DECLARATIONS, capture_policy=CapturePolicy(timeout_ms=1234))
        self.assertEqual(run.environment_binding.changed, (name,))

    def test_historical_v2_retry_stays_environment_unknown_without_running(self):
        # A literal stored fixture, not evidence of a real historical invocation.
        _, candidate = self.snapshot()
        case_id, ticket = self.open_bound(candidate)
        command, destination, policy = self.script("raise AssertionError('no rerun')"), self.destination(), CapturePolicy()
        inputs = CandidateExecutionSource(self.root).prepare(candidate, destination)
        request = canonical_json({"schema": 1, "runner": "2", "qualification": str(case_id),
            "ticket": str(ticket.id), "command": {k: v for k, v in encode(command).items()
                                                    if k != "redacted_environment"},
            "mode": "private", "location": str(destination), "require_immutable": True,
            "capture_policy": encode(policy)})
        started = ExecutionRun(ticket, command, str(digest_bytes(request)), inputs, 1,
                               capture_policy=policy, output_capture="pending")
        transact(self.root, runner._operation(ticket.id, "claim"), request,
                 lambda book: claim_execution(book, case_id, started))
        def absent(stream):
            return OutputCapture(stream, None, None, 0, 0, False, False, False, False, "fixture launch error")
        terminal = replace(started, state="launch_failed", ended_at=2, error="fixture launch error",
                           after=inputs.inventory, output_capture="incomplete", stdout=absent("stdout"), stderr=absent("stderr"))
        transact(self.root, runner._operation(ticket.id, "finish"), request,
                 lambda book: finish_execution(book, case_id, terminal))
        shutil.rmtree(destination)
        with mock.patch.object(runner, "observe_environment", side_effect=AssertionError("no upgrade")):
            replay = self.ledger.run_candidate(self.root, case_id, ticket.id, command,
                                                destination=destination, capture_policy=policy)
            self.assertEqual(replay, terminal)
            self.assertIsNone(replay.environment_snapshot)
            self.assertEqual(set(replay.environment_binding.unknown), set(DIMENSIONS))
            with self.assertRaises(Conflict):
                self.ledger.run_candidate(self.root, case_id, ticket.id, command, destination=destination,
                                            environment=DECLARATIONS)
        self.assertFalse(destination.exists())


if __name__ == "__main__":
    unittest.main()
