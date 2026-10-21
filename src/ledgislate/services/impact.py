"""Explain, preview and test impact without writing anything.

`explain` compares each selected result's own captured inputs with what a
gate's inputs would be for an observed candidate and says why the gate is
retained, stale or unknown: which inputs changed, which selectors matched, and
which consumed prerequisites changed. `preview` runs the same computation for
an observed candidate without refreshing the case, so status reflects the disk
even with no watcher or hook. `rule_test` checks declared input rules against
independently written expectations for before/after inventories.
"""

from dataclasses import dataclass

from ledgislate.domain.candidates import CapturedCandidate, Inventory
from ledgislate.domain.catalogue import InputContract
from ledgislate.domain.cases import CaseBook
from ledgislate.domain.changes import diff
from ledgislate.domain.coverage import InputPolicy, classify
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.identity import TypedID

from .invalidation import gate_projections


@dataclass(frozen=True, slots=True)
class Explanation:
    gate: str
    decision: str                      # retained, stale, unknown or missing
    changed_inputs: tuple[str, ...]    # projection keys whose values differ
    matched: tuple[tuple[str, tuple[str, ...]], ...]  # changed path -> declaring sets
    unknown_paths: tuple[str, ...]
    dependencies: tuple[str, ...]      # consumed prerequisites whose results changed
    excluded: tuple[tuple[str, str, str], ...] = ()  # (path, rule, reason), 24.01
    ignored: tuple[tuple[str, str], ...] = ()  # (path, normalizer), 24.02

    def text(self) -> str:
        notes = [f"{path} changed only in content ignored by {name}"
                 for path, name in self.ignored] + [
            f"{path} excluded by {rule} ({reason})" for path, rule, reason in self.excluded]
        if self.decision == "retained":
            return "; ".join([f"{self.gate}: retained; none of its declared inputs changed"]
                             + notes)
        if self.decision == "missing":
            return f"{self.gate}: no selected result"
        parts = [f"{self.gate}: {self.decision}"]
        if self.changed_inputs:
            parts.append("changed inputs " + ", ".join(self.changed_inputs))
        if self.unknown_paths:
            parts.append("unclassified changes " + ", ".join(self.unknown_paths))
        if self.dependencies:
            parts.append("consumed results changed: " + ", ".join(self.dependencies))
        return "; ".join(parts + notes)


def _label(key: str) -> str:
    kind, _, rest = key.partition(":")
    if kind in ("path", "absent", "unclassified"):
        try:
            return f"{kind}:{bytes.fromhex(rest).decode('utf-8', 'backslashreplace')}"
        except ValueError:
            return key
    return key


def explain(book: CaseBook, case_id: TypedID, observed: CapturedCandidate,
            policy: InputPolicy, *, content=None) -> tuple[Explanation, ...]:
    """Explain each gate against an observed candidate; nothing is recorded.

    `content(identity)` supplies file bytes for gate normalizers (24.02).
    """
    case = book.get(case_id)
    if not case.candidates:
        raise InvalidRequest("explanation compares against the case's captured candidates")
    q = case.qualification
    # Context values (destination tip, merge bases, message, ...) are inputs too:
    # without them every context-bound gate would be explained as unknown.
    projections = dict(gate_projections(case, observed, policy, context=observed.context,
                                        content=content))
    contracts = {g.instance_id: g for g in q.policy.gates}
    changes = diff(case.candidates[-1].inventory, observed.inventory)
    exposure = classify(changes, policy, {g.id: (contracts[g.id].inputs, g.required)
                                          for g in q.gates})
    known = dict(exposure.known)
    gates_state = dict(exposure.gates)
    excluded: dict[str, list] = {}
    for gate_id, path, rule, reason in exposure.excluded:
        excluded.setdefault(gate_id, []).append(
            (path.decode("utf-8", "backslashreplace"), rule, reason))
    results = {r.id: r for r in q.results}
    rows = []
    for gate in q.gates:
        result = results.get(gate.selected)
        skipped = tuple(excluded.get(gate.id, ()))
        if result is None:
            rows.append(Explanation(gate.id, "missing", (), (), (), (), skipped))
            continue
        old, new = dict(result.projection.entries), dict(projections[gate.id].entries)
        changed = tuple(sorted(_label(k) for k in old.keys() | new.keys()
                               if old.get(k) != new.get(k) and not k.startswith("set:")))
        own = set(contracts[gate.id].inputs.sets or ()) | set(policy.global_sets)
        matched = tuple((p.decode("utf-8", "backslashreplace"), tuple(n for n in names if n in own))
                        for p, names in known.items() if set(names) & own)
        deps = tuple(sorted(_label(k)[9:] for k in changed if k.startswith("consumes:")))
        # Unclassified paths that differ from this result's own inputs (19.01),
        # plus any the comparison with the latest candidate classifies nowhere.
        unknown = tuple(sorted({k[len("unclassified:"):] for k in changed
                                if k.startswith("unclassified:")} | (
            {p.decode("utf-8", "backslashreplace") for p in exposure.unknown}
            - {path for path, _, _ in skipped}
            if gates_state.get(gate.id) == "unknown" else set())))
        if not projections[gate.id].complete or unknown:
            decision = "unknown"
        elif changed:
            decision = "stale"
        else:
            decision = "retained"
        # A changed input whose normalized identity did not change (24.02).
        normalized = contracts[gate.id].inputs
        ignored = tuple((p.decode("utf-8", "backslashreplace"), normalized.normalizer(p))
                        for p in changes.paths
                        if normalized.normalize and normalized.normalizer(p)
                        and f"path:{p.hex()}" in new
                        and old.get(f"path:{p.hex()}") == new[f"path:{p.hex()}"])
        rows.append(Explanation(gate.id, decision, changed, matched, unknown, deps, skipped,
                                ignored))
    return tuple(rows)


def preview(book: CaseBook, case_id: TypedID, observed: CapturedCandidate,
            policy: InputPolicy, *, content=None) -> dict[str, str]:
    """Each gate's decision for the observed candidate, without a refresh event."""
    return {row.gate: row.decision
            for row in explain(book, case_id, observed, policy, content=content)}


@dataclass(frozen=True, slots=True)
class RuleCase:
    name: str
    before: Inventory
    after: Inventory
    expected: tuple[tuple[str, str], ...]   # gate -> affected, unaffected or unknown


def rule_exclusions(policy: InputPolicy, gates: dict[str, tuple[InputContract, bool]],
                    cases: tuple[RuleCase, ...]) -> tuple[dict, ...]:
    """Every per-gate exclusion (24.01) and exclusion overlap each fixture exercises."""
    rows = []
    for case in cases:
        found = classify(diff(case.before, case.after), policy, gates)
        rows += [{"case": case.name, "gate": gate, "path": path.decode("utf-8", "backslashreplace"),
                  "rule": rule, "reason": reason} for gate, path, rule, reason in found.excluded]
        rows += [{"case": case.name, "gate": gate, "path": path.decode("utf-8", "backslashreplace"),
                  "rule": rule, "reason": "overlaps a declared input of the gate; it stays "
                                          "an input"} for gate, path, rule in found.exclusion_overlaps]
    return tuple(rows)


def rule_test(policy: InputPolicy, gates: dict[str, tuple[InputContract, bool]],
              cases: tuple[RuleCase, ...]) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Run rule fixtures; return each case's mismatches (empty when it passes)."""
    if not isinstance(cases, tuple) or any(not isinstance(c, RuleCase) for c in cases):
        raise InvalidRequest("rule tests are a tuple of RuleCase fixtures")
    report = []
    for case in cases:
        actual = dict(classify(diff(case.before, case.after), policy, gates).gates)
        expected = dict(case.expected)
        if set(expected) != set(gates):
            raise InvalidRequest(f"rule case {case.name} must state an expectation for every gate")
        report.append((case.name, tuple(f"{g}: expected {expected[g]}, got {actual[g]}"
                                        for g in sorted(gates) if actual[g] != expected[g])))
    return tuple(report)
