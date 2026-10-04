"""Typed changes between two captured inventories, computed conservatively.

Every path present in either inventory is compared by presence, type, mode and
identity (content or symlink target). A rename is reported as a deletion plus
an addition, so both paths count for invalidation; a byte-equal rename is only
annotated as a probable rename for explanations. A copy is an addition. An
incomplete inventory on either side makes the comparison unknown with its
reasons: it never yields an empty diff.
"""

from dataclasses import dataclass

from .candidates import Inventory, InventoryEntry
from .errors import InvalidRequest

KINDS = ("added", "deleted", "modified", "type_changed", "mode_changed")


@dataclass(frozen=True, slots=True)
class Change:
    path: bytes
    kind: str
    before: InventoryEntry | None
    after: InventoryEntry | None
    rename_of: bytes | None = None   # Explanation only; never reduces invalidation.


@dataclass(frozen=True, slots=True)
class Diff:
    changes: tuple[Change, ...]
    complete: bool
    unknown: tuple[str, ...] = ()

    @property
    def paths(self) -> tuple[bytes, ...]:
        return tuple(change.path for change in self.changes)


def _present(entry: InventoryEntry | None) -> InventoryEntry | None:
    return None if entry is None or entry.type == "absent" else entry


def diff(before: Inventory, after: Inventory) -> Diff:
    """Compare two inventories; the baseline is the inventory a result used."""
    if not isinstance(before, Inventory) or not isinstance(after, Inventory):
        raise InvalidRequest("changes are computed between two inventories")
    old = {e.path: e for e in before.entries}
    new = {e.path: e for e in after.entries}
    changes = []
    for path in sorted(old.keys() | new.keys()):
        a, b = _present(old.get(path)), _present(new.get(path))
        if a == b:
            continue
        if a is None:
            changes.append(Change(path, "added", None, b))
        elif b is None:
            changes.append(Change(path, "deleted", a, None))
        elif a.type != b.type:
            changes.append(Change(path, "type_changed", a, b))
        elif a.identity != b.identity:
            changes.append(Change(path, "modified", a, b))
        else:
            changes.append(Change(path, "mode_changed", a, b))
    deleted = {c.before.identity: c.path for c in changes if c.kind == "deleted"}
    annotated = tuple(
        Change(c.path, c.kind, c.before, c.after, deleted.get(c.after.identity))
        if c.kind == "added" and c.after.identity in deleted else c for c in changes)
    unknown = tuple(f"before: {r}" for r in before.unknown) + tuple(
        f"after: {r}" for r in after.unknown)
    return Diff(annotated, not unknown, unknown)
