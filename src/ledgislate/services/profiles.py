"""Resolve explicit catalogue bytes and bind their frozen population to facts.

These internal services perform no discovery, configuration activation, I/O or
durable publication. A future case publisher owns installation of the proposal.
"""

from dataclasses import replace

from ledgislate.domain.catalogue import parse_catalogue
from ledgislate.domain.contracts import Qualification
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.profiles import ResolvedProfile, resolve_profile as _resolve


def resolve_profile(source: bytes, profile_id: str) -> ResolvedProfile:
    """Capture exact membership from supplied bytes, independently of runtime rows."""
    return _resolve(parse_catalogue(source), profile_id)


def bind_profile(resolved: ResolvedProfile, qualification: Qualification) -> Qualification:
    """Propose a qualification guarded by the complete authored population.

    Missing runtime rows remain missing obligations in shared domain evaluation.
    This is not an implicit policy refresh: a different prior binding conflicts.
    Exact authored relationships supply runtime gate policy. Nonempty supplied
    relationships must agree with that policy; no caller edge can weaken it.
    """
    if not isinstance(resolved, ResolvedProfile) or not isinstance(qualification, Qualification):
        raise InvalidRequest("profile binding requires a resolved profile and qualification")
    if (not hasattr(resolved.profile, "id")
            or _resolve(resolved.catalogue, resolved.profile.id) != resolved):
        raise InvalidRequest("resolved profile does not match its captured catalogue")
    resolved.weight_limit.require_supported()
    if qualification.population is not None and qualification.population != resolved.population:
        raise Conflict("qualification is already bound to a different profile population")
    if qualification.graph is not None and qualification.graph != resolved.graph:
        raise Conflict("qualification is already bound to a different dependency graph")
    if qualification.allow_empty and not resolved.population.allow_empty:
        raise InvalidRequest("runtime empty-profile permission is not authorized by the profile")
    mapped = {identity: {kind: [] for kind in ("requires", "after", "consumes")}
              for identity in resolved.graph.nodes}
    for edge in resolved.graph.edges:
        mapped[edge.dependent][edge.kind].append(edge.prerequisite)
    gates = []
    for gate in qualification.gates:
        if gate.id not in mapped:
            raise InvalidRequest(f"runtime gate is outside the active profile: {gate.id}")
        relationships = {kind: tuple(targets) for kind, targets in mapped[gate.id].items()}
        for kind, targets in relationships.items():
            supplied = getattr(gate, kind)
            if supplied and tuple(sorted(supplied)) != targets:
                raise InvalidRequest(f"runtime {kind} relationships do not match authored policy: {gate.id}")
        gates.append(replace(gate, **relationships))
    return replace(qualification, gates=tuple(gates), population=resolved.population,
                   graph=resolved.graph,
                   allow_empty=resolved.population.allow_empty)
