"""Input policy, change classification and the unknown-change fallback.

Every changed path is classified against the declared input sets and the
explicit irrelevant classifications. A path in a gate's sets, or in a global
set, affects that gate; global inputs affect every declared-input gate whatever
its local exclusions. A path that no set and no irrelevant classification
covers is unknown, and the policy's fallback applies: by default every required
gate becomes unknown, never silently unaffected. Declaring a path irrelevant
needs a written reason, and the classification is part of each set's rule
identity, so changing it is a policy revision rather than a quiet extension of
old evidence. A path both declared and classified irrelevant stays a declared
input: irrelevance never suppresses a relevant match, and the overlap is
reported.
"""

from dataclasses import dataclass

from .catalogue import InputContract
from .changes import Diff
from .errors import InvalidRequest
from .retention import parse_retention
from .identity import digest_value
from .selectors import InputSet, Selector, parse_selector

FALLBACKS = ("invalidate-required", "invalidate-all")
_TOP = frozenset({"schema", "inputs", "input_sets", "coverage", "retention", "execution",
                  "evidence", "catalogue", "rules", "hooks", "output", "workspace"})


@dataclass(frozen=True, slots=True)
class Irrelevant:
    include: tuple[Selector, ...]
    reason: str


@dataclass(frozen=True, slots=True)
class InputPolicy:
    sets: tuple[tuple[str, InputSet], ...]
    global_sets: tuple[str, ...]
    irrelevant: tuple[Irrelevant, ...]
    unknown_changes: str = "invalidate-required"

    @property
    def by_name(self) -> dict[str, InputSet]:
        return dict(self.sets)

    def rule_identities(self) -> tuple[tuple[str, str], ...]:
        """Identity of each set's rule, including globals and irrelevance."""
        def selectors(items):
            return [[s.kind, s.pattern.hex()] for s in items]
        shared = digest_value({
            "globals": list(self.global_sets), "fallback": self.unknown_changes,
            "irrelevant": [[selectors(i.include), i.reason] for i in self.irrelevant]})
        return tuple((name, str(digest_value([selectors(group.include),
                                              selectors(group.exclude), str(shared)])))
                     for name, group in self.sets)


def _selectors(value: object, label: str) -> tuple[Selector, ...]:
    if not isinstance(value, list) or not value:
        raise InvalidRequest(f"{label} is a nonempty list of selectors")
    return tuple(parse_selector(item) for item in value)


def parse_input_policy(config: dict) -> InputPolicy:
    """Admit the input sections of a parsed `ledgislate.toml`, strictly."""
    if type(config) is not dict or config.get("schema") != 1:
        raise InvalidRequest("ledgislate.toml needs schema = 1")
    unknown = set(config) - _TOP
    if unknown:
        raise InvalidRequest(f"unknown configuration tables: {', '.join(sorted(unknown))}")
    inputs = config.get("inputs", {})
    if type(inputs) is not dict or set(inputs) - {"unknown_changes", "global_sets"}:
        raise InvalidRequest("[inputs] accepts unknown_changes and global_sets")
    fallback = inputs.get("unknown_changes", "invalidate-required")
    if fallback not in FALLBACKS:
        raise InvalidRequest(f"unknown_changes is one of {', '.join(FALLBACKS)}")
    raw_sets = config.get("input_sets", {})
    if type(raw_sets) is not dict:
        raise InvalidRequest("[input_sets] is a table of named sets")
    sets = []
    for name, body in sorted(raw_sets.items()):
        if type(body) is not dict or set(body) - {"include", "exclude"} or "include" not in body:
            raise InvalidRequest(f"input set {name} has include and optional exclude only")
        sets.append((name, InputSet(name, _selectors(body["include"], f"{name}.include"),
                                    _selectors(body["exclude"], f"{name}.exclude")
                                    if "exclude" in body else ())))
    globals_ = inputs.get("global_sets", [])
    if not isinstance(globals_, list) or any(g not in raw_sets for g in globals_):
        raise InvalidRequest("global_sets names defined input sets")
    coverage = config.get("coverage", {})
    if type(coverage) is not dict or set(coverage) - {"irrelevant"}:
        raise InvalidRequest("[coverage] accepts irrelevant only")
    irrelevant = []
    for item in coverage.get("irrelevant", []):
        if type(item) is not dict or set(item) != {"include", "reason"}:
            raise InvalidRequest("each coverage.irrelevant entry has include and reason")
        if not isinstance(item["reason"], str) or len(item["reason"].strip()) < 10:
            raise InvalidRequest("an irrelevant classification needs a written reason")
        irrelevant.append(Irrelevant(_selectors(item["include"], "irrelevant.include"),
                                     item["reason"]))
    parse_retention(config)  # Strictly validated here (16.01); only maintenance applies it.
    return InputPolicy(tuple(sets), tuple(globals_), tuple(irrelevant), fallback)


@dataclass(frozen=True, slots=True)
class Classification:
    known: tuple[tuple[bytes, tuple[str, ...]], ...]
    irrelevant: tuple[tuple[bytes, str], ...]
    unknown: tuple[bytes, ...]
    gates: tuple[tuple[str, str], ...]   # gate -> affected, unaffected or unknown
    complete: bool
    overlapping: tuple[tuple[bytes, tuple[str, ...]], ...] = ()
    # 24.01: (gate, path, rule, reason) for unclassified paths a gate excludes, and
    # (gate, path, rule) where a gate's exclusion overlaps one of its own inputs.
    excluded: tuple[tuple[str, bytes, str, str], ...] = ()
    exclusion_overlaps: tuple[tuple[str, bytes, str], ...] = ()


def exclusion_rule(gate: str, index: int) -> str:
    """The stable name of one per-gate exclusion rule, as explanations show it."""
    return f"{gate}#exclude[{index}]"


def excluded_for(gate: str, contract: InputContract, paths) -> tuple[tuple[bytes, str, str], ...]:
    """(path, rule, reason) for each of `paths` the gate's own exclusions name."""
    found = []
    for path in paths:
        hit = contract.exclusion(path)
        if hit is not None:
            found.append((path, exclusion_rule(gate, hit[0]), hit[1].reason))
    return tuple(found)


def unclassified(path: bytes, policy: InputPolicy) -> bool:
    """Whether the policy names `path` in no input set and as no irrelevant path."""
    if not isinstance(path, bytes) or not isinstance(policy, InputPolicy):
        raise InvalidRequest("classification needs path bytes and an input policy")
    return not any(any(s.matches(path) for s in group.include)
                   and not any(s.matches(path) for s in group.exclude)
                   for _, group in policy.sets) and not any(
        any(s.matches(path) for s in item.include) for item in policy.irrelevant)


def classify(changes: Diff, policy: InputPolicy, gates: dict[str, tuple[InputContract, bool]]
             ) -> Classification:
    """Classify every changed path and decide each gate's exposure.

    `gates` maps a gate to its input contract and whether it is required.
    """
    if not isinstance(changes, Diff) or not isinstance(policy, InputPolicy):
        raise InvalidRequest("classification needs a diff and an input policy")
    sets = policy.by_name
    known, irrelevant, unknown, overlapping = [], [], [], []
    for path in changes.paths:
        matching = tuple(name for name, group in policy.sets
                         if any(s.matches(path) for s in group.include)
                         and not any(s.matches(path) for s in group.exclude))
        reasons = [i.reason for i in policy.irrelevant if any(s.matches(path) for s in i.include)]
        if matching and reasons:
            # An irrelevant classification never suppresses a declared input; the
            # overlap is reported so the policy author can see it.
            overlapping.append((path, matching))
        if matching:
            known.append((path, matching))
        elif reasons:
            irrelevant.append((path, reasons[0]))
        else:
            unknown.append(path)
    globals_ = set(policy.global_sets)
    exposure, excluded, overlaps = [], [], []
    for gate, (contract, required) in sorted(gates.items()):
        if contract.mode == "candidate":
            exposure.append((gate, "affected" if changes.paths else "unaffected"))
            continue
        own = set(contract.sets or ()) | globals_
        missing = own - set(sets)
        if missing:
            raise InvalidRequest(f"gate {gate} names undefined sets: {', '.join(sorted(missing))}")
        mine = [path for path, names in known if set(names) & own]
        # An exclusion never removes one of the gate's own or global inputs.
        overlaps += [(gate, path, rule) for path, rule, _ in excluded_for(gate, contract, mine)]
        skipped = excluded_for(gate, contract, unknown)
        excluded += [(gate, path, rule, reason) for path, rule, reason in skipped]
        remaining = set(unknown) - {path for path, _, _ in skipped}
        if mine:
            state = "affected"
        elif (remaining or not changes.complete) and (
                required or policy.unknown_changes == "invalidate-all"):
            state = "unknown"
        else:
            state = "unaffected"
        exposure.append((gate, state))
    return Classification(tuple(known), tuple(irrelevant), tuple(unknown), tuple(exposure),
                          changes.complete, tuple(overlapping), tuple(excluded), tuple(overlaps))
