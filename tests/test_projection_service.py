"""The production gate projection service shares one candidate context (30.02)."""

from dataclasses import replace
import json
from pathlib import Path
import random
import sys
import tomllib
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain import candidates
from ledgislate.domain.candidates import Inventory, InventoryEntry
from ledgislate.domain.cases import CaseBook, open_case
from ledgislate.domain.contracts import Candidate, Gate, Projection, Qualification, Selection
from ledgislate.domain.coverage import parse_input_policy, unclassified
from ledgislate.domain.fingerprints import project
from ledgislate.domain.impact_index import SetIndex, project_indexed
from ledgislate.domain.selectors import InputSet, Selector, parse_selector
from ledgislate.services.invalidation import gate_projections, normalized_identities
from ledgislate.services.policy import create_qualification
from test_candidate_discovery import ident
from test_policy_revisions import gate, profile
from test_qualification_cases import MAIN

# A global set with an exclusion, whose exclusion a global set does not apply.
POLICY = parse_input_policy(tomllib.loads("""
schema = 1
[inputs]
unknown_changes = "invalidate-required"
global_sets = ["git-materialization"]
[input_sets.source]
include = ["src/**"]
exclude = ["src/**/gen_*"]
[input_sets.shared]
include = ["test/support/**", "pyproject.toml", "missing.toml"]
[input_sets.unit]
include = ["test/unit/**"]
[input_sets.git-materialization]
include = [".gitattributes", "src/**/gen_*"]
exclude = ["src/**/gen_*"]
[[coverage.irrelevant]]
include = ["docs/**"]
reason = "Documentation is not an executable test input in this example."
"""))
REASON = "Documentation never affects these test outcomes at all."
SHAPES = (
    {"mode": "declared", "sets": ["source", "shared", "unit"]},
    {"mode": "declared", "sets": ["unit"], "context": ["platform", "unset"]},
    {"mode": "declared", "sets": ["source"],
     "exclude": [{"include": ["src/x/**"], "reason": REASON}]},
    {"mode": "declared", "sets": ["source", "shared"],
     "normalize": [{"include": ["src/**"], "normalizer": "whitespace@1"}]},
    {"mode": "candidate"},
    {"mode": "artifact", "artifacts": ["wheel"]},
)


class Captured:
    """What the service reads of a captured candidate: its inventory and digest."""

    def __init__(self, inventory):
        self.inventory = inventory

    @property
    def content_id(self):
        return self.inventory.content_id


def inventory(rng, count):
    folders = ("src", "src/x", "src/x/y", "test/unit", "test/support", "docs", "tools")
    paths = {f"{rng.choice(folders)}/{rng.choice(('gen_', 'f', 'm'))}{n}.py".encode()
             for n in range(count)}
    paths |= {b".gitattributes", b"pyproject.toml", b"README"}  # README: unclassified.
    return Inventory(tuple(InventoryEntry(p, "file", "100644",
                                          "sha1:" + format(rng.getrandbits(160), "040x"))
                           for p in sorted(paths)), True)


def case_of(gates: int, rng):
    """A frozen qualification of `gates` gates over SHAPES, some required, some consuming."""
    source = b""
    names = [f"check/{index:03d}" for index in range(gates)]
    for index, name in enumerate(names):
        fields = {"inputs": SHAPES[index % len(SHAPES)], "required": index % 3 != 0}
        if index and rng.random() < 0.3:
            fields["consumes"] = [names[index - 1]]
        source += gate(name, **fields)
    source += profile(tuple(names))
    case_id = ident("qualification", 1)
    empty = Qualification(str(case_id), Candidate("candidate", "content"), "unfrozen",
                          tuple(Gate(n, 0, Projection()) for n in names))
    q = create_qualification(empty, source, "commit")
    case = open_case(CaseBook(), q, MAIN, case_id=case_id).get(case_id)
    # Some gates have a selected result for their consumers: the service reads
    # only these gate fields, so a view stands in for recorded results.
    view = tuple(SimpleNamespace(id=g.id, contract=g.contract, consumes=g.consumes,
                                 required=g.required, epoch=g.epoch,
                                 selected=f"result:{index:032x}" if rng.random() < 0.5
                                 else None) for index, g in enumerate(case.qualification.gates))
    return SimpleNamespace(qualification=SimpleNamespace(policy=case.qualification.policy,
                                                         gates=view))


def reference(case, candidate, policy, context, *, content=None):
    """The service before 30.02: the plain projection per gate."""
    q = case.qualification
    contracts = {g.instance_id: g for g in q.policy.gates}
    gates = {g.id: g for g in q.gates}
    unknown = tuple(sorted(e.path for e in candidate.inventory.entries
                           if e.type != "absent" and unclassified(e.path, policy)))
    normalized = normalized_identities(case, candidate, content)
    rows = []
    for g in q.gates:
        revision = contracts[g.id]
        consumed = tuple(Selection(p, gates[p].selected, gates[p].epoch)
                         for p in g.consumes if gates[p].selected is not None)
        rows.append((g.id, project(
            candidate.inventory, g.contract, revision.inputs, sets=policy.by_name,
            global_sets=policy.global_sets, context=context, consumed=consumed,
            candidate_content=str(candidate.content_id),
            unclassified=tuple(p for p in unknown if revision.inputs.exclusion(p) is None)
            if g.required or policy.unknown_changes == "invalidate-all" else (),
            normalized=normalized)))
    return tuple(rows)


def content(identity):
    return f"value = {identity!r}   \n\n".encode()  # Whitespace normalizes away.


class Equality(unittest.TestCase):
    def test_the_service_equals_the_plain_projection_per_gate(self):
        rng = random.Random(30)
        for round_number in range(12):
            case = case_of(rng.randint(1, 24), rng)
            candidate = Captured(inventory(rng, rng.randint(0, 300)))
            context = (("platform", "linux"), ("wheel", "sha256:" + "a" * 64))
            for supply in (None, content):
                with self.subTest(round=round_number, content=supply is not None):
                    self.assertEqual(
                        gate_projections(case, candidate, POLICY, context, content=supply),
                        reference(case, candidate, POLICY, context, content=supply))

    def test_indexed_projection_applies_global_sets_like_the_reference(self):
        """A global set adds every path it includes; its exclusions do not apply."""
        sets = {"source": InputSet("source", (parse_selector("src/**"),),
                                   (parse_selector("src/**/gen_*"),)),
                "global": InputSet("global", (parse_selector("src/**/gen_*"),),
                                   (parse_selector("src/**"),))}
        inv = inventory(random.Random(3), 80)
        index = SetIndex.build(inv, sets)
        from ledgislate.domain.catalogue import InputContract
        for local, globals_ in ((("source",), ("global",)), ((), ("global", "source")),
                                (("source",), ("source",))):
            contract = InputContract("declared", local)
            with self.subTest(local=local, globals_=globals_):
                self.assertEqual(
                    project_indexed(index, "c", contract, sets=sets, global_sets=globals_),
                    project(inv, "c", contract, sets=sets, global_sets=globals_))


class WorkCounts(unittest.TestCase):
    def counts(self, gates, paths):
        rng = random.Random(gates * 7919 + paths)
        case = case_of(gates, rng)
        candidate = Captured(inventory(rng, paths))
        digests, matches = [0], [0]
        real_digest, real_matches = candidates.digest_value, Selector.matches

        def digest(value):
            digests[0] += 1
            return real_digest(value)

        def match(selector, path):
            matches[0] += 1
            return real_matches(selector, path)

        with mock.patch.object(candidates, "digest_value", digest), \
                mock.patch.object(Selector, "matches", match):
            gate_projections(case, candidate, POLICY, (("platform", "x"),))
        return digests[0], matches[0]

    def test_inventory_digest_and_set_matching_do_not_grow_with_gates(self):
        for paths in (200, 1000):
            few, many = self.counts(10, paths), self.counts(100, paths)
            with self.subTest(paths=paths):
                self.assertEqual((few[0], many[0]), (1, 1))  # One inventory digest.
                # Set matching depends on the inventory and policy, not on gate count:
                # beyond the index, only per-gate literal, exclusion and normalizer rules.
                self.assertLess(many[1], few[1] * 2)


if __name__ == "__main__":
    unittest.main()
