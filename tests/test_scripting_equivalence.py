"""Reference-operation replay across services, public Python and JSON adapters.

The independent model stores only literal result selections, consumed IDs and
epoch counters. It never calls production evaluators or transition functions to
derive expectations. Every replay also compares the complete persistent state,
public snapshots, provenance, receipts and history without normalizing identities.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import hashlib
from pathlib import Path
import random
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if (ROOT / "src" / "ledgislate").is_dir():
    sys.path.insert(0, str(ROOT / "src"))

from ledgislate.api import v1 as api
from ledgislate.domain.errors import LedgislateError
from ledgislate.domain.identity import TypedID, canonical_json, parse_id
from ledgislate.domain.readiness import assess
from ledgislate.domain.satisfaction import Decision, decide
from ledgislate.storage import cases as case_storage
from ledgislate.storage.publication import read_root
from ledgislate.wiring import FileLedger
from scripting_equivalence import (CLOCK, CONSUMES, GATES, INTERFACES, REQUIRES,
                                   cli, dispatch, fixed_sources, make_fixture,
                                   observe, record, reset, tree_digest)


def result_id(request, index):
    return "result:" + hashlib.sha256(f"{request}#{index}".encode()).hexdigest()[:32]


class ReferenceCase:
    """Scalar oracle; all source bytes and frozen policies remain unchanged."""

    def __init__(self, candidate):
        self.candidate = candidate
        self.revision = 0
        self.epochs = dict.fromkeys(GATES, 0)
        self.selected = dict.fromkeys(GATES)
        self.results = []
        self.resets = []

    def apply(self, request_id, index, operation):
        if operation["op"] == "reset":
            for gate in operation["gates"]:
                self.epochs[gate] += 1
                self.selected[gate] = None
            self.revision += 1
            self.resets.append((operation["reason"],
                                sorted((g, self.epochs[g]) for g in operation["gates"]),
                                self.revision))
            return
        gate = operation["gate"]
        identity = result_id(request_id, index)
        row = {"id": identity, "gate": gate, "epoch": self.epochs[gate],
               "outcome": operation["outcome"], "candidate": self.candidate,
               "consumed": [(name, self.selected[name], self.epochs[name])
                            for name in CONSUMES.get(gate, ())],
               "origin": "imported_report" if "import" in operation else "manual_assertion",
               "claims": operation.get("import"), "actor": operation["actor"],
               "evidence": operation["evidence"]}
        self.results.append(row)
        self.selected[gate] = identity
        self.revision += 1

    def states(self):
        records = {r["id"]: r for r in self.results}
        rows = {}

        def state(name):
            if name in rows:
                return rows[name]
            selected = self.selected[name]
            result = records.get(selected)
            outcome = None if result is None else result["outcome"]
            applicability = "missing" if result is None else "current"
            if result is not None:
                for gate, original, epoch in result["consumed"]:
                    if (self.selected[gate], self.epochs[gate]) != (original, epoch) \
                            or state(gate)[3] != "current":
                        applicability = "stale"
            ready = applicability == "current" and outcome == "passed"
            for gate in (*CONSUMES.get(name, ()), *REQUIRES.get(name, ())):
                ready = ready and state(gate)[4]
            rows[name] = (self.epochs[name], selected, outcome, applicability, ready)
            return rows[name]

        for name in GATES:
            state(name)
        return rows


class SemanticEquivalence(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate equivalence ")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.seed = make_fixture(self.base)
        self.fixtures = {}
        for interface in INTERFACES:
            state = self.base / interface
            shutil.copytree(self.seed.state, state)
            self.fixtures[interface] = replace(self.seed, state=state)
        self.models = {name: ReferenceCase(self.seed.snapshot(name).candidate.id)
                       for name in self.seed.qualifications}
        self.sequence = 2  # The two real seed begin publications.
        self.receipts = {}

    def assert_model(self, fixture):
        engine = FileLedger()
        root = engine.admit_root(str(fixture.state))
        book = engine.load_cases(root)
        for identity, model in self.models.items():
            value = fixture.snapshot(identity)
            states = model.states()
            self.assertEqual(value.revision, model.revision)
            self.assertEqual(value.candidate.id, model.candidate)
            self.assertEqual((value.candidate_epoch, value.policy_epoch), (1, 0))
            self.assertTrue(value.candidate.complete)
            self.assertEqual({g.id: (g.epoch, g.selected, g.outcome, g.applicability, g.ready)
                              for g in value.gates}, states)
            self.assertEqual(value.ready, all(row[4] for row in states.values()))
            self.assertEqual([(r.id, r.gate, r.epoch, r.outcome, r.candidate, r.provenance,
                               r.current) for r in value.results],
                             [(r["id"], r["gate"], r["epoch"], r["outcome"], r["candidate"],
                               r["origin"], model.selected[r["gate"]] == r["id"]
                               and states[r["gate"]][3] == "current"
                               and r["outcome"] == "passed") for r in model.results])
            case = book.get(parse_id(identity, "qualification"))
            self.assertEqual([(event.reason, sorted(event.epochs), event.revision)
                              for event in case.qualification.reset_events], model.resets)
            self.assertEqual([str(ticket.id) for ticket in case.tickets],
                             ["tkt_" + r["id"].split(":", 1)[1] for r in model.results])
            self.assertEqual([[(s.gate_id, s.result_id, s.epoch) for s in result.consumed]
                              for result in case.qualification.results],
                             [r["consumed"] for r in model.results])
            for stored, expected in zip(case.evidence, model.results):
                claims = expected["claims"]
                self.assertEqual((stored.origin.kind, stored.origin.actor,
                                  stored.origin.claimed_run, stored.origin.claimed_candidate,
                                  stored.origin.claimed_epoch, stored.origin.execution),
                                 (expected["origin"], expected["actor"],
                                  None if claims is None else claims["run"],
                                  None if claims is None else claims.get("candidate"),
                                  None if claims is None else claims["epoch"], None))
                self.assertEqual(len(stored.evidence), len(expected["evidence"]))
                for attachment, declared in zip(stored.evidence, expected["evidence"]):
                    self.assertEqual((attachment.kind, attachment.availability),
                                     ("message", "owned_original"))
                    digest = "sha256:" + hashlib.sha256(declared["message"].encode()).hexdigest()
                    self.assertEqual(engine.evidence_object(root, attachment.capture), digest)

    def publish(self, request_id, *operations):
        fixture = self.fixtures["service"]
        request = fixture.request(request_id, *operations)
        expected = deepcopy(self.models)
        for index, operation in enumerate(operations):
            expected[operation["qualification"]].apply(request_id, index, operation)
        previews, receipts, states = [], [], []
        for interface, fixture in self.fixtures.items():
            with self.subTest(interface=interface, request=request_id):
                before = tree_digest(fixture.state)
                with fixed_sources(request_id):
                    preview = dispatch(interface, fixture.state, request, preview=True)
                self.assertEqual(tree_digest(fixture.state), before, "preview wrote state")
                previews.append(preview)
                self.assertEqual({row["qualification"]: row["ready"]
                                  for row in preview["readiness"]},
                                 {name: all(row[4] for row in expected[name].states().values())
                                  for name in request["expected"]})
                with fixed_sources(request_id):
                    receipt = dispatch(interface, fixture.state, request,
                                       expected_preview=preview["fingerprint"])
                self.assertEqual(receipt["state"], "published")
                self.assertEqual(receipt["sequence"], self.sequence + 1)
                generation = "gen_" + hashlib.sha256(f"batch:{request_id}".encode()).hexdigest()[:32]
                self.assertEqual(receipt["generation"], generation)
                self.assertEqual(receipt["effects"], preview["effects"])
                self.assertEqual(receipt["fingerprint"], preview["fingerprint"])
                receipts.append(receipt)
                states.append(observe(fixture.state))
        self.assertEqual(previews[1:], previews[:1] * 2)
        self.assertEqual(receipts[1:], receipts[:1] * 2)
        self.assertEqual(states[1:], states[:1] * 2)
        self.models = expected
        self.sequence += 1
        for fixture in self.fixtures.values():
            self.assert_model(fixture)
        self.receipts[request_id] = (request, receipts[0])
        return receipts[0]

    def passes(self, request, gates=GATES, *, qualification=None):
        case = qualification or self.seed.case
        return [record(case, gate, message=f"Synthetic {request} assertion for {gate}")
                for gate in gates]

    def test_reference_replay_preserves_identities_reset_edges_and_provenance(self):
        case = self.seed.case
        self.publish("initial-pass", *self.passes("initial-pass"))
        self.publish("integration-reset", reset(case, "integration", epochs={"integration": 0}))
        # Literal witnesses independently distinguish the three edge kinds.
        expected = self.models[case].states()
        self.assertEqual({name: (row[0], row[3], row[4]) for name, row in expected.items()}, {
            "unit": (0, "current", True), "integration": (1, "missing", False),
            "package": (0, "stale", False), "sign": (0, "stale", False),
            "smoke": (0, "current", False), "publish": (0, "stale", False),
            "ordered": (0, "current", True)})
        self.publish("integration-new", *self.passes("integration-new", ("integration",)))
        self.assertEqual(self.models[case].states()["package"][3], "stale")
        self.publish("recertify", *self.passes("recertify", ("package", "sign", "publish")))
        self.publish("unit-failure", record(case, "unit", outcome="failed"))
        self.publish("unit-new", *self.passes("unit-new", ("unit", "publish")))
        self.publish("after-only-reset", reset(case, "smoke"))
        self.assertEqual(self.models[case].states()["publish"][3:], ("current", True))
        self.publish("smoke-new", *self.passes("smoke-new", ("smoke",)))
        self.publish("cross-case", reset(case, "unit"),
                     *self.passes("cross-case", ("unit", "publish")),
                     record(self.seed.other, "unit", outcome="interrupted"))
        imported = {"run": "external-run-original", "candidate": self.models[case].candidate,
                    "epoch": 1}
        self.publish("imported-pass", record(case, "integration", message="External synthetic report",
                                             imported=imported),
                     *self.passes("imported-pass", ("package", "sign", "publish")))
        # Seed retained in the witness: choices broaden ordering, not expectations.
        randomizer = random.Random(906)
        for index in range(8):
            gate = randomizer.choice(("unit", "integration", "ordered", "smoke"))
            action = randomizer.choice(("reset", "failed", "interrupted", "not_run"))
            operation = (reset(case, gate) if action == "reset"
                         else record(case, gate, outcome=action))
            self.publish(f"seed-906-{index}-{action}", operation)
            self.publish(f"seed-906-{index}-recover", *self.passes(f"recover-{index}"))
        self.assertTrue(self.fixtures["python"].snapshot().ready)
        # Replaying the oldest body after later revisions returns its original
        # generation and effects; it neither re-executes nor inspects new inputs.
        original, receipt = self.receipts["initial-pass"]
        for interface, fixture in self.fixtures.items():
            before = tree_digest(fixture.state)
            with fixed_sources("must-not-be-consumed"):
                replay = dispatch(interface, fixture.state, original)
            self.assertEqual(replay, {**receipt, "state": "replayed"})
            self.assertEqual(tree_digest(fixture.state), before)

    def test_rejected_mixed_requests_share_categories_and_publish_nothing(self):
        case = self.seed.case
        self.publish("valid-before-errors", *self.passes("valid-before-errors"))
        fixture = self.fixtures["service"]
        snapshot = fixture.snapshot()
        revision = snapshot.revision
        cases = [
            ("unknown-last-gate", "invalid_request", fixture.request("bad-gate",
                reset(case, "unit"), record(case, "unknown", outcome="failed"))),
            ("stale-revision", "conflict", fixture.request("stale-revision", reset(case, "unit"),
                expected={case: revision - 1})),
            ("stale-epoch", "conflict", fixture.request("stale-epoch",
                reset(case, "unit", epochs={"unit": 9}))),
            ("missing-pass-evidence", "invalid_request", fixture.request("empty-pass",
                reset(case, "unit"), record(case, "unit"))),
            ("cross-case-last-failure", "invalid_request", fixture.request("cross-bad",
                reset(case, "unit"), record(self.seed.other, "unknown", outcome="failed"))),
            ("old-import-epoch", "conflict", fixture.request("old-import",
                reset(case, "unit"), record(case, "unit", message="Old import",
                    imported={"run": "old", "candidate": snapshot.candidate.id, "epoch": 0}))),
            ("unknown-import-candidate", "invalid_request", fixture.request("unknown-import",
                record(case, "unit", message="Unknown import", imported={"run": "old", "epoch": 0}))),
            ("foreign-import-candidate", "invalid_request", fixture.request("foreign-import",
                record(case, "unit", message="Wrong import", imported={"run": "old", "epoch": 0,
                    "candidate": "cand_" + "e" * 32}))),
            ("same-id-different-body", "conflict", fixture.request("valid-before-errors",
                reset(case, "unit"))),
        ]
        fields = snapshot.expected(["unit"])
        for name in ("candidate_id", "candidate_epoch", "policy_revision", "policy_epoch",
                     "population_revision"):
            stale = deepcopy(fields)
            stale[name] = (stale[name] + 1 if isinstance(stale[name], int)
                           else "sha256:" + "e" * 64 if name == "population_revision"
                           else "different-inspected-identity")
            cases.append((f"granular-{name}", "conflict", fixture.request(f"granular-{name}",
                reset(case, "unit"), expected={case: stale})))
        for label, code, request in cases:
            errors = []
            for interface, fixture in self.fixtures.items():
                for preview in (True, False):
                    # Existing request-ID binding is checked at apply; a preview
                    # is explicitly a read-only hypothetical operation.
                    if label == "same-id-different-body" and preview:
                        continue
                    with self.subTest(case=label, interface=interface, preview=preview):
                        before = observe(fixture.state)
                        with fixed_sources(label), self.assertRaises(LedgislateError) as caught:
                            dispatch(interface, fixture.state, request, preview=preview)
                        self.assertEqual(caught.exception.code, code)
                        errors.append((preview, caught.exception.code, caught.exception.message))
                        self.assertEqual(observe(fixture.state), before)
            stride = 1 if label == "same-id-different-body" else 2
            self.assertEqual(errors[stride:], errors[:stride] * 2)
        for fixture in self.fixtures.values():
            self.assert_model(fixture)

    def test_finishing_an_existing_ticket_preserves_its_identity_and_replays_once(self):
        previews, receipts, states = [], [], []
        case = self.seed.case
        ticket = "tkt_" + hashlib.sha256(f"ticket:{case}:existing-ticket".encode()).hexdigest()[:32]
        identity = result_id("finish-existing-ticket", 0)
        message = "Synthetic completion assertion; no execution is claimed"
        for interface, fixture in self.fixtures.items():
            with self.subTest(interface=interface):
                status, started = cli("attempt", "start", "--state-root", fixture.state,
                                      "--qualification", case, "--gate", "unit",
                                      "--environment", "runner=synthetic", "--request-id",
                                      "existing-ticket")
                self.assertEqual(status, 0)
                self.assertEqual((started["result"]["ticket"], started["result"]["epoch"]),
                                 (ticket, 0))
                before = fixture.snapshot()
                self.assertEqual((before.revision, before.gate("unit").selected), (0, None))
                request = fixture.request("finish-existing-ticket", {
                    "op": "finish", "qualification": case, "ticket": ticket,
                    "outcome": "passed", "actor": "equivalence-script",
                    "evidence": [{"message": message}]})
                tree = tree_digest(fixture.state)
                with fixed_sources("finish-existing-ticket"):
                    preview = dispatch(interface, fixture.state, request, preview=True)
                self.assertEqual(tree_digest(fixture.state), tree)
                with fixed_sources("finish-existing-ticket"):
                    receipt = dispatch(interface, fixture.state, request,
                                       expected_preview=preview["fingerprint"])
                self.assertEqual(receipt["state"], "published")
                self.assertEqual(receipt["sequence"], 4)
                self.assertEqual(receipt["effects"], preview["effects"])
                self.assertEqual(receipt["effects"][0]["operation"], "finish")
                facts = dict(receipt["effects"][0]["facts"])
                self.assertEqual((facts["gate"], facts["result"], facts["epoch"], facts["outcome"]),
                                 ("unit", identity, "0", "passed"))
                after = fixture.snapshot()
                self.assertEqual((after.revision, after.gate("unit").epoch,
                                  after.gate("unit").selected, after.gate("unit").ready,
                                  after.ready), (1, 0, identity, True, False))
                self.assertEqual([(r.id, r.epoch, r.candidate, r.provenance, r.current)
                                  for r in after.results],
                                 [(identity, 0, before.candidate.id, "manual_assertion", True)])
                engine = FileLedger()
                root = engine.admit_root(str(fixture.state))
                stored = engine.load_cases(root).get(parse_id(case, "qualification"))
                self.assertEqual([(str(t.id), t.candidate, t.epoch, t.environment)
                                  for t in stored.tickets],
                                 [(ticket, before.candidate.id, 0, (("runner", "synthetic"),))])
                self.assertEqual(stored.evidence[0].origin.execution, None)
                attachment = stored.evidence[0].evidence[0]
                self.assertEqual(engine.evidence_object(root, attachment.capture),
                                 "sha256:" + hashlib.sha256(message.encode()).hexdigest())
                tree = tree_digest(fixture.state)
                replay = dispatch(interface, fixture.state, request)
                self.assertEqual(replay, {**receipt, "state": "replayed"})
                self.assertEqual(tree_digest(fixture.state), tree)
                previews.append(preview)
                receipts.append(receipt)
                states.append(observe(fixture.state))
        self.assertEqual(previews[1:], previews[:1] * 2)
        self.assertEqual(receipts[1:], receipts[:1] * 2)
        self.assertEqual(states[1:], states[:1] * 2)

    def test_snapshot_generation_is_the_generation_actually_read(self):
        fixture = self.fixtures["service"]
        engine = FileLedger()
        root = engine.admit_root(str(fixture.state))
        ledger = api.Ledger.open(str(fixture.state))
        original = ledger.qualification(fixture.case).snapshot()
        self.assertEqual(original.generation, str(read_root(root).generation))
        own = ledger.batch(request_id="python-original", expected={fixture.case: original.revision})
        own.reset(qualification=fixture.case, gates=["unit"], reason="Own first publication")
        first_receipt = own.apply()
        request = fixture.request("different-writer", reset(fixture.case, "unit"))
        dispatch("json", fixture.state, request)
        current = ledger.qualification(fixture.case).snapshot()
        self.assertEqual(current.generation, str(read_root(root).generation))
        self.assertNotEqual(current.generation, original.generation)
        self.assertEqual((original.gate("unit").epoch, current.gate("unit").epoch), (0, 2))
        replay = own.apply()
        self.assertEqual((replay.state, replay.generation), ("replayed", first_receipt.generation))
        self.assertNotEqual(replay.generation, current.generation)
        self.assertEqual(ledger.qualification(fixture.case).snapshot().generation,
                         current.generation, "old receipts cannot become the snapshot generation")
        self.assertEqual(api.Ledger.open(str(fixture.state)).qualification(fixture.case)
                         .snapshot().generation, current.generation)

    def test_snapshot_pairs_a_captured_book_with_its_own_generation_during_a_write(self):
        fixture = self.fixtures["service"]
        engine = FileLedger()
        root = engine.admit_root(str(fixture.state))
        qualification = api.Ledger.open(str(fixture.state)).qualification(fixture.case)
        old = qualification.snapshot()
        request = fixture.request("snapshot-interleaving", reset(fixture.case, "unit"))
        original_manifest = case_storage._manifest
        armed = True

        def capture_then_publish(*arguments, **options):
            nonlocal armed
            captured = original_manifest(*arguments, **options)
            if armed:
                armed = False
                # The read already holds one generation's root pointer and manifest
                # (18.02: cases are read from exactly these). Publish a competing
                # reset before its projections are read, using every normal check.
                dispatch("service", fixture.state, request)
            return captured

        with mock.patch.object(case_storage, "_manifest", capture_then_publish):
            overlapping = qualification.snapshot()
        self.assertFalse(armed, "the read did not cross the intended storage seam")
        self.assertEqual(overlapping, old)
        self.assertNotEqual(str(read_root(root).generation), overlapping.generation)
        latest = qualification.snapshot()
        self.assertEqual((latest.generation, latest.gate("unit").epoch),
                         (str(read_root(root).generation), 1))

    def test_clock_expiry_agrees_in_domain_api_cli_and_request_previews(self):
        fixture = self.fixtures["service"]
        case_id = parse_id(fixture.case, "qualification")
        # The batch protocol does not expose decision authoring. Seed these two
        # supported domain facts through the real transaction/publication port.
        self.publish("clock-qualified", *self.passes("clock-qualified",
                     ("unit", "integration", "package", "sign", "publish")))
        engine = FileLedger()
        root = engine.admit_root(str(fixture.state))
        policy = fixture.snapshot().policy

        def decisions(book):
            book = decide(book, case_id, Decision("temporary-waiver", "waiver", "smoke", 0,
                          policy, "Temporary synthetic waiver", "qualification-fixture", CLOCK))
            return decide(book, case_id, Decision("temporary-na", "not_applicable", "ordered", 0,
                          policy, "Temporary synthetic exclusion", "qualification-fixture", CLOCK))

        engine.transact(root, TypedID("operation", "d" * 32),
                        canonical_json({"fixture": "clock-decisions"}), decisions)
        request = fixture.request("clock-preview", record(fixture.case, "unit", outcome="passed",
                                  message="Fresh unit assertion"),
                                  record(fixture.case, "publish", outcome="passed",
                                  message="Fresh publish assertion"))
        for now, ready in ((CLOCK - 1, True), (CLOCK, False), (CLOCK + 1, False)):
            with self.subTest(now=now), mock.patch.object(FileLedger, "now", return_value=now):
                before = tree_digest(fixture.state)
                domain = assess(engine.load_cases(root), case_id, now=now)
                self.assertEqual(domain.ready, ready)
                value = fixture.snapshot()
                self.assertEqual(value.ready, ready)
                expected_kind = "waived" if ready else "unsatisfied"
                self.assertEqual(value.gate("smoke").satisfied_by, expected_kind)
                self.assertEqual(value.gate("ordered").satisfied_by,
                                 "not_applicable" if ready else "unsatisfied")
                for command in ("status", "check"):
                    status, envelope = cli(command, "--state-root", fixture.state,
                                           "--qualification", fixture.case)
                    self.assertEqual(status, 0 if command == "status" or ready else 1)
                    self.assertEqual(envelope["result"]["ready"], ready)
                status, resolved = cli("request", "resolve", "--state-root", fixture.state,
                                       "--qualification", fixture.case, "--select", "not-ready",
                                       "--reason", "Resolve expired decisions", "--request-id",
                                       "expiry-resolution")
                self.assertEqual(status, 0)
                self.assertEqual(resolved["result"]["matched"], 0 if ready else 2)
                if not ready:
                    self.assertEqual(sorted(resolved["result"]["request"]["operations"][0]["gates"]),
                                     ["ordered", "smoke"])
                for interface in INTERFACES:
                    preview = dispatch(interface, fixture.state, request, preview=True)
                    self.assertEqual(preview["readiness"][0]["ready"], ready)
                self.assertEqual(tree_digest(fixture.state), before)


if __name__ == "__main__":
    unittest.main()
