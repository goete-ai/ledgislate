"""Resolve authored action profiles into complete immutable instance populations.

Resolution does not consult runtime results, available environments or the host.
Every declared matrix cell remains an obligation, including unavailable cells.
Declared relationships resolve to exact instance edges. Policy revision and
publication remain separate service boundaries.
"""

from dataclasses import dataclass
from itertools import product

from .catalogue import Catalogue, GateDefinition, ProfileDefinition, parse_catalogue
from .errors import InvalidRequest
from .graphs import Edge, Graph, analyze_graph
from .population import ProfileInstance, ProfilePopulation, instance_id
from .weight_limits import WeightLimitEntry, WeightLimitReport


@dataclass(frozen=True, slots=True)
class ResolvedProfile:
    """Captured source, selected definitions and their full exact population."""

    catalogue: Catalogue
    profile: ProfileDefinition
    definitions: tuple[GateDefinition, ...]
    population: ProfilePopulation
    graph: Graph
    weight_limit: WeightLimitReport


def resolve_profile(catalogue: Catalogue, profile_id: str) -> ResolvedProfile:
    """Resolve one exact named profile without dropping any declared member.

    A required definition can never be weakened by a profile disposition.
    Optional definitions may be made required or explicitly disabled. Disabled
    members still appear in the population with their exact matrix identities.
    """
    if not isinstance(catalogue, Catalogue):
        raise InvalidRequest("profile resolution requires a parsed Catalogue")
    if parse_catalogue(catalogue.source) != catalogue:
        raise InvalidRequest("catalogue values do not match their original source")
    if not isinstance(profile_id, str):
        raise InvalidRequest("profile ID must be a string")
    profile = next((item for item in catalogue.profiles if item.id == profile_id), None)
    if profile is None:
        raise InvalidRequest(f"unknown profile ID: {profile_id}")
    by_id = {item.id: item for item in catalogue.gates}
    unknown = set(profile.gates) - by_id.keys()
    if unknown:
        raise InvalidRequest(f"profile names unknown gate definitions: {', '.join(sorted(unknown))}")
    requirements = dict(profile.requirements)
    extra = requirements.keys() - set(profile.gates)
    if extra:
        raise InvalidRequest(f"requirement disposition names a nonmember: {', '.join(sorted(extra))}")
    definitions = tuple(by_id[name] for name in sorted(profile.gates))
    instances = []
    for definition in definitions:
        requirement = requirements.get(definition.id, "required" if definition.required else "optional")
        if definition.required and requirement != "required":
            raise InvalidRequest(f"required gate cannot be downgraded or disabled: {definition.id}")
        axes = definition.matrix or ()
        # Empty axes are rejected by authored schema admission. product() over
        # no dimensions yields exactly the ordinary singleton gate instance.
        for values in product(*(values for _, values in axes)):
            dimensions = tuple((axis, value) for (axis, _), value in zip(axes, values))
            instances.append(ProfileInstance(instance_id(definition.id, dimensions),
                                             definition.id, dimensions, requirement))
    population = ProfilePopulation(profile.id, profile.action,
                                   tuple(item.id for item in definitions), tuple(instances),
                                   profile.allow_empty)
    active = {definition.id: [] for definition in definitions}
    for instance in population.instances:
        if instance.requirement != "disabled":
            active[instance.definition_id].append(instance.id)
    edges = []
    for definition in definitions:
        sources = active[definition.id]
        if not sources:
            continue
        for kind in ("requires", "after", "consumes"):
            for target in getattr(definition, kind):
                context = f"{definition.id} {kind} {target}"
                if target not in by_id:
                    raise InvalidRequest(f"unknown dependency definition: {context}")
                if target not in active:
                    raise InvalidRequest(f"dependency is outside the profile: {context}")
                targets = active[target]
                if not targets:
                    raise InvalidRequest(f"dependency is disabled in the profile: {context}")
                if len(targets) != 1:
                    raise InvalidRequest(f"ambiguous dependency has multiple target instances: {context}")
                # Version 1 names exact definitions, not dimension selectors.
                # A source matrix can share one target, but equal dimensions
                # never silently choose among multiple prerequisite instances.
                edges.extend(Edge(source, targets[0], kind) for source in sources)
    graph = Graph(tuple(instance.id for instance in population.instances
                        if instance.requirement != "disabled"), tuple(edges))
    analyze_graph(graph)
    # Resolution is an inspection, not an implicit authoring change. Preserve
    # the complete population and explicitly report unsupported cost ceilings.
    entries = tuple(WeightLimitEntry(
        row.id, by_id[row.definition_id].weight.duration_ms
        if by_id[row.definition_id].weight is not None else None,
        "authored" if by_id[row.definition_id].weight is not None else "unknown",
        "authored_" + by_id[row.definition_id].weight.mode
        if by_id[row.definition_id].weight is not None else "no_authored_weight")
        for row in population.instances if row.requirement == "required")
    limit = WeightLimitReport(profile.id, profile.max_gate_weight_ms, entries)
    return ResolvedProfile(catalogue, profile, definitions, population, graph, limit)
