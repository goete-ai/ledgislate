"""Following a repository-tracked catalogue through explicit policy refresh (23.03).

A state root's `ledgislate.toml` may name a repository-relative catalogue:

    [catalogue]
    tracked = "GATES.md"
    max_bytes = 1048576   # optional; never above the built-in ceiling

The tracked catalogue is read from each case's own captured candidate, by the
blob identity recorded in its inventory, so it is the catalogue at the revision
being qualified. Reading it runs no project code and changes nothing: `status`
and `check` only report how it differs from the case's frozen policy, and the
ordinary `policy refresh` applies it under the existing scope-decision rules.
Only the catalogue and, when followed, input rules (26.01) come from the
repository; settings and limits stay in the state root, so a repository cannot
raise a ceiling. Evidence never moves into the repository.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath

from ledgislate.domain.errors import InvalidRequest, LedgislateError

from .policy import preview_refresh
from .settings import resolve_settings

DEFAULTS = {"tracked": "", "max_bytes": 1_048_576}
CEILINGS = {"max_bytes": 8_388_608}  # Built in; no configuration layer can exceed it.
STATES = {"identical": "current", "presentation": "presentation", "semantic": "pending"}


@dataclass(frozen=True, slots=True)
class Tracked:
    path: str
    max_bytes: int


def tracked_setting(config: dict | None, *, table: str = "catalogue", defaults=None,
                    ceilings=None) -> Tracked | None:
    """The state root's tracked catalogue, or None when it follows none.

    Tracked rules (26.01) share this admission under their own `table`.
    """
    if not config or table not in config:
        return None
    body = config[table]
    if type(body) is not dict:
        raise InvalidRequest(f"[{table}] is a table")
    values = {item.name: item.value for item in resolve_settings(
        defaults or DEFAULTS, workspace=body, ceilings=ceilings or CEILINGS)}
    path = values["tracked"]
    parts = PurePosixPath(path).parts
    if (not path or path.startswith("/") or "\\" in path or not parts
            or any(part in (".", "..") for part in path.split("/"))):
        raise InvalidRequest(f"[{table}] tracked is a repository-relative file path")
    if values["max_bytes"] <= 0:
        raise InvalidRequest(f"[{table}] max_bytes is a positive integer")
    return Tracked(path, values["max_bytes"])


def read(engine, root, context: str, candidate, tracked: Tracked) -> dict:
    """The tracked catalogue in one candidate, with its `state` and blob identity."""
    return {"path": tracked.path, **engine.tracked_catalogue(
        root, context, candidate, tracked.path, tracked.max_bytes)}


def source(engine, root, context: str, candidate, tracked: Tracked) -> tuple[bytes, dict]:
    """The tracked catalogue's bytes, refused with the reason when there are none."""
    found = read(engine, root, context, candidate, tracked)
    if found["state"] != "found":
        raise InvalidRequest(f"the tracked catalogue {tracked.path} is {found['state']} at "
                             f"candidate {candidate.id}: {found['detail']}; pass --catalogue "
                             "to name another")
    return found["data"], found


def compare(engine, root, case, tracked: Tracked) -> dict:
    """How the tracked catalogue differs from a case's frozen policy; never applies it.

    `state` is `current` (semantically and presentationally identical),
    `presentation` (titles or authored weights only; results are unaffected),
    `pending` (semantic changes for `policy refresh`), `invalid`, `missing`,
    `unreadable`, `unsupported` or `closed` (a closed case keeps its policy).
    `change` is the PolicyChange when one could be computed.
    """
    q = case.qualification
    candidate = case.candidates[-1] if case.candidates else None
    base = {"path": tracked.path, "candidate": None if candidate is None else str(candidate.id),
            "frozen_policy": q.policy_id,
            "frozen_presentation": None if q.policy is None else q.policy.presentation_id,
            "blob": None, "tracked_policy": None, "detail": "", "change": None}
    if case.state != "open":
        return {**base, "state": "closed", "detail": "a closed case keeps its frozen policy"}
    if candidate is None:
        return {**base, "state": "unsupported", "detail": "the case has no captured candidate"}
    found = read(engine, root, case.context, candidate, tracked)
    base.update(blob=found["identity"], detail=found["detail"])
    if found["state"] != "found":
        return {**base, "state": found["state"]}
    try:
        change = preview_refresh(q, found["data"], case=case)
    except LedgislateError as error:
        return {**base, "state": "invalid", "detail": error.message}
    return {**base, "state": STATES[change.kind], "tracked_policy": change.new_id,
            "change": change}


__all__ = ["CEILINGS", "DEFAULTS", "Tracked", "compare", "read", "source", "tracked_setting"]
