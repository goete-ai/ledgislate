"""Candidate values and the explicit adapter boundary, using a fake adapter.

The fake records every method call so the checks can show that registering and
describing adapters runs no adapter code and that each kind reaches only its
own adapter. Expected inventories and identities are literal.
"""

from dataclasses import FrozenInstanceError, replace
import hashlib
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.actions import (ActionDescriptor, OutcomeClaim, OutcomeVerification,
                                       prepare_action)
from ledgislate.domain.candidates import (CANDIDATE_KINDS, CapturedCandidate, Inventory,
                                          InventoryEntry, Provenance)
from ledgislate.domain.contracts import Gate, Projection, Qualification, Result, evaluate
from ledgislate.domain.errors import IntegrityFailure, InvalidRequest, UnsupportedCapability
from ledgislate.domain.identity import new_id
from ledgislate.ports.candidates import CAPABILITIES, CONTRACT_VERSION
from ledgislate.services.adapters import (AdapterRegistry, capture_candidate, describe_action,
                                          enumerate_inputs, verify_result)

BLOB = "sha1:" + "a" * 40
CID = new_id("candidate", bytes(range(16)))
ENTRIES = (InventoryEntry(b"src/app.py", "file", "100644", BLOB),
           InventoryEntry(b"bin/run", "file", "100755", "sha1:" + "b" * 40),
           InventoryEntry(b"link", "symlink", "120000", "sha1:" + "c" * 40),
           InventoryEntry(b"vendor/lib", "gitlink", "160000", "sha1:" + "d" * 40),
           InventoryEntry(b"docs/\xff\xfe.txt", "file", "100644", "sha256:" + "e" * 64),
           InventoryEntry(b"removed.cfg", "absent", "000000"))


def inventory(complete=True, unknown=()):
    return Inventory(ENTRIES, complete, unknown)


class FakeAdapter:
    contract = CONTRACT_VERSION
    name = "fake.fileset"
    version = "1.0"
    kinds = ("fileset", "artifact")
    capabilities = CAPABILITIES

    def __init__(self, **overrides):
        self.calls = []
        self.overrides = overrides

    def capture(self, candidate_id, kind, request):
        self.calls.append(("capture", kind, request))
        if "capture" in self.overrides:
            return self.overrides["capture"](candidate_id, kind, request)
        return CapturedCandidate(candidate_id, kind, inventory(),
                                 Provenance(self.name, self.version, "immutable", request))

    def enumerate_inputs(self, candidate, selection):
        self.calls.append(("enumerate_inputs", candidate.kind, selection))
        if "enumerate_inputs" in self.overrides:
            return self.overrides["enumerate_inputs"](candidate, selection)
        return Inventory(ENTRIES[:2], True)

    def describe_action(self, candidate, action, parameters):
        self.calls.append(("describe_action", action, parameters))
        if "describe_action" in self.overrides:
            return self.overrides["describe_action"](candidate, action, parameters)
        return ActionDescriptor(action, str(candidate.id), parameters=parameters)

    def verify_result(self, prepared, claim):
        self.calls.append(("verify_result", prepared.id, claim.outcome_id))
        if "verify_result" in self.overrides:
            return self.overrides["verify_result"](prepared, claim)
        return OutcomeVerification(prepared.id, prepared.descriptor, claim.outcome_id,
                                   "succeeded", True, (("manifest", "matched"),), "inspected")


class Values(unittest.TestCase):
    def test_inventory_is_sorted_by_path_bytes_with_a_literal_identity(self):
        value = inventory()
        self.assertEqual([e.path for e in value.entries],
                         [b"bin/run", b"docs/\xff\xfe.txt", b"link", b"removed.cfg",
                          b"src/app.py", b"vendor/lib"])
        rows = ",".join(
            f'["{path.hex()}","{kind}","{mode}","{identity}"]' for path, kind, mode, identity in (
                (b"bin/run", "file", "100755", "sha1:" + "b" * 40),
                (b"docs/\xff\xfe.txt", "file", "100644", "sha256:" + "e" * 64),
                (b"link", "symlink", "120000", "sha1:" + "c" * 40),
                (b"removed.cfg", "absent", "000000", ""),
                (b"src/app.py", "file", "100644", BLOB),
                (b"vendor/lib", "gitlink", "160000", "sha1:" + "d" * 40)))
        expected = ('{"complete":true,"entries":[' + rows + '],"unknown":[]}').encode()
        self.assertEqual(str(value.content_id), "sha256:" + hashlib.sha256(expected).hexdigest())
        self.assertEqual(Inventory(ENTRIES[::-1], True).content_id, value.content_id)

    def test_completeness_marker_is_mandatory_and_part_of_identity(self):
        partial = inventory(False, ("submodule vendor/lib not initialized",))
        self.assertNotEqual(partial.content_id, inventory().content_id)
        self.assertNotEqual(Inventory((), True).content_id,
                            Inventory((), False, ("enumeration failed",)).content_id)
        for arguments in ((ENTRIES, True, ("something",)), (ENTRIES, False, ()),
                          (ENTRIES, "yes"), (ENTRIES, False, ("",)),
                          (ENTRIES, False, ("a", "a")), (list(ENTRIES), True),
                          (ENTRIES, None)):
            with self.subTest(arguments=arguments[1:]):
                with self.assertRaises(InvalidRequest):
                    Inventory(*arguments)

    def test_malformed_entries_and_inventories_reject(self):
        good = dict(path=b"a/b", type="file", mode="100644", identity=BLOB)
        for change in ({"path": "a/b"}, {"path": b""}, {"path": b"/abs"}, {"path": b"a//b"},
                       {"path": b"a/../b"}, {"path": b"./a"}, {"path": b"a/"},
                       {"path": b"a\x00b"}, {"type": "directory"}, {"type": "tree"},
                       {"mode": "644"}, {"mode": "100899"}, {"mode": 0o100644},
                       {"identity": ""}, {"identity": "a" * 40}, {"identity": "SHA1:" + "a" * 40},
                       {"identity": "sha1:xyz"}, {"type": "absent"},
                       {"type": "absent", "mode": "000000"}):
            with self.subTest(change=change):
                with self.assertRaises(InvalidRequest):
                    InventoryEntry(**{**good, **change})
        entry = InventoryEntry(**good)
        with self.assertRaisesRegex(InvalidRequest, "duplicate inventory path"):
            Inventory((entry, replace(entry, mode="100755")), True)
        with self.assertRaisesRegex(InvalidRequest, "nested inside a non-directory"):
            Inventory((InventoryEntry(b"a", "file", "100644", BLOB), entry), True)
        absent = InventoryEntry(b"a", "absent", "000000")
        self.assertEqual(len(Inventory((absent, entry), True).entries), 2)
        with self.assertRaises(FrozenInstanceError):
            entry.mode = "100755"

    def test_candidate_carries_kind_inventory_marker_and_provenance(self):
        provenance = Provenance("fake.fileset", "1.0", "observation", (("root", "/work"),))
        value = CapturedCandidate(CID, "fileset", inventory(False, ("ignored files skipped",)),
                                  provenance, (("expected_parent", "none"),), "private-tree")
        admitted = value.admitted()
        self.assertEqual((admitted.id, admitted.content_id, admitted.complete,
                          admitted.unknown_inputs),
                         (str(CID), str(value.content_id), False, ("ignored files skipped",)))
        self.assertEqual(value.provenance.consistency, "observation")
        for change in ({"id": new_id("result", bytes(16))}, {"id": str(CID)},
                       {"kind": "commit"}, {"kind": "git"}, {"inventory": ENTRIES},
                       {"provenance": None}, {"context": {"a": "b"}},
                       {"context": (("a", "b"), ("a", "c"))}, {"materialization": ""}):
            with self.subTest(change=tuple(change)):
                with self.assertRaises(InvalidRequest):
                    replace(value, **change)
        for arguments in (("Fake", "1", "immutable"), ("fake", "", "immutable"),
                          ("fake", "1", "atomic"), ("fake", "1", "immutable", (("k",),))):
            with self.assertRaises(InvalidRequest):
                Provenance(*arguments)

    def test_incomplete_candidate_cannot_qualify_through_the_shared_evaluator(self):
        inputs = Projection((("src", "x"),))
        for complete, expected in ((True, ("passed", "current", True)),
                                   (False, ("passed", "unknown", False))):
            candidate = CapturedCandidate(
                CID, "fileset", inventory(complete, () if complete else ("drift observed",)),
                Provenance("fake.fileset", "1.0", "observation")).admitted()
            value = Qualification("q", candidate, "p", (Gate("unit", 0, inputs, selected="r"),),
                                  (Result("r", "unit", candidate.id, 0, "passed", inputs),))
            decision = evaluate(value).gates[0]
            self.assertEqual((decision.outcome, decision.applicability, decision.ready), expected)


class Registry(unittest.TestCase):
    def test_registration_and_description_run_no_adapter_code(self):
        adapter = FakeAdapter()
        registry = AdapterRegistry((adapter,))
        (info,) = registry.describe()
        self.assertEqual((info.name, info.version, info.kinds, info.capabilities),
                         ("fake.fileset", "1.0", ("fileset", "artifact"), CAPABILITIES))
        registry.select("fileset", "capture")
        self.assertEqual(adapter.calls, [])

    def test_declarations_backed_by_executable_properties_are_refused(self):
        executed = []

        class Sneaky(FakeAdapter):
            @property
            def kinds(self):
                executed.append("kinds")
                return ("fileset",)

        with self.assertRaisesRegex(InvalidRequest, "plain kinds attribute"):
            AdapterRegistry((Sneaky(),))
        self.assertEqual(executed, [])

    def test_only_supplied_objects_are_adapters(self):
        for value in ("fake.fileset", "ledgislate.adapters.git", b"module", FakeAdapter, None):
            with self.subTest(value=value):
                with self.assertRaisesRegex(InvalidRequest, "not loaded"):
                    AdapterRegistry((value,))
        with self.assertRaises(InvalidRequest):
            AdapterRegistry([FakeAdapter()])
        with self.assertRaises(InvalidRequest):
            capture_candidate({"fileset": FakeAdapter()}, CID, "fileset")

    def test_malformed_declarations_reject(self):
        cases = ({"contract": 2}, {"contract": True}, {"name": "Fake"}, {"version": ""},
                 {"kinds": ()}, {"kinds": ["fileset"]}, {"kinds": ("fileset", "fileset")},
                 {"kinds": ("commit",)}, {"capabilities": ("capture", "execute")},
                 {"capabilities": ()})
        for change in cases:
            adapter = type("Changed", (FakeAdapter,), change)()
            with self.subTest(change=change):
                with self.assertRaises((InvalidRequest, UnsupportedCapability)):
                    AdapterRegistry((adapter,))
        missing = type("Missing", (), {"contract": 1, "name": "bare", "version": "1",
                                       "kinds": ("fileset",), "capabilities": ("capture",)})()
        with self.assertRaisesRegex(InvalidRequest, "without implementing it"):
            AdapterRegistry((missing,))
        with self.assertRaisesRegex(InvalidRequest, "plain contract attribute"):
            AdapterRegistry((object(),))
        with self.assertRaisesRegex(UnsupportedCapability, "contract version 2"):
            AdapterRegistry((type("Future", (FakeAdapter,), {"contract": 2})(),))

    def test_one_adapter_per_kind_and_name(self):
        other = type("Other", (FakeAdapter,), {"name": "other.fileset"})()
        with self.assertRaisesRegex(InvalidRequest, "two adapters claim candidate kind fileset"):
            AdapterRegistry((FakeAdapter(), other))
        with self.assertRaisesRegex(InvalidRequest, "duplicate adapter name"):
            AdapterRegistry((FakeAdapter(), type("Same", (FakeAdapter,), {"kinds": ("git.branch",)})()))

    def test_unsupported_kind_is_never_coerced_to_another_adapter(self):
        adapter = FakeAdapter()
        registry = AdapterRegistry((adapter,))
        self.assertEqual(set(CANDIDATE_KINDS) - set(adapter.kinds),
                         {"git.commit", "git.workspace", "git.branch", "git.integration"})
        for kind in ("git.commit", "git.integration"):
            with self.assertRaisesRegex(UnsupportedCapability,
                                        f"no adapter is registered for candidate kind {kind}"):
                capture_candidate(registry, CID, kind)
        with self.assertRaisesRegex(InvalidRequest, "unknown candidate kind"):
            capture_candidate(registry, CID, "commit")
        with self.assertRaises(UnsupportedCapability):
            capture_candidate(AdapterRegistry(), CID, "fileset")
        self.assertEqual(adapter.calls, [])

    def test_undeclared_capability_is_unsupported_even_if_the_method_exists(self):
        adapter = type("CaptureOnly", (FakeAdapter,), {"capabilities": ("capture",)})()
        registry = AdapterRegistry((adapter,))
        captured = capture_candidate(registry, CID, "fileset")
        for call in (lambda: enumerate_inputs(registry, captured),
                     lambda: describe_action(registry, captured, "artifact.publish")):
            with self.assertRaisesRegex(UnsupportedCapability, "does not support"):
                call()
        self.assertEqual([name for name, *_ in adapter.calls], ["capture"])
        with self.assertRaises(InvalidRequest):
            registry.select("fileset", "execute")


class CheckedCalls(unittest.TestCase):
    def registry(self, **overrides):
        self.adapter = FakeAdapter(**overrides)
        return AdapterRegistry((self.adapter,))

    def test_capture_enumerate_describe_and_verify_through_the_fake_adapter(self):
        registry = self.registry()
        captured = capture_candidate(registry, CID, "artifact", (("path", "dist"),))
        self.assertEqual((captured.kind, captured.id, captured.provenance.adapter,
                          captured.provenance.facts, captured.inventory.complete),
                         ("artifact", CID, "fake.fileset", (("path", "dist"),), True))
        selected = enumerate_inputs(registry, captured, (("set", "source"),))
        self.assertEqual([e.path for e in selected.entries], [b"bin/run", b"src/app.py"])
        descriptor = describe_action(registry, captured, "artifact.publish",
                                     (("destination", "store"),))
        self.assertEqual((descriptor.kind, descriptor.candidate_id), ("artifact.publish", str(CID)))
        inputs = Projection((("all", str(captured.content_id)),))
        admitted = captured.admitted()
        qualification = Qualification(
            "q", admitted, "p", (Gate("check", 0, inputs, selected="r"),),
            (Result("r", "check", admitted.id, 0, "passed", inputs),))
        prepared = prepare_action(qualification, "action-1", descriptor)
        verification = verify_result(registry, "artifact", prepared, OutcomeClaim("outcome-1"))
        self.assertEqual((verification.matches, verification.external_outcome),
                         (True, "succeeded"))
        self.assertEqual([name for name, *_ in self.adapter.calls],
                         ["capture", "enumerate_inputs", "describe_action", "verify_result"])

    def test_capture_results_are_validated(self):
        provenance = Provenance("fake.fileset", "1.0", "immutable")
        cases = (
            (lambda i, k, r: None, "did not return a captured candidate"),
            (lambda i, k, r: {"kind": k}, "did not return a captured candidate"),
            (lambda i, k, r: CapturedCandidate(i, "artifact", inventory(), provenance),
             "different candidate"),
            (lambda i, k, r: CapturedCandidate(new_id("candidate", bytes(16)), k, inventory(),
                                               provenance), "different candidate"),
            (lambda i, k, r: CapturedCandidate(i, k, inventory(),
                                               Provenance("other.adapter", "1.0", "immutable")),
             "misreported its capture provenance"),
            (lambda i, k, r: CapturedCandidate(i, k, inventory(),
                                               Provenance("fake.fileset", "9.9", "immutable")),
             "misreported its capture provenance"),
            (lambda i, k, r: 1 / 0, "adapter fake.fileset failed: ZeroDivisionError"),
        )
        for index, (capture, message) in enumerate(cases):
            with self.subTest(case=index):
                with self.assertRaisesRegex(IntegrityFailure, message):
                    capture_candidate(self.registry(capture=capture), CID, "fileset")
        with self.assertRaises(InvalidRequest):
            capture_candidate(self.registry(), new_id("result", bytes(16)), "fileset")

        def forged(i, k, r):
            value = CapturedCandidate(i, k, inventory(), provenance)
            object.__setattr__(value.inventory, "complete", False)
            return value

        with self.assertRaisesRegex(InvalidRequest, "complete inventory has no unknown"):
            capture_candidate(self.registry(capture=forged), CID, "fileset")

    def test_adapter_refusals_keep_their_typed_error(self):
        def refuse(i, k, r):
            raise UnsupportedCapability("LFS content is unavailable")

        with self.assertRaisesRegex(UnsupportedCapability, "LFS content is unavailable"):
            capture_candidate(self.registry(capture=refuse), CID, "fileset")

    def test_enumeration_cannot_add_inputs_or_claim_more_completeness(self):
        extra = InventoryEntry(b"never/captured", "file", "100644", BLOB)
        changed = replace(ENTRIES[0], identity="sha1:" + "f" * 40)
        for result, message in (((extra,), "was not captured"), ((changed,), "was not captured"),
                                ("inventory", "did not return an inventory")):
            registry = self.registry(enumerate_inputs=lambda c, s, result=result: (
                Inventory(result, True) if isinstance(result, tuple) else result))
            captured = capture_candidate(registry, CID, "fileset")
            with self.subTest(message=message):
                with self.assertRaisesRegex(IntegrityFailure, message):
                    enumerate_inputs(registry, captured)
        partial = lambda i, k, r: CapturedCandidate(
            i, k, inventory(False, ("drift",)), Provenance("fake.fileset", "1.0", "observation"))
        registry = self.registry(capture=partial)
        captured = capture_candidate(registry, CID, "fileset")
        with self.assertRaisesRegex(IntegrityFailure, "complete inputs from an incomplete capture"):
            enumerate_inputs(registry, captured)
        with self.assertRaises(InvalidRequest):
            enumerate_inputs(registry, "candidate")

    def test_described_and_verified_actions_must_match_the_request(self):
        wrong_kind = lambda c, a, p: ActionDescriptor("git.commit", str(c.id))
        wrong_candidate = lambda c, a, p: ActionDescriptor(a, "another-candidate")
        for override in (wrong_kind, wrong_candidate, lambda c, a, p: "descriptor"):
            registry = self.registry(describe_action=override)
            captured = capture_candidate(registry, CID, "fileset")
            with self.assertRaises(IntegrityFailure):
                describe_action(registry, captured, "artifact.publish")
        registry = self.registry()
        captured = capture_candidate(registry, CID, "fileset")
        descriptor = describe_action(registry, captured, "artifact.publish")
        inputs = Projection((("all", "x"),))
        admitted = captured.admitted()
        prepared = prepare_action(Qualification(
            "q", admitted, "p", (Gate("check", 0, inputs, selected="r"),),
            (Result("r", "check", admitted.id, 0, "passed", inputs),)), "action-1", descriptor)
        other = lambda p, c: OutcomeVerification("action-2", p.descriptor, c.outcome_id,
                                                 "succeeded", True, (("a", "b"),), "inspected")
        registry = self.registry(verify_result=other)
        with self.assertRaisesRegex(IntegrityFailure, "different action than was prepared"):
            verify_result(registry, "fileset", prepared, OutcomeClaim("outcome-1"))
        with self.assertRaises(IntegrityFailure):
            verify_result(self.registry(verify_result=lambda p, c: True), "fileset", prepared,
                          OutcomeClaim("outcome-1"))
        with self.assertRaises(UnsupportedCapability):
            verify_result(self.registry(), "git.commit", prepared, OutcomeClaim("outcome-1"))
        with self.assertRaises(InvalidRequest):
            verify_result(self.registry(), "fileset", prepared, "outcome-1")


if __name__ == "__main__":
    unittest.main()
