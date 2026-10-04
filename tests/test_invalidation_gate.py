"""G06.1: every specification fixture through real Git index and workspace captures.

Each case in spec/invalidation-cases.json is materialized as real files in a
real repository (contents, executable modes and symbolic links), captured from
the index and from the working tree, and evaluated by production code:
inventory diffs, coverage classification, projections and the shared
evaluator. The fixture's independently authored expected states are the oracle.
The production indexed projection is also compared with the reference on every
captured inventory.
"""

import json
import os
from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.files.workspace import capture_workspace
from ledgislate.adapters.git.staged import capture_staged
from ledgislate.domain.catalogue import InputContract
from ledgislate.domain.changes import diff
from ledgislate.domain.contracts import Candidate, Gate, Qualification, Result, Selection, evaluate
from ledgislate.domain.coverage import classify, parse_input_policy
from ledgislate.domain.fingerprints import project
from ledgislate.domain.impact_index import SetIndex, project_indexed
from test_candidate_discovery import GitFixture, ident

CASES = json.loads((ROOT / "spec" / "invalidation-cases.json").read_text())["cases"]


class SpecificationFixtures(GitFixture):
    def write(self, path, files, *, incomplete=False):
        for current in sorted(path.iterdir()):
            if current.name != ".git":
                shutil.rmtree(current) if current.is_dir() and not current.is_symlink() \
                    else current.unlink()
        for name, spec in files.items():
            target = path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if spec["kind"] == "symlink":
                os.symlink(spec["content"], target)
            else:
                target.write_text(spec["content"])
                os.chmod(target, 0o755 if spec["mode"] == "100755" else 0o644)
        self.git(path, "add", "--all")
        if incomplete:
            # Make the observation genuinely incomplete in each capture style.
            name = sorted(n for n, s in files.items() if s["kind"] == "file")[0]
            blob = self.git(path, "rev-parse", f":{name}")
            (path / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
            os.chmod(path / name, 0o000)

    def capture(self, variant, path, number):
        if variant == "index":
            return capture_staged(ident("candidate", number), path)
        return capture_workspace(ident("candidate", number), path)

    def evaluate_case(self, case, variant):
        path = self.base / f"{case['id']}-{variant}"
        path.mkdir()
        self.git(path, "init", "--quiet", "--initial-branch=main")
        self.write(path, case["before"])
        before = self.capture(variant, path, 1)
        self.write(path, case["after"], incomplete=not case["complete"])
        after = self.capture(variant, path, 2)
        self.addCleanup(lambda: [os.chmod(p, 0o644) for p in path.rglob("*")
                                 if p.is_file() and not p.is_symlink()])
        policy_doc = case["policy"]
        policy = parse_input_policy({
            "schema": 1, "inputs": {"global_sets": policy_doc.get("global_sets", [])},
            "input_sets": policy_doc["sets"],
            "coverage": {"irrelevant": policy_doc.get("irrelevant", [])}})
        contracts = {name: InputContract(g["mode"], tuple(g.get("sets", ())),
                                         context=tuple(g.get("context_keys", ())))
                     for name, g in case["gates"].items()}
        changes = diff(before.inventory, after.inventory)
        exposure = classify(changes, policy, {n: (contracts[n], case["gates"][n].get(
            "required", True)) for n in case["gates"]})
        candidate = Candidate(str(after.id), str(after.content_id), changes.complete,
                              tuple(p.decode() for p in exposure.unknown))
        gates, results, unavailable = [], [], []
        for name, g in case["gates"].items():
            selected = g.get("selected")
            options = dict(sets=policy.by_name, global_sets=policy.global_sets)
            now = project(after.inventory, g.get("contract", "v1"), contracts[name],
                          context=tuple(case["after_context"].items()),
                          candidate_content=str(after.content_id), **options)
            for inventory, contract, ctx, content in (
                    (after.inventory, g.get("contract", "v1"), case["after_context"],
                     after.content_id),
                    (before.inventory, "v1", case["before_context"], before.content_id)):
                self.assertEqual(
                    project_indexed(SetIndex.build(inventory, policy.by_name), contract,
                                    contracts[name], context=tuple(ctx.items()),
                                    candidate_content=str(content), **options),
                    project(inventory, contract, contracts[name], context=tuple(ctx.items()),
                            candidate_content=str(content), **options))
            gates.append(Gate(name, g["epoch"], now, required=g.get("required", True),
                              contract=g.get("contract", "v1"),
                              selected=selected["id"] if selected else None,
                              requires=tuple(g.get("requires", ())),
                              consumes=tuple(e["gate"] for e in g.get("consumes", ()))))
            if selected:
                baseline = project(before.inventory, selected.get("contract", "v1"),
                                   contracts[name], context=tuple(case["before_context"].items()),
                                   candidate_content=str(before.content_id), **options)
                results.append(Result(
                    selected["id"], name, str(before.id), selected["epoch"], selected["outcome"],
                    baseline, selected.get("contract", "v1"),
                    consumed=tuple(Selection(e["gate"], e["result_id"], e["epoch"])
                                   for e in g.get("consumes", ()))))
                if not selected.get("evidence_available", True):
                    unavailable.append(selected["id"])
        qualification = Qualification("q", candidate, "p", tuple(gates), tuple(results),
                                      unavailable=tuple(unavailable))
        return {g.gate_id: g.state for g in evaluate(qualification).gates}

    def test_every_fixture_through_index_and_workspace_captures(self):
        self.assertEqual(len(CASES), 40)
        failures = []
        for case in CASES:
            for variant in ("index", "workspace"):
                with self.subTest(case=case["id"], variant=variant, summary=case["summary"]):
                    actual = self.evaluate_case(case, variant)
                    if actual != case["expected_states"]:
                        failures.append((case["id"], variant, actual, case["expected_states"]))
                    self.assertEqual(actual, case["expected_states"])
        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()
