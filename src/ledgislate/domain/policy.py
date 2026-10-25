"""Frozen policy revisions and exact comparisons between two revisions.

A snapshot is self-contained: it keeps every normative fact needed to explain a
historical obligation without consulting a later catalogue. Identities are
SHA-256 digests of canonical JSON over supplied values. Input-rule and runner
identities are admitted facts; compiling rules and running commands are separate
boundaries. Nothing here reads files, activates configuration or publishes.
"""

from dataclasses import dataclass
import hashlib
import json

from .catalogue import AuthoredWeight, EvidencePolicy, InputContract
from .errors import InvalidRequest
from .graphs import Edge, Graph
from .population import ProfilePopulation
from .profiles import ResolvedProfile, resolve_profile
from .weight_limits import WeightLimitReport, validate_maximum


Facts = tuple[tuple[str, str], ...]

_NARROWINGS = ("gate_removed", "requirement_weakened", "relationship_removed",
               "empty_profile_allowed", "satisfaction_widened", "weight_limit_relaxed")
# Aspects that alter what a recorded result certifies, in report order.
_CONTRACT_ASPECTS = ("description", "inputs", "evidence", "input_rules", "runner")


def _digest(domain: str, value: object) -> str:
    raw = json.dumps([domain, value], sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _text(value: object, label: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise InvalidRequest(f"{label} must be a nonblank string")


def _facts(value: object, label: str) -> Facts:
    if not isinstance(value, tuple):
        raise InvalidRequest(f"{label} must be an immutable tuple of string pairs")
    for pair in value:
        if (not isinstance(pair, tuple) or len(pair) != 2
                or not all(isinstance(part, str) and part.strip() for part in pair)):
            raise InvalidRequest(f"{label} must be an immutable tuple of nonblank string pairs")
    if len({pair[0] for pair in value}) != len(value):
        raise InvalidRequest(f"{label} contains a duplicate key")
    return tuple(sorted(value))


def _names(value: tuple[str, ...] | None) -> list[str] | None:
    return None if value is None else list(value)


@dataclass(frozen=True, slots=True)
class GateRevision:
    """Every normative and display fact of one active gate instance.

    The contract identity covers what a result certifies: acceptance prose, the
    input and evidence contracts, referenced input-rule identities and the runner
    definition. Requirement disposition and relationships belong to the profile
    revision instead, so tightening a disposition does not discard evidence.
    A declared input name without a supplied rule identity stays explicitly
    unbound; it is never treated as equal to a later bound rule.
    Authored weight is advisory policy data, excluded from the contract and
    semantic revision so editing an estimate never invalidates a result. So is
    the retention class (27.06): it governs storage, not what a result certifies.
    """

    instance_id: str
    definition_id: str
    dimensions: tuple[tuple[str, str], ...]
    requirement: str
    title: str
    description: str
    inputs: InputContract
    evidence: EvidencePolicy
    input_rules: tuple[tuple[str, str | None], ...] = ()
    runner: str | None = None
    satisfaction: tuple[str, ...] = ()
    weight: AuthoredWeight | None = None
    # 27.06: retention class of this gate's evidence; storage policy, not certification.
    retention: str | None = None

    def __post_init__(self) -> None:
        _text(self.instance_id, "gate instance ID")
        _text(self.definition_id, "gate definition ID")
        if self.requirement not in ("required", "optional"):
            raise InvalidRequest("a gate revision describes an active required or optional instance")
        if not isinstance(self.title, str) or not isinstance(self.description, str):
            raise InvalidRequest("gate revision text must be strings")
        if not isinstance(self.inputs, InputContract) or not isinstance(self.evidence, EvidencePolicy):
            raise InvalidRequest("gate revision needs its input and evidence contracts")
        if self.runner is not None:
            _text(self.runner, "runner identity")
        if (not isinstance(self.input_rules, tuple) or any(
                not isinstance(pair, tuple) or len(pair) != 2 or not isinstance(pair[0], str)
                or not (pair[1] is None or (isinstance(pair[1], str) and pair[1].strip()))
                for pair in self.input_rules)):
            raise InvalidRequest("input rules must be name/identity pairs")
        if (not isinstance(self.satisfaction, tuple)
                or any(item not in ("not_applicable", "waiver") for item in self.satisfaction)
                or tuple(sorted(set(self.satisfaction))) != self.satisfaction):
            raise InvalidRequest("satisfaction is a sorted tuple of waiver/not_applicable")
        if tuple(name for name, _ in self.input_rules) != _referenced(self.inputs):
            raise InvalidRequest("input rules must cover exactly the declared input names")
        if self.retention is not None and (not isinstance(self.retention, str)
                                           or not self.retention.strip()):
            raise InvalidRequest("a gate's retention class is a nonblank name")
        if self.weight is not None:
            if not isinstance(self.weight, AuthoredWeight):
                raise InvalidRequest("gate weight must be an AuthoredWeight or absent")
            self.weight.__post_init__()

    def aspects(self) -> dict[str, object]:
        return {
            "description": self.description,
            "inputs": [self.inputs.mode, _names(self.inputs.sets),
                       _names(self.inputs.context), _names(self.inputs.artifacts)] + (
                # 24.01; absent exclusions keep earlier contract identities exactly.
                [[[[[item.kind, item.pattern.hex()] for item in rule.include], rule.reason]
                  for rule in self.inputs.exclude]] if self.inputs.exclude else []) + (
                # 24.02; tagged, and absent normalizations keep identities exactly.
                [["normalize", [[[[item.kind, item.pattern.hex()] for item in rule.include],
                                 rule.normalizer] for rule in self.inputs.normalize]]]
                if self.inputs.normalize else []),
            "evidence": (_names(self.evidence.accept) if self.evidence.report is None and self.evidence.execution is None else
                         {"accept": _names(self.evidence.accept),
                          **({"report": self.evidence.report.document()} if self.evidence.report else {}),
                          **({"execution": self.evidence.execution} if self.evidence.execution else {})}),
            "input_rules": [list(pair) for pair in self.input_rules],
            "runner": self.runner,
        }

    @property
    def contract(self) -> str:
        return _digest("ledgislate.gate-contract.v1", [
            self.definition_id, [list(pair) for pair in self.dimensions], self.aspects()])


def _referenced(inputs: InputContract) -> tuple[str, ...]:
    names: set[str] = set()
    for group in (inputs.sets, inputs.context, inputs.artifacts):
        names.update(group or ())
    return tuple(sorted(names))


@dataclass(frozen=True, slots=True)
class PolicySnapshot:
    """One captured profile revision: population, graph and gate revisions.

    `id` is the semantic revision. `presentation_id` covers display titles and
    authored weights, so estimate edits do not disturb any obligation.
    `source_digest` identifies the authored bytes the capture was resolved from.
    """

    population: ProfilePopulation
    graph: Graph
    gates: tuple[GateRevision, ...]
    profile_title: str
    source_digest: str
    id: str = ""
    presentation_id: str = ""
    max_gate_weight_ms: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.population, ProfilePopulation) or not isinstance(self.graph, Graph):
            raise InvalidRequest("policy snapshot needs a population and graph")
        self.population.__post_init__()
        self.graph.__post_init__()
        if (not isinstance(self.gates, tuple)
                or any(not isinstance(item, GateRevision) for item in self.gates)):
            raise InvalidRequest("policy gates must be an immutable tuple of GateRevision")
        if not isinstance(self.profile_title, str):
            raise InvalidRequest("profile title must be a string")
        _text(self.source_digest, "catalogue source digest")
        active = tuple((item.id, item.definition_id, item.dimensions, item.requirement)
                       for item in self.population.instances if item.requirement != "disabled")
        for item in self.gates:
            item.__post_init__()
        if tuple((item.instance_id, item.definition_id, item.dimensions, item.requirement)
                 for item in self.gates) != active:
            raise InvalidRequest("gate revisions must describe exactly the active population")
        if set(self.graph.nodes) != {row[0] for row in active}:
            raise InvalidRequest("policy graph nodes differ from the active population")
        validate_maximum(self.max_gate_weight_ms)
        semantic_body = {
            "profile": self.population.profile_id, "action": self.population.action,
            "allow_empty": self.population.allow_empty,
            "instances": [[item.id, item.requirement] for item in self.population.instances],
            "edges": [[edge.dependent, edge.prerequisite, edge.kind] for edge in self.graph.edges],
            "contracts": [[item.instance_id, item.contract] for item in self.gates],
            "satisfaction": [[item.instance_id, list(item.satisfaction)] for item in self.gates
                             if item.satisfaction]}
        # No ceiling preserves historical semantic identities exactly. The
        # ceiling is policy, while changing an estimate still is not a contract.
        if self.max_gate_weight_ms is not None:
            semantic_body["max_gate_weight_ms"] = self.max_gate_weight_ms
        semantic = _digest("ledgislate.policy.v1", semantic_body)
        display = {
            "profile": self.profile_title,
            "titles": [[item.instance_id, item.title] for item in self.gates]}
        # Preserve the existing identity of a snapshot with no authored weights.
        # Every present estimate is still bound by the presentation identity,
        # including its precedence mode and an explicitly authored zero.
        weights = [[item.instance_id, item.weight.duration_ms, item.weight.mode]
                   for item in self.gates if item.weight is not None]
        if weights:
            display["weights"] = weights
        # 27.06: likewise, a retention class changes presentation, never a contract.
        retention = [[item.instance_id, item.retention] for item in self.gates
                     if item.retention is not None]
        if retention:
            display["retention"] = retention
        presentation = _digest("ledgislate.policy-presentation.v1", display)
        for name, expected in (("id", semantic), ("presentation_id", presentation)):
            if getattr(self, name) not in ("", expected):
                raise InvalidRequest("policy snapshot identity differs from its content")
            object.__setattr__(self, name, expected)

    @property
    def contracts(self) -> tuple[tuple[str, str], ...]:
        return tuple((item.instance_id, item.contract) for item in self.gates)


def _snapshot_policy(resolved: ResolvedProfile, *, input_rules: Facts = (),
                     runners: Facts = ()) -> PolicySnapshot:
    """Build a preview snapshot, including a potentially unsupported ceiling.

    Admission belongs to capture_policy, freeze_policy and refresh_policy.
    Keeping preview construction separate permits explicit repair of an
    overweight authored catalogue without silently editing its population.

    `input_rules` maps a declared input name to its compiled rule identity and
    `runners` maps a member gate definition to its runner definition identity.
    A fact naming nothing in this profile rejects rather than being ignored.
    """
    if (not isinstance(resolved, ResolvedProfile) or not hasattr(resolved.profile, "id")
            or resolve_profile(resolved.catalogue, resolved.profile.id) != resolved):
        raise InvalidRequest("policy capture requires a profile matching its captured catalogue")
    rules = dict(_facts(input_rules, "input rules"))
    commands = dict(_facts(runners, "runners"))
    definitions = {item.id: item for item in resolved.definitions}
    if commands.keys() - definitions.keys():
        raise InvalidRequest("runner names a gate definition outside the profile")
    gates = []
    used: set[str] = set()
    for instance in resolved.population.instances:
        if instance.requirement == "disabled":
            continue
        definition = definitions[instance.definition_id]
        names = _referenced(definition.inputs)
        used.update(names)
        gates.append(GateRevision(
            instance.id, definition.id, instance.dimensions, instance.requirement,
            definition.title, definition.description, definition.inputs, definition.evidence,
            tuple((name, rules.get(name)) for name in names), commands.get(definition.id),
            definition.satisfaction, definition.weight, definition.retention))
    if rules.keys() - used:
        raise InvalidRequest("input rule is not declared by any active gate in the profile")
    return PolicySnapshot(resolved.population, resolved.graph, tuple(gates),
                          resolved.profile.title,
                          "sha256:" + hashlib.sha256(resolved.catalogue.source).hexdigest(),
                          max_gate_weight_ms=resolved.profile.max_gate_weight_ms)


def capture_policy(resolved: ResolvedProfile, *, input_rules: Facts = (),
                   runners: Facts = ()) -> PolicySnapshot:
    """Admit a new policy using known authored estimates, before any executions."""
    snapshot = _snapshot_policy(resolved, input_rules=input_rules, runners=runners)
    from .weights import policy_weight_limit
    policy_weight_limit(snapshot).require_supported()
    return snapshot


@dataclass(frozen=True, slots=True, order=True)
class Narrowing:
    """One exact way a new revision demands less than the old one."""

    kind: str
    subject: str

    def __post_init__(self) -> None:
        if self.kind not in _NARROWINGS:
            raise InvalidRequest("unknown scope narrowing kind")
        _text(self.subject, "narrowing subject")


@dataclass(frozen=True, slots=True)
class ScopeDecision:
    """An auditable acceptance of exactly the named narrowed obligations."""

    reason: str
    narrowings: tuple[Narrowing, ...]

    def __post_init__(self) -> None:
        _text(self.reason, "scope decision reason")
        if (not isinstance(self.narrowings, tuple) or not self.narrowings
                or any(not isinstance(item, Narrowing) for item in self.narrowings)):
            raise InvalidRequest("a scope decision names at least one exact narrowing")
        if len(set(self.narrowings)) != len(self.narrowings):
            raise InvalidRequest("duplicate scope narrowing")
        object.__setattr__(self, "narrowings", tuple(sorted(self.narrowings)))


@dataclass(frozen=True, slots=True)
class GateChange:
    """Changed aspects of one gate present in both revisions."""

    gate_id: str
    old_contract: str
    new_contract: str
    aspects: tuple[str, ...]

    @property
    def recertify(self) -> bool:
        return self.old_contract != self.new_contract


@dataclass(frozen=True, slots=True)
class PolicyChange:
    """Exact old/new obligations between two snapshots of one profile.

    `kind` is `identical`, `presentation` (titles or authored weight) or `semantic`.
    """

    old_id: str
    new_id: str
    kind: str
    added: tuple[tuple[str, str], ...] = ()
    removed: tuple[tuple[str, str], ...] = ()
    changed: tuple[GateChange, ...] = ()
    added_edges: tuple[Edge, ...] = ()
    removed_edges: tuple[Edge, ...] = ()
    narrowings: tuple[Narrowing, ...] = ()
    weight_limit_change: tuple[int | None, int | None] | None = None
    weight_limit: WeightLimitReport | None = None


def compare_policies(old: PolicySnapshot, new: PolicySnapshot) -> PolicyChange:
    """Explain a revision change without deciding whether it may be applied."""
    for value in (old, new):
        if not isinstance(value, PolicySnapshot):
            raise InvalidRequest("policy comparison requires two snapshots")
        value.__post_init__()
    if (old.population.profile_id != new.population.profile_id
            or old.population.action != new.population.action):
        raise InvalidRequest("a policy revision keeps its profile and action; open a new case")
    before = {item.instance_id: item for item in old.gates}
    after = {item.instance_id: item for item in new.gates}
    narrowings = [Narrowing("gate_removed", name) for name, item in before.items()
                  if name not in after and item.requirement == "required"]
    changed = []
    for name in sorted(before.keys() & after.keys()):
        left, right = before[name], after[name]
        old_aspects, new_aspects = left.aspects(), right.aspects()
        aspects = [key for key in _CONTRACT_ASPECTS if old_aspects[key] != new_aspects[key]]
        if left.requirement != right.requirement:
            aspects.append("requirement")
            if left.requirement == "required":
                narrowings.append(Narrowing("requirement_weakened", name))
        if left.satisfaction != right.satisfaction:
            aspects.append("satisfaction")
            if set(right.satisfaction) - set(left.satisfaction):
                narrowings.append(Narrowing("satisfaction_widened", name))
        if left.title != right.title:
            aspects.append("title")
        if left.weight != right.weight:
            aspects.append("weight")
        if aspects:
            changed.append(GateChange(name, left.contract, right.contract, tuple(aspects)))
    old_edges, new_edges = set(old.graph.edges), set(new.graph.edges)
    removed_edges = tuple(sorted(old_edges - new_edges,
                                 key=lambda e: (e.dependent, e.prerequisite, e.kind)))
    # A dropped readiness or certification edge of a surviving gate demands
    # less than before. Ordering-only edges never carried an obligation.
    narrowings.extend(Narrowing("relationship_removed",
                                f"{edge.dependent} {edge.kind} {edge.prerequisite}")
                      for edge in removed_edges
                      if edge.dependent in after and edge.kind != "after")
    if new.population.allow_empty and not old.population.allow_empty:
        narrowings.append(Narrowing("empty_profile_allowed", old.population.profile_id))
    limit_change = (None if old.max_gate_weight_ms == new.max_gate_weight_ms else
                    (old.max_gate_weight_ms, new.max_gate_weight_ms))
    if (old.max_gate_weight_ms is not None
            and (new.max_gate_weight_ms is None
                 or new.max_gate_weight_ms > old.max_gate_weight_ms)):
        narrowings.append(Narrowing("weight_limit_relaxed", old.population.profile_id))
    from .weights import policy_weight_limit
    limit = policy_weight_limit(new) if new.max_gate_weight_ms is not None else None
    kind = ("semantic" if old.id != new.id else
            "presentation" if old.presentation_id != new.presentation_id else "identical")
    return PolicyChange(
        old.id, new.id, kind,
        tuple(sorted((name, item.requirement) for name, item in after.items()
                     if name not in before)),
        tuple(sorted((name, item.requirement) for name, item in before.items()
                     if name not in after)),
        tuple(changed),
        tuple(sorted(new_edges - old_edges, key=lambda e: (e.dependent, e.prerequisite, e.kind))),
        removed_edges, tuple(sorted(narrowings)), limit_change, limit)


@dataclass(frozen=True, slots=True)
class PolicyRefresh:
    """Permanent receipt of one applied refresh, including the prior snapshot.

    `retired` keeps the epoch of every dropped runtime gate so a later revision
    that restores the gate starts beyond every earlier ticket. `retained` and
    `recertify` name the exact selected results kept current or left stale.
    """

    revision: int
    reason: str
    previous: PolicySnapshot
    change: PolicyChange
    retired: tuple[tuple[str, int], ...] = ()
    retained: tuple[tuple[str, str], ...] = ()
    recertify: tuple[tuple[str, str], ...] = ()
    scope_decision: ScopeDecision | None = None

    def __post_init__(self) -> None:
        if type(self.revision) is not int or self.revision < 1:
            raise InvalidRequest("refresh revision must be a positive integer")
        _text(self.reason, "refresh reason")
        if not isinstance(self.previous, PolicySnapshot) or not isinstance(self.change, PolicyChange):
            raise InvalidRequest("refresh receipt needs its prior snapshot and exact change")
        if self.previous.id != self.change.old_id:
            raise InvalidRequest("refresh receipt change differs from its prior snapshot")
        if self.change.weight_limit is not None:
            if (not isinstance(self.change.weight_limit, WeightLimitReport)
                    or self.change.weight_limit.profile_id != self.previous.population.profile_id):
                raise InvalidRequest("refresh receipt needs its exact profile weight check")
            self.change.weight_limit.require_supported()
        if self.scope_decision is not None and not isinstance(self.scope_decision, ScopeDecision):
            raise InvalidRequest("scope decision must be a ScopeDecision")
        decided = self.scope_decision.narrowings if self.scope_decision else ()
        if decided != self.change.narrowings:
            raise InvalidRequest("refresh receipt needs a decision for exactly its narrowings")
