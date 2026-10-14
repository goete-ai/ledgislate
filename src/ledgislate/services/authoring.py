"""Whole-catalogue authoring proposals: add, edit, retire and explicit import.

A proposal is built from supplied bytes, validated as a complete catalogue and
compared with the revision it was based on before anything can be published.
Definitions are inert text throughout: nothing here runs a command, loads code,
discovers a file or changes the policy of an existing qualification.
"""

from dataclasses import dataclass
import json

from ledgislate.domain.catalogue import (Catalogue, add_definition, parse_catalogue,
                                         remove_definition, replace_definition)
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import ObjectID, digest_bytes
from ledgislate.domain.policy import (Facts, PolicyChange, PolicySnapshot,
                                      compare_policies, _snapshot_policy)
from ledgislate.domain.profiles import resolve_profile

_ACTIONS = ("add", "edit", "retire")


@dataclass(frozen=True, slots=True)
class Change:
    """One requested authoring step addressed by kind and stable ID.

    `add` needs a title and metadata. `edit` replaces only the supplied fields.
    `retire` removes the definition from the authored catalogue; revisions that
    were already captured keep describing it.
    """

    action: str
    kind: str
    id: str
    title: str | None = None
    description: str | None = None
    metadata: dict | None = None

    def __post_init__(self) -> None:
        if self.action not in _ACTIONS:
            raise InvalidRequest(f"unknown authoring action: {self.action!r}")
        if self.kind not in ("gate", "profile"):
            raise InvalidRequest("definition kind must be gate or profile")
        if not isinstance(self.id, str) or not self.id:
            raise InvalidRequest("an authoring change addresses a stable ID")
        supplied = (self.title, self.description, self.metadata)
        if self.action == "retire" and any(item is not None for item in supplied):
            raise InvalidRequest("retiring a definition takes no replacement fields")
        if self.action == "add" and (self.title is None or self.metadata is None):
            raise InvalidRequest("adding a definition requires a title and metadata")
        if self.action == "edit" and all(item is None for item in supplied):
            raise InvalidRequest("an edit must change at least one field")


@dataclass(frozen=True, slots=True)
class ProfilePreview:
    """How one profile's effective policy would change: its exact obligations."""

    profile_id: str
    status: str  # "added", "removed", "unchanged" or "changed"
    change: PolicyChange | None = None


@dataclass(frozen=True, slots=True)
class Proposal:
    """A fully validated replacement catalogue bound to the bytes it replaces."""

    before: Catalogue
    after: Catalogue
    base: ObjectID
    result: ObjectID
    changes: tuple[Change, ...]
    preview: tuple[ProfilePreview, ...]


def validate_catalogue(catalogue: Catalogue, *, check_weight_limits: bool = True) -> None:
    """Reject any reference that names a definition the catalogue lacks.

    Every gate relationship must name an existing gate, whether or not a
    profile uses it, and every profile must resolve completely: known members,
    valid dispositions, unambiguous instance mapping and acyclic graphs.
    """
    if not isinstance(catalogue, Catalogue) or parse_catalogue(catalogue.source) != catalogue:
        raise InvalidRequest("validation requires a catalogue matching its source")
    known = {gate.id for gate in catalogue.gates}
    for gate in catalogue.gates:
        for kind in ("requires", "after", "consumes"):
            missing = sorted(set(getattr(gate, kind)) - known)
            if missing:
                raise InvalidRequest(
                    f"dangling reference: gate {gate.id} {kind} {', '.join(missing)}")
    for profile in catalogue.profiles:
        missing = sorted(set(profile.gates) - known)
        if missing:
            raise InvalidRequest(
                f"dangling reference: profile {profile.id} names {', '.join(missing)}")
        resolved = resolve_profile(catalogue, profile.id)
        if check_weight_limits:
            resolved.weight_limit.require_supported()


def _snapshots(catalogue: Catalogue, input_rules: Facts, runners: Facts
               ) -> dict[str, PolicySnapshot]:
    snapshots = {}
    for profile in catalogue.profiles:
        resolved = resolve_profile(catalogue, profile.id)
        members = {definition.id for definition in resolved.definitions}
        active = {item.definition_id for item in resolved.population.instances
                  if item.requirement != "disabled"}
        used = {name for definition in resolved.definitions if definition.id in active
                for group in (definition.inputs.sets, definition.inputs.context,
                              definition.inputs.artifacts) for name in group or ()}
        snapshots[profile.id] = _snapshot_policy(
            resolved,
            input_rules=tuple(pair for pair in input_rules if pair[0] in used),
            runners=tuple(pair for pair in runners if pair[0] in members))
    return snapshots


def _preview(before: Catalogue, after: Catalogue, input_rules: Facts, runners: Facts
             ) -> tuple[ProfilePreview, ...]:
    old = _snapshots(before, input_rules, runners)
    new = _snapshots(after, input_rules, runners)
    rows = []
    for name in sorted(old.keys() | new.keys()):
        if name not in old:
            rows.append(ProfilePreview(name, "added"))
        elif name not in new:
            rows.append(ProfilePreview(name, "removed"))
        elif old[name].population.action != new[name].population.action:
            # A different action is a different profile meaning, not a revision.
            rows.append(ProfilePreview(name, "changed"))
        else:
            change = compare_policies(old[name], new[name])
            rows.append(ProfilePreview(
                name, "unchanged" if change.kind == "identical" else "changed", change))
    return tuple(rows)


def _base(source: bytes, expected: ObjectID | None) -> tuple[Catalogue, ObjectID]:
    before = parse_catalogue(source)
    # Permit repair of a structurally valid but overweight catalogue. Only
    # the final proposal must satisfy every ceiling; preview keeps the old
    # obligations so removing one cannot disappear from the scope diff.
    validate_catalogue(before, check_weight_limits=False)
    base = digest_bytes(source)
    if expected is not None:
        if not isinstance(expected, ObjectID):
            raise InvalidRequest("expected revision must be an ObjectID")
        if expected != base:
            raise Conflict("catalogue changed since the revision this proposal was based on")
    return before, base


def propose_changes(source: bytes, changes: tuple[Change, ...], *,
                    expected: ObjectID | None = None, input_rules: Facts = (),
                    runners: Facts = ()) -> Proposal:
    """Apply a batch of changes and validate the whole resulting catalogue.

    Steps apply in order, so a batch may add a gate and reference it, or drop
    a reference and retire its target. Intermediate states need not be valid;
    the final catalogue must be, or nothing is proposed. `expected` is the
    digest of the catalogue the caller inspected; a different current catalogue
    is a stale revision.
    """
    if not isinstance(changes, tuple) or any(not isinstance(item, Change) for item in changes):
        raise InvalidRequest("changes must be an immutable tuple of Change")
    before, base = _base(source, expected)
    after = before
    for change in changes:
        change.__post_init__()
        if change.action == "add":
            after = add_definition(after, change.kind, change.id, title=change.title,
                                   metadata=change.metadata,
                                   description=change.description or "")
        elif change.action == "edit":
            after = replace_definition(after, change.kind, change.id, title=change.title,
                                       description=change.description,
                                       metadata=change.metadata)
        else:
            after = remove_definition(after, change.kind, change.id)
    validate_catalogue(after)
    return Proposal(before, after, base, digest_bytes(after.source), changes,
                    _preview(before, after, input_rules, runners))


def propose_import(source: bytes, imported: bytes, select: tuple[tuple[str, str], ...], *,
                   expected: ObjectID | None = None, input_rules: Facts = (),
                   runners: Facts = ()) -> Proposal:
    """Propose adding explicitly selected definitions from other catalogue bytes.

    Nothing is imported unless named in `select` as (kind, ID) pairs. Imported
    text is copied as authored data; a description that looks like a command is
    still only a description. An ID that already exists is a conflict, never a
    silent replacement.
    """
    if (not isinstance(select, tuple) or not select or any(
            not isinstance(pair, tuple) or len(pair) != 2 for pair in select)):
        raise InvalidRequest("an import names the exact definitions to add")
    if len(set(select)) != len(select):
        raise InvalidRequest("duplicate import selection")
    other = parse_catalogue(imported)
    current = parse_catalogue(source)
    changes = []
    for kind, identity in select:
        if kind not in ("gate", "profile"):
            raise InvalidRequest("definition kind must be gate or profile")
        pool = other.gates if kind == "gate" else other.profiles
        definition = next((item for item in pool if item.id == identity), None)
        if definition is None:
            raise InvalidRequest(f"imported catalogue has no {kind} {identity}")
        existing = current.gates if kind == "gate" else current.profiles
        if any(item.id == identity for item in existing):
            raise Conflict(f"{kind} {identity} already exists; edit it explicitly instead")
        raw = imported[definition.metadata_span.start:definition.metadata_span.end].decode("utf-8")
        metadata = _metadata_object(raw)
        changes.append(Change("add", kind, identity, definition.title,
                              definition.description, metadata))
    return propose_changes(source, tuple(changes), expected=expected,
                           input_rules=input_rules, runners=runners)


def _metadata_object(comment: str) -> dict:
    body = comment[comment.index(":") + 1:comment.rindex("-->")]
    return json.loads(body)
