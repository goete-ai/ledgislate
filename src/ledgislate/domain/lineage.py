"""Validated rewrite relations and lineage events (15.01).

A rewrite never edits a receipt. It adds a relation between original and new
Git objects of one repository, recorded with the operation that produced it
and where the mapping came from. Five shapes exist, derived from the objects
rather than asserted:

- `one_to_one`: amend, rebase or cherry-pick of one commit;
- `many_to_one`: squash or fixup of several originals into one commit;
- `one_to_many`: an explicit split of one original;
- `dropped`: originals with no replacement;
- `unknown`: originals whose replacement is not known (an unresolved claim).

Every original identity is kept: a squash names all its originals, and a split
names its one original once for all its new objects. A relation never carries
or implies gate clearance; `reuse_basis` says what a later reevaluation must
compare. Object IDs are algorithm-tagged (`sha1:` or `sha256:`) and one event
uses one object format. Exact duplicate relations collapse; conflicting ones
(one original mapped twice differently, or dropped and mapped) and cycles are
refused, within an event and against recorded lineage. A missing object keeps
the claimed relation but makes its verification `unknown`.

This module is pure: callers supply object presence, identities and input
bytes. It also parses Git's post-rewrite input and versioned explicit mapping
files (15.02); storage and publication live outside the domain.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import re

from .errors import Conflict, InvalidRequest

SCHEMA = 1
SHAPES = ("one_to_one", "many_to_one", "one_to_many", "dropped", "unknown")
# Which shapes each operation may produce.
OPERATIONS = {
    "amend": ("one_to_one",),
    "rebase": ("one_to_one", "many_to_one", "dropped"),  # Interactive squash/fixup/drop.
    "cherry-pick": ("one_to_one",),
    "squash": ("many_to_one",),
    "fixup": ("many_to_one",),
    "split": ("one_to_many",),
    "drop": ("dropped",),
    "unknown": ("unknown", "one_to_one", "many_to_one", "one_to_many", "dropped"),
}
# Where a mapping came from. `observed` sources were seen by Ledgislate itself
# (a verified action, Git's post-rewrite input); `claimed` ones were supplied.
SOURCES = {"verified_action": "observed", "post-rewrite": "observed",
           "mapping-import": "claimed", "caller": "claimed",
           # 15.04: an explicitly accepted reflog recovery hint; never authority.
           "reflog": "claimed"}
VERIFICATION = ("verified", "unknown", "unchecked")
_OBJECT = re.compile(r"(sha1|sha256):([0-9a-f]+)\Z")
_LENGTH = {"sha1": 40, "sha256": 64}


def object_format(object_id: object) -> str:
    """The object format of one algorithm-tagged, full-length Git object ID."""
    match = _OBJECT.fullmatch(object_id) if isinstance(object_id, str) else None
    if match is None or len(match.group(2)) != _LENGTH[match.group(1)]:
        raise InvalidRequest(f"a rewritten object is a full sha1:/sha256: object ID, not "
                             f"{object_id!r}")
    return match.group(1)


def _ids(values: object, label: str) -> tuple[str, ...]:
    if not isinstance(values, tuple):
        raise InvalidRequest(f"{label} is a tuple of object IDs")
    for value in values:
        object_format(value)
    if len(set(values)) != len(values):
        raise InvalidRequest(f"{label} names an object twice")
    return values


@dataclass(frozen=True, slots=True)
class RewriteRelation:
    """Original objects and what replaced them; order is preserved as given."""

    originals: tuple[str, ...]
    replacements: tuple[str, ...]
    unknown: bool = False  # The replacement is not known, not "nothing".

    def __post_init__(self) -> None:
        _ids(self.originals, "a relation's originals")
        _ids(self.replacements, "a relation's replacements")
        if not self.originals:
            raise InvalidRequest("a relation names at least one original")
        if type(self.unknown) is not bool:
            raise InvalidRequest("a relation's unknown flag is a boolean")
        if self.unknown and self.replacements:
            raise InvalidRequest("an unknown relation names no replacement")
        if set(self.originals) & set(self.replacements):
            raise InvalidRequest("an object cannot replace itself")
        if len(self.originals) > 1 and len(self.replacements) > 1:
            raise InvalidRequest("a many-to-many rewrite is ambiguous; record each squash or "
                                 "split explicitly")

    @property
    def shape(self) -> str:
        if self.unknown:
            return "unknown"
        if not self.replacements:
            return "dropped"
        if len(self.originals) > 1:
            return "many_to_one"
        return "one_to_many" if len(self.replacements) > 1 else "one_to_one"

    def edges(self) -> tuple[tuple[str, str], ...]:
        return tuple((old, new) for old in self.originals for new in self.replacements)


@dataclass(frozen=True, slots=True)
class MappingSource:
    """Provenance of a mapping: its kind, a stable reference and optional digest."""

    kind: str
    reference: str           # For example an action ID, hook invocation or file name.
    digest: str | None = None  # Exact bytes of a callback or mapping file, when kept.

    def __post_init__(self) -> None:
        if self.kind not in SOURCES:
            raise InvalidRequest(f"unknown mapping source {self.kind!r}")
        if not isinstance(self.reference, str) or not self.reference.strip():
            raise InvalidRequest("a mapping source has a nonblank reference")
        if self.digest is not None and (not isinstance(self.digest, str)
                                        or not self.digest.startswith("sha256:")):
            raise InvalidRequest("a mapping source digest is sha256:-tagged")

    @property
    def status(self) -> str:
        return SOURCES[self.kind]


@dataclass(frozen=True, slots=True)
class RewriteEvent:
    """One recorded rewrite: repository, operation, relations and provenance."""

    request: str
    repository: str
    operation: str
    relations: tuple[RewriteRelation, ...]
    source: MappingSource
    recorded_at: int

    def __post_init__(self) -> None:
        if not isinstance(self.request, str) or not self.request.strip():
            raise InvalidRequest("a rewrite event has a nonblank request identity")
        if not isinstance(self.repository, str) or not re.fullmatch(r"repo_[0-9a-f]{32}",
                                                                    self.repository):
            raise InvalidRequest("a rewrite event names its repository identity (repo_...)")
        if self.operation not in OPERATIONS:
            raise InvalidRequest(f"unknown rewrite operation {self.operation!r}")
        if not isinstance(self.source, MappingSource):
            raise InvalidRequest("a rewrite event records its mapping source")
        if type(self.recorded_at) is not int or self.recorded_at < 0:
            raise InvalidRequest("a rewrite event records a nonnegative time")
        if not isinstance(self.relations, tuple) or not self.relations or any(
                not isinstance(r, RewriteRelation) for r in self.relations):
            raise InvalidRequest("a rewrite event has at least one relation")
        allowed = OPERATIONS[self.operation]
        for relation in self.relations:
            if relation.shape not in allowed:
                raise InvalidRequest(f"a {self.operation} cannot produce a {relation.shape} "
                                     "relation")
        formats = {object_format(o) for r in self.relations
                   for o in r.originals + r.replacements}
        if len(formats) != 1:
            raise InvalidRequest("one rewrite event uses one object format; "
                                 + " and ".join(sorted(formats)) + " are mixed")
        # Exact duplicate relations collapse; everything else must agree.
        unique = tuple(dict.fromkeys(self.relations))
        object.__setattr__(self, "relations", unique)
        _consistent(unique)

    @property
    def object_format(self) -> str:
        return object_format(self.relations[0].originals[0])

    @property
    def status(self) -> str:
        return self.source.status


def _consistent(relations: tuple[RewriteRelation, ...]) -> None:
    """Each original has one fate; the replacement graph has no cycle."""
    fate: dict[str, RewriteRelation] = {}
    for relation in relations:
        for old in relation.originals:
            known = fate.get(old)
            if known is not None and known != relation:
                raise Conflict(f"conflicting rewrite relations for {old}: "
                               f"{known.shape} and {relation.shape}")
            fate[old] = relation
    produced: dict[str, RewriteRelation] = {}
    for relation in relations:
        for new in relation.replacements:
            known = produced.get(new)
            if known is not None and known != relation:
                # Several originals becoming one object is one many_to_one relation.
                raise Conflict(f"{new} is produced by several relations; record its "
                               "originals in one many_to_one relation")
            produced[new] = relation
    _acyclic(edge for relation in relations for edge in relation.edges())


def _acyclic(edges) -> None:
    graph: dict[str, set[str]] = {}
    for old, new in edges:
        graph.setdefault(old, set()).add(new)
    state: dict[str, int] = {}

    def visit(node: str, path: list[str]) -> None:
        state[node] = 1
        for following in sorted(graph.get(node, ())):
            if state.get(following) == 1:
                raise Conflict("rewrite relations form a cycle: "
                               + " -> ".join(path + [node, following]))
            if state.get(following) is None:
                visit(following, path + [node])
        state[node] = 2

    for node in sorted(graph):
        if state.get(node) is None:
            visit(node, [])


@dataclass(frozen=True, slots=True)
class Lineage:
    """Every recorded rewrite event of a ledger, in recording order."""

    events: tuple[RewriteEvent, ...] = ()

    def relations(self, repository: str | None = None):
        return tuple((event, relation) for event in self.events
                     if repository in (None, event.repository) for relation in event.relations)


def record_rewrite(lineage: Lineage, event: RewriteEvent) -> Lineage:
    """Add one event; repeating the exact request changes nothing.

    Within a repository an original keeps one consistent fate across events:

    - the same relation again is a duplicate witness;
    - an `unknown` relation may later be resolved by a definite one, but a
      definite fate is never replaced by `unknown`;
    - dropped and mapped are a conflict;
    - two mappings agree only when one refines or summarizes the other along
      recorded lineage: every replacement of one is reachable from a
      replacement of the other. Git itself reports an interactive fixup as
      intermediate `amend` mappings (A -> A', A' -> final) and then a
      `rebase` summary (A, B, C -> final); in that order they agree.

    Cycles across events are refused, and one repository's lineage uses one
    object format. Mappings that only agree through relations not yet
    recorded are conflicts until those arrive first.
    """
    if not isinstance(event, RewriteEvent):
        raise InvalidRequest("record a RewriteEvent")
    same = next((e for e in lineage.events if e.request == event.request), None)
    if same is not None:
        if same == event or replace(same, recorded_at=event.recorded_at) == event:
            return lineage
        raise Conflict(f"request {event.request} already recorded another rewrite")
    prior = lineage.relations(event.repository)
    formats = {e.object_format for e, _ in prior}
    if formats and formats != {event.object_format}:
        raise InvalidRequest(f"repository {event.repository} lineage uses "
                             f"{formats.pop()} objects, not {event.object_format}")
    fates: dict[str, list[RewriteRelation]] = {}
    for _, relation in prior:
        for old in relation.originals:
            fates.setdefault(old, []).append(relation)
    graph: dict[str, set[str]] = {}
    for old, new in ([edge for _, relation in prior for edge in relation.edges()]
                     + [edge for relation in event.relations for edge in relation.edges()]):
        graph.setdefault(old, set()).add(new)
    for relation in event.relations:
        for old in relation.originals:
            for known in fates.get(old, ()):
                if not _agree(known, relation, graph):
                    raise Conflict(f"{old} was already recorded as {known.shape} "
                                   f"{list(known.replacements)}; refusing {relation.shape} "
                                   f"{list(relation.replacements)}")
    _acyclic([edge for _, relation in prior for edge in relation.edges()]
             + [edge for relation in event.relations for edge in relation.edges()])
    return Lineage(lineage.events + (event,))


def _reaches(graph: dict[str, set[str]], start: str, goal: str) -> bool:
    frontier, seen = [start], {start}
    while frontier:
        node = frontier.pop()
        if node == goal:
            return True
        for following in graph.get(node, ()):
            if following not in seen:
                seen.add(following)
                frontier.append(following)
    return False


def _agree(known: RewriteRelation, new: RewriteRelation, graph) -> bool:
    if known == new or known.shape == "unknown":
        return True
    if new.shape == "unknown" or "dropped" in (known.shape, new.shape):
        return False
    forward = all(any(_reaches(graph, k, n) for k in known.replacements)
                  for n in new.replacements)
    backward = all(any(_reaches(graph, n, k) for n in new.replacements)
                   for k in known.replacements)
    return forward or backward


def verification(relation: RewriteRelation, present) -> str:
    """`verified` when every named object is present; otherwise `unknown`.

    `present` answers whether an object exists in the repository now. A
    missing object keeps the recorded relation as a lineage claim; it only
    makes content verification unknown. An unknown relation is never verified.
    """
    if relation.unknown:
        return "unknown"
    objects = relation.originals + relation.replacements
    return "verified" if all(present(o) for o in objects) else "unknown"


def reuse_basis(lineage: Lineage, repository: str, new: str) -> dict:
    """What a later reevaluation must compare for `new`; never a clearance.

    Returns the originals `new` descends from (transitively, in recording
    order) and the shapes involved. Every shape requires comparing each
    result's actual input projection with the new candidate; squash and split
    additionally require explicit coverage, because no original's pass covers
    content it did not see, and one original's pass is not every part's pass.
    """
    object_format(new)
    produced: dict[str, list[tuple[RewriteEvent, RewriteRelation]]] = {}
    for event, relation in lineage.relations(repository):
        for replacement in relation.replacements:
            produced.setdefault(replacement, []).append((event, relation))
    originals, shapes, sources, frontier, seen = [], [], [], [new], {new}
    while frontier:
        current = frontier.pop(0)
        for event, relation in produced.get(current, ()):
            shapes.append(relation.shape)
            sources.append(event.source.kind)
            for old in relation.originals:
                if old not in seen:
                    seen.add(old)
                    originals.append(old)
                    frontier.append(old)
    shapes = list(dict.fromkeys(shapes))
    return {"object": new, "originals": originals, "shapes": shapes,
            "sources": list(dict.fromkeys(sources)), "clearance_copied": False,
            "requires": ["input_projection_comparison"]
                        + (["explicit_coverage"] if {"many_to_one", "one_to_many"} & set(shapes)
                           else [])}


def related(lineage: Lineage, repository: str, commit: str, direction: str) -> list[dict]:
    """Every recorded relation reachable from `commit`, forward or backward (15.04).

    Forward follows originals to replacements (what became of the commit);
    backward follows replacements to originals (where it came from). Each
    edge names the event it was recorded by, so the view shows every witness
    and its source without relabelling the past.
    """
    object_format(commit)
    if direction not in ("forward", "backward"):
        raise InvalidRequest("a lineage view is forward or backward")
    edges, frontier, seen = [], [commit], {commit}
    relations = lineage.relations(repository)
    while frontier:
        current = frontier.pop(0)
        for event, relation in relations:
            sides = relation.originals if direction == "forward" else relation.replacements
            if current not in sides:
                continue
            following = relation.replacements if direction == "forward" else relation.originals
            edges.append({"from": current, "to": list(following), "shape": relation.shape,
                          "operation": event.operation, "request": event.request,
                          "source": event.source.kind, "status": event.status,
                          "relation": {"originals": list(relation.originals),
                                       "replacements": list(relation.replacements)}})
            for item in following:
                if item not in seen:
                    seen.add(item)
                    frontier.append(item)
    return edges


# --- native and explicit mapping input (15.02) ---------------------------------
#
# Version policy. Git documents post-rewrite input as `<old> SP <new> [SP
# <extra-info>] LF`, with extra-info command-dependent and currently empty.
# Native input version 1 understands exactly two fields: a line with extra
# fields, or an unterminated last line, refuses the whole input rather than
# silently truncating it. Explicit mapping files carry their own version
# (`ledgislate_rewrite_map: 1`); an unknown version or any unknown field is
# refused. Neither input is ever completed from branch names or newest commits.

NATIVE_VERSION = 1
NATIVE_COMMANDS = ("amend", "rebase")
MAP_VERSION = 1
MAX_INPUT = 1 << 20


def parse_post_rewrite(command: str, data: bytes, object_format_name: str
                       ) -> tuple[str, tuple[RewriteRelation, ...]]:
    """Git's post-rewrite stdin as relations; several originals of one new commit
    (a squash or fixup in a rebase) become one many_to_one relation."""
    if command not in NATIVE_COMMANDS:
        raise InvalidRequest(f"Git runs post-rewrite for amend or rebase, not {command!r}")
    if object_format_name not in _LENGTH:
        raise InvalidRequest(f"unknown object format {object_format_name!r}")
    if not isinstance(data, bytes) or not data:
        raise InvalidRequest("post-rewrite input names no rewritten commit")
    if len(data) > MAX_INPUT:
        raise InvalidRequest("post-rewrite input exceeds the 1 MiB limit")
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        raise InvalidRequest("post-rewrite input is not ASCII object IDs") from None
    if not text.endswith("\n"):
        raise InvalidRequest("post-rewrite input ends without a newline; refusing a "
                             "possibly truncated mapping")
    groups: dict[str, list[str]] = {}
    for number, line in enumerate(text[:-1].split("\n"), 1):
        fields = line.split(" ")
        if len(fields) > 2:
            raise InvalidRequest(f"post-rewrite line {number} has extra fields that native "
                                 f"input version {NATIVE_VERSION} does not understand; "
                                 "refused rather than truncated")
        if len(fields) != 2:
            raise InvalidRequest(f"post-rewrite line {number} is not '<old> <new>'")
        old, new = (f"{object_format_name}:{value}" for value in fields)
        for value in (old, new):
            if object_format(value) != object_format_name:
                raise InvalidRequest(f"post-rewrite line {number} mixes object formats")
        groups.setdefault(new, []).append(old)
    relations = tuple(RewriteRelation(tuple(olds), (new,)) for new, olds in groups.items())
    return command, relations


def parse_mapping_file(document: object, object_format_name: str
                       ) -> tuple[str, tuple[RewriteRelation, ...], str | None]:
    """A versioned explicit mapping (already parsed JSON) for tools without the hook.

    `{"ledgislate_rewrite_map": 1, "operation": ..., "object_format": ...,
    "relations": [...], "tool": optional name}`; each relation has
    `originals` and exactly one of `replacements`, `dropped: true` or
    `unknown: true`. Object IDs are hexadecimal, optionally tagged with the
    declared object format, which must be the repository's.
    """
    top = {"ledgislate_rewrite_map", "operation", "object_format", "relations", "tool"}
    if type(document) is not dict or "ledgislate_rewrite_map" not in document:
        raise InvalidRequest("a mapping file is a JSON object with ledgislate_rewrite_map")
    if document["ledgislate_rewrite_map"] != MAP_VERSION:
        raise InvalidRequest(f"mapping file version {document['ledgislate_rewrite_map']!r} is "
                             f"not understood; this version reads {MAP_VERSION}")
    unknown = set(document) - top
    if unknown or not {"operation", "object_format", "relations"} <= set(document):
        raise InvalidRequest("mapping file fields are not understood: "
                             + ", ".join(sorted(unknown) or ["missing required fields"]))
    declared = document["object_format"]
    if declared != object_format_name:
        raise InvalidRequest(f"the mapping declares {declared!r} objects; this repository "
                             f"uses {object_format_name}")
    tool = document.get("tool")
    if tool is not None and (not isinstance(tool, str) or not tool.strip()):
        raise InvalidRequest("a mapping file's tool is a nonblank name")
    if type(document["relations"]) is not list or not document["relations"]:
        raise InvalidRequest("a mapping file lists at least one relation")

    def ids(values, label):
        if type(values) is not list or any(not isinstance(v, str) for v in values):
            raise InvalidRequest(f"mapping {label} is a list of object IDs")
        tagged = tuple(v if ":" in v else f"{declared}:{v}" for v in values)
        for value in tagged:
            if object_format(value) != declared:
                raise InvalidRequest(f"mapping object {value} is not a {declared} object")
        return tagged

    relations = []
    for number, item in enumerate(document["relations"], 1):
        if type(item) is not dict or "originals" not in item:
            raise InvalidRequest(f"mapping relation {number} names its originals")
        extra = set(item) - {"originals", "replacements", "dropped", "unknown"}
        fates = [k for k in ("replacements", "dropped", "unknown") if k in item]
        if extra or len(fates) != 1:
            raise InvalidRequest(f"mapping relation {number} has exactly originals and one of "
                                 "replacements, dropped or unknown")
        if fates[0] != "replacements" and item[fates[0]] is not True:
            raise InvalidRequest(f"mapping relation {number}: {fates[0]} is true when present")
        relations.append(RewriteRelation(
            ids(item["originals"], "originals"),
            ids(item["replacements"], "replacements") if fates == ["replacements"] else (),
            fates == ["unknown"]))
    if document["operation"] not in OPERATIONS:
        raise InvalidRequest(f"unknown rewrite operation {document['operation']!r}")
    return document["operation"], tuple(relations), tool


# --- canonical encoding --------------------------------------------------------

def encode_event(event: RewriteEvent) -> dict:
    return {"schema": SCHEMA, "request": event.request, "repository": event.repository,
            "operation": event.operation, "recorded_at": event.recorded_at,
            "source": {"kind": event.source.kind, "reference": event.source.reference,
                       "digest": event.source.digest},
            "relations": [{"originals": list(r.originals), "replacements": list(r.replacements),
                           "unknown": r.unknown} for r in event.relations]}


def decode_event(value: object) -> RewriteEvent:
    """Strictly decode one stored event; unknown fields or schemas are refused."""
    fields = {"schema", "request", "repository", "operation", "recorded_at", "source",
              "relations"}
    if type(value) is not dict or set(value) != fields or value["schema"] != SCHEMA:
        raise InvalidRequest("a rewrite event is malformed or of an unknown schema")
    source = value["source"]
    if type(source) is not dict or set(source) != {"kind", "reference", "digest"}:
        raise InvalidRequest("a rewrite event source is malformed")
    relations = value["relations"]
    if type(relations) is not list or any(
            type(r) is not dict or set(r) != {"originals", "replacements", "unknown"}
            or type(r["originals"]) is not list or type(r["replacements"]) is not list
            for r in relations):
        raise InvalidRequest("a rewrite event relation is malformed")
    return RewriteEvent(value["request"], value["repository"], value["operation"],
                        tuple(RewriteRelation(tuple(r["originals"]), tuple(r["replacements"]),
                                              r["unknown"]) for r in relations),
                        MappingSource(source["kind"], source["reference"], source["digest"]),
                        value["recorded_at"])


def amend_event(rewrite: dict, repository: str, request: str, recorded_at: int) -> RewriteEvent:
    """The amend relation of a verified action (`rewrite_of`, 12.04) as an event."""
    if not rewrite or rewrite.get("operation") != "amend":
        raise InvalidRequest("only a verified amend relation becomes an amend event")
    return RewriteEvent(request, repository, "amend",
                        (RewriteRelation((rewrite["old"],), (rewrite["new"],)),),
                        MappingSource("verified_action", rewrite["action"]), recorded_at)


__all__ = ["Lineage", "MappingSource", "OPERATIONS", "RewriteEvent", "RewriteRelation",
           "SHAPES", "SOURCES", "amend_event", "decode_event", "encode_event",
           "object_format", "parse_mapping_file", "parse_post_rewrite", "record_rewrite",
           "related",
           "reuse_basis", "verification"]
