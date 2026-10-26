"""Pure qualification decisions over explicitly admitted, immutable facts.

Projection entries are supplied input identities, not filesystem paths to read.
Capture, selector compilation, canonical object IDs and durable publication are
separate boundaries. These operations neither discover facts nor perform I/O.
"""

from dataclasses import dataclass, field, replace

from .errors import Conflict, InvalidRequest, NotReady
from .graphs import Edge, Graph, GraphAnalysis, analyze_graph
from .policy import PolicyRefresh, PolicySnapshot
from .population import ProfilePopulation
from .report_contract import ReportProof


def _text(value: object, label: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise InvalidRequest(f"{label} must be a nonblank string")


def _number(value: object, label: str) -> None:
    if type(value) is not int or value < 0:
        raise InvalidRequest(f"{label} must be a nonnegative integer")


def _flag(value: object, label: str) -> None:
    if type(value) is not bool:
        raise InvalidRequest(f"{label} must be a boolean")


def _tuple(value: object, kind: type, label: str) -> None:
    if not isinstance(value, tuple) or any(not isinstance(x, kind) for x in value):
        raise InvalidRequest(f"{label} must be an immutable tuple of {kind.__name__}")


def _names(value: object, label: str) -> None:
    _tuple(value, str, label)
    for name in value:
        _text(name, label)
    if len(set(value)) != len(value):
        raise InvalidRequest(f"duplicate {label}")


@dataclass(frozen=True, slots=True)
class Projection:
    """Complete set of admitted input identities, with explicit uncertainty.

    A value may be a digest or a lossless identity from an adapter. Equality is
    order independent and accounts for every entry. No hashing or path matching
    is inferred here; incomplete observations can never prove equivalence.
    """

    entries: tuple[tuple[str, str], ...] = ()
    complete: bool = True

    def __post_init__(self) -> None:
        _tuple(self.entries, tuple, "projection entries")
        names = []
        for entry in self.entries:
            if len(entry) != 2:
                raise InvalidRequest("projection entries must be name/value pairs")
            key, value = entry
            _text(key, "projection key")
            if not isinstance(value, str):
                raise InvalidRequest("projection identities must be strings")
            names.append(key)
        if len(set(names)) != len(names):
            raise InvalidRequest("duplicate projection key")
        _flag(self.complete, "projection completeness")
        object.__setattr__(self, "entries", tuple(sorted(self.entries)))


@dataclass(frozen=True, slots=True)
class Candidate:
    id: str
    content_id: str
    complete: bool = True
    unknown_inputs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _text(self.id, "candidate ID")
        _text(self.content_id, "candidate content identity")
        _flag(self.complete, "candidate completeness")
        _names(self.unknown_inputs, "unknown input")


@dataclass(frozen=True, slots=True)
class Selection:
    gate_id: str
    result_id: str
    epoch: int

    def __post_init__(self) -> None:
        _text(self.gate_id, "gate ID")
        _text(self.result_id, "result ID")
        _number(self.epoch, "selection epoch")


@dataclass(frozen=True, slots=True)
class Result:
    id: str
    gate_id: str
    candidate_id: str
    epoch: int
    outcome: str
    projection: Projection
    contract: str = "v1"
    origin: str = "assertion"
    consumed: tuple[Selection, ...] = ()
    report: ReportProof | None = None

    def __post_init__(self) -> None:
        for label in ("id", "gate_id", "candidate_id", "contract", "origin"):
            _text(getattr(self, label), f"result {label}")
        _number(self.epoch, "result epoch")
        if self.outcome not in ("passed", "failed", "interrupted", "not_run"):
            raise InvalidRequest("unknown recorded outcome")
        if not isinstance(self.projection, Projection):
            raise InvalidRequest("result projection must be a Projection")
        if self.report is not None:
            if not isinstance(self.report, ReportProof):
                raise InvalidRequest("a result report must be an admitted ReportProof")
            binding = self.report.binding
            if (binding.gate, binding.candidate, binding.epoch, binding.contract) != (
                    self.gate_id, self.candidate_id, self.epoch, self.contract):
                raise InvalidRequest("result contradicts its structured report binding")
        _tuple(self.consumed, Selection, "consumed selections")
        if len({s.gate_id for s in self.consumed}) != len(self.consumed):
            raise InvalidRequest("duplicate consumed gate")


@dataclass(frozen=True, slots=True)
class Gate:
    id: str
    epoch: int
    projection: Projection
    required: bool = True
    contract: str = "v1"
    selected: str | None = None
    requires: tuple[str, ...] = ()
    consumes: tuple[str, ...] = ()
    after: tuple[str, ...] = ()
    # Explicitly selecting preexisting results needs its own monotonic fence:
    # A -> B -> A otherwise restores both the selected ID and result history.
    # Older encoded gates omit this field and are admitted with the zero default.
    selection_revision: int = 0

    def __post_init__(self) -> None:
        _text(self.id, "gate ID")
        _number(self.epoch, "gate epoch")
        _number(self.selection_revision, "gate selection revision")
        _flag(self.required, "required disposition")
        _text(self.contract, "gate contract")
        if self.selected is not None:
            _text(self.selected, "selected result ID")
        if not isinstance(self.projection, Projection):
            raise InvalidRequest("gate projection must be a Projection")
        for edge in ("requires", "consumes", "after"):
            _names(getattr(self, edge), edge)


@dataclass(frozen=True, slots=True)
class ResetEvent:
    reason: str
    epochs: tuple[tuple[str, int], ...]
    revision: int

    def __post_init__(self) -> None:
        _text(self.reason, "reset reason")
        _number(self.revision, "reset revision")
        _tuple(self.epochs, tuple, "reset epochs")
        for pair in self.epochs:
            if len(pair) != 2:
                raise InvalidRequest("reset epochs must be gate/epoch pairs")
            _text(pair[0], "reset gate ID")
            _number(pair[1], "reset epoch")
        if len({p[0] for p in self.epochs}) != len(self.epochs):
            raise InvalidRequest("duplicate reset gate")


@dataclass(frozen=True, slots=True)
class Qualification:
    """One captured population, including required gates without a result.

    The policy resolver must supply the full population. Removed historical
    results may remain in results; selection must resolve to an exact record.
    Revision is a logical precondition, not a claim of durable publication.
    """

    id: str
    candidate: Candidate
    policy_id: str
    gates: tuple[Gate, ...]
    results: tuple[Result, ...] = ()
    revision: int = 0
    unavailable: tuple[str, ...] = ()
    withdrawn: tuple[str, ...] = ()
    closed: bool = False
    allow_empty: bool = False
    reset_events: tuple[ResetEvent, ...] = ()
    population: ProfilePopulation | None = None
    _captured_population: ProfilePopulation | None = field(
        default=None, repr=False, compare=False, kw_only=True)
    graph: Graph | None = None
    _captured_graph: Graph | None = field(
        default=None, repr=False, compare=False, kw_only=True)
    policy: PolicySnapshot | None = None
    policy_events: tuple[PolicyRefresh, ...] = ()
    _captured_policy: tuple | None = field(
        default=None, repr=False, compare=False, kw_only=True)

    def __post_init__(self) -> None:
        _text(self.id, "qualification ID")
        _text(self.policy_id, "policy ID")
        if not isinstance(self.candidate, Candidate):
            raise InvalidRequest("candidate must be a Candidate")
        _tuple(self.gates, Gate, "gates")
        _tuple(self.results, Result, "results")
        _tuple(self.reset_events, ResetEvent, "reset events")
        _number(self.revision, "revision")
        _flag(self.closed, "closed")
        _flag(self.allow_empty, "empty profile disposition")
        _names(self.unavailable, "unavailable result ID")
        _names(self.withdrawn, "withdrawn result ID")
        if len({g.id for g in self.gates}) != len(self.gates):
            raise InvalidRequest("duplicate gate ID")
        # Ordinary dataclass transitions retain this capture. Population changes
        # need an explicit future policy-refresh boundary, not runtime row edits.
        # This is API discipline over admitted facts, not a Python sandbox.
        if self._captured_population is not None:
            if (not isinstance(self._captured_population, ProfilePopulation)
                    or self.population != self._captured_population):
                raise InvalidRequest("captured profile population cannot be replaced or removed")
        if self.population is not None:
            if not isinstance(self.population, ProfilePopulation):
                raise InvalidRequest("population must be a ProfilePopulation")
            self.population.__post_init__()
            if self.allow_empty != self.population.allow_empty:
                raise InvalidRequest("empty-profile disposition differs from frozen policy")
            active = {item.id: item for item in self.population.instances
                      if item.requirement != "disabled"}
            for gate in self.gates:
                if gate.id not in active:
                    raise InvalidRequest("runtime gate is outside the active frozen population")
                if gate.required != (active[gate.id].requirement == "required"):
                    raise InvalidRequest("runtime gate requirement differs from frozen policy")
            object.__setattr__(self, "_captured_population", self.population)
        if self._captured_graph is not None and self.graph != self._captured_graph:
            raise InvalidRequest("captured dependency graph cannot be replaced or removed")
        if self.graph is not None:
            if not isinstance(self.graph, Graph):
                raise InvalidRequest("graph must be a Graph")
            self.graph.__post_init__()
            nodes = ({item.id for item in self.population.instances
                      if item.requirement != "disabled"} if self.population is not None
                     else {gate.id for gate in self.gates})
            if set(self.graph.nodes) != nodes:
                raise InvalidRequest("graph nodes differ from the full active population")
            relationships = _relationships(self.graph)
            for gate in self.gates:
                for kind in ("requires", "after", "consumes"):
                    if set(getattr(gate, kind)) != set(relationships[gate.id][kind]):
                        raise InvalidRequest("runtime relationships differ from the frozen graph")
            object.__setattr__(self, "_captured_graph", self.graph)
        # A frozen policy revision changes only through the explicit refresh
        # transition, which builds a successor value with a permanent receipt.
        if (self._captured_policy is not None
                and (self.policy, self.policy_events) != self._captured_policy):
            raise InvalidRequest("frozen policy revision changes only through explicit refresh")
        _tuple(self.policy_events, PolicyRefresh, "policy refresh receipts")
        if self.policy is None:
            if self.policy_events:
                raise InvalidRequest("refresh receipts require a frozen policy")
        else:
            if not isinstance(self.policy, PolicySnapshot):
                raise InvalidRequest("policy must be a PolicySnapshot")
            self.policy.__post_init__()
            if (self.policy_id != self.policy.id or self.population != self.policy.population
                    or self.graph != self.policy.graph):
                raise InvalidRequest("qualification differs from its frozen policy revision")
            contracts = dict(self.policy.contracts)
            if any(gate.contract != contracts[gate.id] for gate in self.gates):
                raise InvalidRequest("runtime gate contract differs from its frozen revision")
            object.__setattr__(self, "_captured_policy", (self.policy, self.policy_events))
        records = {r.id: r for r in self.results}
        if len(records) != len(self.results):
            raise InvalidRequest("duplicate result ID")
        if (set(self.unavailable) | set(self.withdrawn)) - records.keys():
            raise InvalidRequest("unknown unavailable/withdrawn result ID")
        for gate in self.gates:
            if gate.selected is not None:
                result = records.get(gate.selected)
                if result is None or result.gate_id != gate.id:
                    raise InvalidRequest("selection must resolve to its gate's exact result")


@dataclass(frozen=True, slots=True)
class GateEvaluation:
    gate_id: str
    outcome: str | None
    applicability: str
    ready: bool
    reasons: tuple[str, ...] = ()
    readiness_blockers: tuple[Edge, ...] = ()
    validity_blockers: tuple[Edge, ...] = ()

    @property
    def state(self) -> str:
        """Fixture vocabulary; callers should prefer the separate dimensions."""
        if self.applicability in ("missing", "reset_required"):
            return self.applicability
        if self.outcome not in (None, "passed"):
            return self.outcome
        return self.applicability


@dataclass(frozen=True, slots=True)
class Evaluation:
    gates: tuple[GateEvaluation, ...]
    ready: bool
    profile_id: str | None = None
    missing_runtime: tuple[str, ...] = ()
    disabled: tuple[str, ...] = ()
    empty: bool = False
    allow_empty: bool = False
    reasons: tuple[str, ...] = ()
    analysis: GraphAnalysis | None = None


def _relationships(graph: Graph) -> dict[str, dict[str, tuple[str, ...]]]:
    edges = {name: {kind: [] for kind in ("requires", "after", "consumes")}
             for name in graph.nodes}
    for edge in graph.edges:
        edges[edge.dependent][edge.kind].append(edge.prerequisite)
    return {name: {kind: tuple(values) for kind, values in kinds.items()}
            for name, kinds in edges.items()}


def evaluate(qualification: Qualification) -> Evaluation:
    """Decide clearance without changing records or looking up external state."""
    if not isinstance(qualification, Qualification):
        raise InvalidRequest("evaluation requires a Qualification")
    qualification.__post_init__()
    admitted = {g.id: g for g in qualification.gates}
    population = qualification.population
    relationships = (_relationships(qualification.graph)
                     if qualification.graph is not None else {})
    if population is None:
        gates = admitted
        missing_runtime = disabled = ()
    else:
        active = tuple(item for item in population.instances if item.requirement != "disabled")
        missing_runtime = tuple(item.id for item in active if item.id not in admitted)
        disabled = tuple(item.id for item in population.instances if item.requirement == "disabled")
        # A missing projection is an unsatisfied obligation, never permission to
        # infer an epoch, select a historical pass or admit complete inputs.
        gates = {item.id: admitted[item.id] if item.id in admitted else Gate(
            item.id, 0, Projection(complete=False), required=item.requirement == "required",
            **relationships.get(item.id, {}))
                 for item in active}
    records = {r.id: r for r in qualification.results}
    # Process every node and edge, including optional and currently missing rows.
    # 'after' governs scheduling only; it does not invalidate an earlier result.
    graph = qualification.graph or Graph(tuple(gates), tuple(
        Edge(gate.id, parent, kind) for gate in gates.values()
        for kind in ("requires", "after", "consumes") for parent in getattr(gate, kind)))
    analysis = analyze_graph(graph)
    decisions: dict[str, GateEvaluation] = {}
    unavailable, withdrawn = set(qualification.unavailable), set(qualification.withdrawn)
    # Each gate's structured-report policy, looked up once (30.06); the first
    # revision naming an instance wins, as the per-gate search did.
    reports: dict = {}
    for item in (qualification.policy.gates if qualification.policy else ()):
        reports.setdefault(item.instance_id, item.evidence.report)
    for name in analysis.readiness_order:
        gate = gates[name]
        result = records.get(gate.selected)
        outcome = result.outcome if result else None
        if result is None:
            applicability = "missing"
        elif result.epoch != gate.epoch:
            applicability = "reset_required"
        elif result.id in withdrawn:
            applicability = "withdrawn"
        elif result.id in unavailable:
            applicability = "unavailable"
        elif not (qualification.candidate.complete and gate.projection.complete
                  and result.projection.complete):
            applicability = "unknown"
        elif gate.contract != result.contract:
            applicability = "stale"
        elif gate.required and _unknown_for(qualification, name):
            applicability = "unknown"
        elif gate.projection.entries != result.projection.entries:
            # Only unclassified inputs differ: the policy cannot say (19.01).
            before, after = dict(result.projection.entries), dict(gate.projection.entries)
            differing = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
            applicability = ("unknown" if all(k.startswith("unclassified:") for k in differing)
                             else "stale")
        else:
            applicability = "current"
        reasons = [] if applicability == "current" else [applicability]
        validity_blockers = []
        if result is not None and applicability == "current":
            consumed = {s.gate_id: s for s in result.consumed}
            for parent in gate.consumes:
                changed = (
                    consumed.get(parent) != Selection(parent, gates[parent].selected,
                                                      gates[parent].epoch)
                    if gates[parent].selected is not None else True)
                upstream = decisions[parent]
                if changed or upstream.applicability != "current" or upstream.outcome != "passed":
                    validity_blockers.append(Edge(name, parent, "consumes"))
            if set(consumed) != set(gate.consumes) or validity_blockers:
                applicability = "stale"
                reasons.append("consumed_result_changed")
        ready = applicability == "current" and outcome == "passed"
        report_policy = reports.get(name)
        if outcome == "passed" and report_policy is not None and (
                result.report is None or result.report.policy_digest != report_policy.digest
                or result.report.binding.qualification != qualification.id):
            ready = False
            # Every readiness consumer treats only a current pass as evidence.
            # Preserve stale/reset/unavailable classifications, but do not leave
            # an unvalidated completeness claim looking like a current pass.
            if applicability == "current":
                applicability = "unknown"
            reasons.append("structured_report_required")
        if outcome not in (None, "passed"):
            reasons.append(f"outcome:{outcome}")
        readiness_blockers = []
        for kind in ("requires", "consumes"):
            for parent in getattr(gate, kind):
                if not decisions[parent].ready:
                    ready = False
                    reasons.append(f"{kind}:{parent}")
                    readiness_blockers.append(Edge(name, parent, kind))
        decisions[name] = GateEvaluation(name, outcome, applicability, ready, tuple(reasons),
                                        tuple(readiness_blockers), tuple(validity_blockers))
    ready = (bool(gates) or qualification.allow_empty) and all(
        decisions[g.id].ready for g in gates.values() if g.required
    )
    reasons = (() if gates else
               ("empty_profile_allowed" if qualification.allow_empty else "empty_profile_forbidden",))
    return Evaluation(tuple(decisions[name] for name in gates), ready,
                      population.profile_id if population is not None else None,
                      missing_runtime, disabled, not bool(gates), qualification.allow_empty, reasons,
                      analysis)


def _unknown_for(qualification: Qualification, gate_id: str) -> tuple[str, ...]:
    """The candidate's unclassified paths, less those this gate excludes (24.01)."""
    unknown = qualification.candidate.unknown_inputs
    revision = next((g for g in qualification.policy.gates if g.instance_id == gate_id),
                    None) if qualification.policy is not None and unknown else None
    if revision is None or not revision.inputs.exclude:
        return unknown
    # A path that does not round-trip to its bytes cannot be shown excluded.
    return tuple(path for path in unknown
                 if revision.inputs.exclusion(path.encode("utf-8", "surrogateescape")) is None)


def _writable(qualification: Qualification, expected_revision: int | None) -> None:
    if not isinstance(qualification, Qualification):
        raise InvalidRequest("transition requires a Qualification")
    if qualification.closed:
        raise Conflict("closed qualifications require an explicit successor")
    if expected_revision is not None:
        _number(expected_revision, "expected revision")
        if expected_revision != qualification.revision:
            raise Conflict("qualification revision changed")


def record(qualification: Qualification, result: Result, *, select: bool = True,
           expected_revision: int | None = None) -> Qualification:
    """Retain a result verbatim; an old epoch can never become current selection.

    Selection never searches history for an older pass. A newly recorded relevant
    nonpass displaces optimistic clearance even when select=False; that option
    cannot hide a current failure. Tickets, import provenance admission and
    durable request retry are service concerns.
    """
    _writable(qualification, expected_revision)
    _flag(select, "select")
    if not isinstance(result, Result):
        raise InvalidRequest("record requires a Result")
    gate = next((g for g in qualification.gates if g.id == result.gate_id), None)
    if gate is None:
        raise InvalidRequest("result names an unknown gate")
    if any(r.id == result.id for r in qualification.results):
        raise Conflict("result identity already recorded; records cannot be replaced")
    if result.epoch > gate.epoch:
        raise Conflict("result epoch is ahead of the gate")
    selected = next((r for r in qualification.results if r.id == gate.selected), None)
    baselines = [(gate.contract, gate.projection)]
    if selected is not None:
        baselines.append((selected.contract, selected.projection))
    # A failure on the selected result's baseline must also block a later exact
    # revert. Unknown input identities cannot prove that a failure is unrelated.
    blocks_clearance = (result.outcome != "passed" and result.epoch == gate.epoch
                        and any(result.contract == contract and (
                            not result.projection.complete or not projection.complete
                            or result.projection.entries == projection.entries)
                                for contract, projection in baselines))
    proposal = replace(
        qualification,
        results=qualification.results + (result,),
        gates=tuple(replace(g, selected=result.id)
                    if (select or blocks_clearance) and g.id == gate.id
                    and result.epoch == gate.epoch else g
                    for g in qualification.gates),
        revision=qualification.revision + 1,
    )
    evaluate(proposal)  # Reject invalid graphs before returning any transition.
    return proposal


def reset(qualification: Qualification, gate_ids: tuple[str, ...], *, reason: str,
          expected_revision: int) -> Qualification:
    """Propose an exact reset, including pending/optional targets, atomically.

    No durable publication or request-ID deduplication is implied by this pure
    transition. The future publisher must compare its captured revision again.
    """
    _number(expected_revision, "expected revision")
    _writable(qualification, expected_revision)
    _text(reason, "reset reason")
    _names(gate_ids, "reset target")
    targets = set(gate_ids)
    if targets - {g.id for g in qualification.gates}:
        raise InvalidRequest("reset names an unknown gate")
    evaluate(qualification)
    if not targets:
        return qualification
    gates = tuple(replace(g, epoch=g.epoch + 1, selected=None) if g.id in targets else g
                  for g in qualification.gates)
    event = ResetEvent(reason, tuple((g.id, g.epoch) for g in gates if g.id in targets),
                       qualification.revision + 1)
    return replace(qualification, gates=gates, revision=event.revision,
                   reset_events=qualification.reset_events + (event,))
