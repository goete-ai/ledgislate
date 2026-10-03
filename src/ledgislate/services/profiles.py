"""Resolve explicit catalogue bytes and bind their frozen population to facts.

These internal services perform no discovery, configuration activation, I/O or
durable publication. A future case publisher owns installation of the proposal.
"""

from dataclasses import replace

from ledgislate.domain.catalogue import parse_catalogue
from ledgislate.domain.contracts import Qualification
from ledgislate.domain.errors import Conflict, InvalidRequest, UnsupportedCapability
from ledgislate.domain.profiles import ResolvedProfile, resolve_profile as _resolve


def resolve_profile(source: bytes, profile_id: str) -> ResolvedProfile:
    """Capture exact membership from supplied bytes, independently of runtime rows."""
    return _resolve(parse_catalogue(source), profile_id)


def bind_profile(resolved: ResolvedProfile, qualification: Qualification) -> Qualification:
    """Propose a qualification guarded by the complete authored population.

    Missing runtime rows remain missing obligations in shared domain evaluation.
    This is not an implicit policy refresh: a different prior binding conflicts.
    Authored graph mapping belongs to the next implementation task and fails
    explicitly here instead of silently discarding dependency declarations.
    """
    if not isinstance(resolved, ResolvedProfile) or not isinstance(qualification, Qualification):
        raise InvalidRequest("profile binding requires a resolved profile and qualification")
    if (not hasattr(resolved.profile, "id")
            or _resolve(resolved.catalogue, resolved.profile.id) != resolved):
        raise InvalidRequest("resolved profile does not match its captured catalogue")
    if any(gate.requires or gate.after or gate.consumes for gate in resolved.definitions):
        raise UnsupportedCapability("binding authored dependencies requires gate graph mapping")
    if any(gate.requires or gate.after or gate.consumes for gate in qualification.gates):
        raise InvalidRequest("runtime relationships do not match this dependency-free profile")
    if qualification.population is not None and qualification.population != resolved.population:
        raise Conflict("qualification is already bound to a different profile population")
    if qualification.allow_empty and not resolved.population.allow_empty:
        raise InvalidRequest("runtime empty-profile permission is not authorized by the profile")
    return replace(qualification, population=resolved.population,
                   allow_empty=resolved.population.allow_empty)
