"""Input rules frozen per case from a repository-tracked file (26.01).

A case that follows tracked input rules keeps every revision of those rules it
has used: the file's path, its blob identity, the candidate it was read from
and its exact text. The latest revision is the rule set in force, so every
comparison between the case's candidates is classified under one rule set; a
rules change in the repository takes effect only when an explicit
`policy refresh` appends a new revision.

A revision that demands less than the one before it is a narrowing and names
each narrowed rule exactly, so loosening stays visible in history, including
rules that arrive through a merge or rebase. This is a record for good-faith
actors, not an enforcement boundary.
"""

from dataclasses import dataclass, replace

from .cases import CaseBook
from .contracts import Projection
from .coverage import InputPolicy
from .errors import Conflict, InvalidRequest
from .identity import TypedID

NARROWINGS = ("input_set_removed", "input_set_narrowed", "global_set_removed",
              "irrelevant_added", "fallback_relaxed")


@dataclass(frozen=True, slots=True)
class RulesRevision:
    """One rule set a case used, with where it came from and why it changed."""

    path: str
    blob: str
    candidate: str
    text: str
    request: str
    reason: str
    narrowings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("path", "blob", "candidate", "request", "reason"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise InvalidRequest(f"a rules revision names its {name}")
        if not isinstance(self.text, str):
            raise InvalidRequest("a rules revision keeps the rules text")
        if (not isinstance(self.narrowings, tuple)
                or any(not isinstance(item, str) or item.partition(":")[0] not in NARROWINGS
                       or not item.partition(":")[2] for item in self.narrowings)
                or tuple(sorted(set(self.narrowings))) != self.narrowings):
            raise InvalidRequest("rules narrowings are sorted distinct kind:subject names")


def _selector(item) -> str:
    text = item.pattern.decode("utf-8", "backslashreplace")
    return text if item.kind == "glob" else f"{item.kind}={text}"


def rules_changes(old: InputPolicy, new: InputPolicy) -> dict:
    """What changed between two rule sets, and exactly how the new one demands less.

    Removing a set or a global set, dropping a set's include selector or adding
    an exclude, classifying a new path pattern as irrelevant, and relaxing the
    unknown-change fallback are narrowings; everything else broadens or keeps.
    """
    if not isinstance(old, InputPolicy) or not isinstance(new, InputPolicy):
        raise InvalidRequest("rules comparison needs two input policies")
    before, after = old.by_name, new.by_name
    narrowings = [f"input_set_removed:{name}" for name in sorted(before.keys() - after.keys())]
    changed = sorted(name for name in before.keys() | after.keys()
                     if before.get(name) != after.get(name))
    for name in sorted(before.keys() & after.keys()):
        if (not set(before[name].include) <= set(after[name].include)
                or not set(after[name].exclude) <= set(before[name].exclude)):
            narrowings.append(f"input_set_narrowed:{name}")
    narrowings += [f"global_set_removed:{name}"
                   for name in sorted(set(old.global_sets) - set(new.global_sets))]
    known = {s for rule in old.irrelevant for s in rule.include}
    narrowings += sorted({f"irrelevant_added:{_selector(s)}" for rule in new.irrelevant
                          for s in rule.include if s not in known})
    if (old.unknown_changes, new.unknown_changes) == ("invalidate-all", "invalidate-required"):
        narrowings.append("fallback_relaxed:unknown_changes")
    return {
        "changed_sets": changed,
        "global_sets": None if old.global_sets == new.global_sets
        else [list(old.global_sets), list(new.global_sets)],
        "irrelevant_changed": old.irrelevant != new.irrelevant,
        "unknown_changes": None if old.unknown_changes == new.unknown_changes
        else [old.unknown_changes, new.unknown_changes],
        "narrowings": sorted(narrowings)}


def apply_rules(book: CaseBook, case_id: TypedID, revision: RulesRevision,
                projections: tuple[tuple[str, Projection], ...], *, expected_revision: int,
                unknown_inputs: tuple[str, ...]) -> CaseBook:
    """Put a new rule set in force for an open case, reprojecting every gate.

    A gate whose projection is unchanged keeps its selection current; any other
    gate's selected result goes stale through the ordinary comparison. The
    latest candidate's unknown inputs are reclassified under the new rules.
    """
    case = book.get(case_id)
    if case.state != "open":
        raise Conflict(f"case {case_id} is {case.state}; closed cases keep their rules")
    if expected_revision != case.qualification.revision:
        raise Conflict("qualification revision changed")
    if not isinstance(revision, RulesRevision):
        raise InvalidRequest("rules take effect as a RulesRevision")
    supplied = dict(projections)
    if set(supplied) != {gate.id for gate in case.qualification.gates}:
        raise InvalidRequest("a rules change supplies a projection for exactly every gate")
    q = case.qualification
    candidate = (case.candidates[-1].admitted() if case.candidates else q.candidate)
    candidate = replace(candidate, unknown_inputs=tuple(sorted(
        set(candidate.unknown_inputs) | set(unknown_inputs))))
    qualification = replace(q, candidate=candidate, revision=q.revision + 1,
                            gates=tuple(replace(gate, projection=supplied[gate.id])
                                        for gate in q.gates))
    updated = replace(case, qualification=qualification, rules=case.rules + (revision,))
    return CaseBook(tuple(updated if c.id == case_id else c for c in book.cases), book.selected)


__all__ = ["NARROWINGS", "RulesRevision", "apply_rules", "rules_changes"]
