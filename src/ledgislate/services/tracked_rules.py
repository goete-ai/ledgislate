"""Following repository-tracked input rules through explicit policy refresh (26.01).

A state root's `ledgislate.toml` may name a repository-relative rules file:

    [rules]
    tracked = "ledgislate-rules.toml"
    max_bytes = 262144   # optional; never above the built-in ceiling

The file holds only input rules (`[inputs]`, `[input_sets.*]` and
`[[coverage.irrelevant]]`). Machine-local settings such as retention, execution
and workspace limits stay in the state root; a tracked file containing any of
them is refused, not partly read. Rules come from one source: a state root that
follows tracked rules declares none of its own.

Like a tracked catalogue (23.03), the file is read from a captured candidate by
blob identity and no project code runs. `begin` freezes it into the case,
`status` and `check` report how the repository's copy differs, and only
`policy refresh` puts a new revision in force, naming any narrowing.
"""

from __future__ import annotations

import tomllib

from ledgislate.domain.coverage import InputPolicy, parse_input_policy, unclassified
from ledgislate.domain.errors import InvalidRequest, LedgislateError
from ledgislate.domain.tracked_rules import rules_changes

from .tracked_catalogue import Tracked, tracked_setting

DEFAULTS = {"tracked": "", "max_bytes": 262_144}
CEILINGS = {"max_bytes": 1_048_576}  # Built in; no configuration layer can exceed it.
RULE_TABLES = frozenset({"inputs", "input_sets", "coverage"})
_ALLOWED = RULE_TABLES | {"schema"}


def rules_setting(config: dict | None) -> Tracked | None:
    """The state root's tracked rules file, or None when its own rules apply."""
    if not config or "rules" not in config:
        return None
    tracked = tracked_setting(config, table="rules",
                              defaults=DEFAULTS, ceilings=CEILINGS)
    own = sorted(RULE_TABLES & set(config))
    if own:
        raise InvalidRequest(
            f"the state root follows tracked rules in {tracked.path}, so it declares no "
            f"rules of its own; remove [{'], ['.join(own)}] or stop following them")
    return tracked


def parse_rules(data: bytes, path: str) -> InputPolicy:
    """Admit a tracked rules file: input rules only, strictly."""
    try:
        config = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise InvalidRequest(f"tracked rules {path} are invalid: {error}") from None
    other = sorted(set(config) - _ALLOWED)
    if other:
        raise InvalidRequest(
            f"tracked rules {path} may hold only [inputs], [input_sets] and [coverage]; "
            f"[{'], ['.join(other)}] stay in the state root's ledgislate.toml")
    return parse_input_policy(config)


def require_classified(policy: InputPolicy, paths) -> None:
    """Followed policy files must be classified, so editing them changes no gate.

    Otherwise each edit would be an unknown input change that invalidates
    required gates; their effect belongs to `policy refresh`.
    """
    for path in paths:
        if path is not None and unclassified(path.encode("utf-8"), policy):
            raise InvalidRequest(f"the tracked rules must classify {path}, normally in "
                                 "[[coverage.irrelevant]], so its edits reach gates only "
                                 "through policy refresh")


def read(engine, root, context: str, candidate, tracked: Tracked) -> dict:
    """The tracked rules file in one candidate, with its `state` and blob identity."""
    return {"path": tracked.path, **engine.tracked_catalogue(
        root, context, candidate, tracked.path, tracked.max_bytes)}


def load(engine, root, context: str, candidate, tracked: Tracked, *,
         catalogue: str | None = None) -> tuple[str, InputPolicy, str]:
    """(text, rules, blob) of the tracked rules in `candidate`, refused with the reason."""
    found = read(engine, root, context, candidate, tracked)
    if found["state"] != "found":
        raise InvalidRequest(f"the tracked rules {tracked.path} are {found['state']} at "
                             f"candidate {candidate.id}: {found['detail']}")
    policy = parse_rules(found["data"], tracked.path)
    require_classified(policy, (tracked.path, catalogue))
    try:
        text = found["data"].decode("utf-8")
    except UnicodeDecodeError:  # parse_rules already refused it.
        raise InvalidRequest(f"tracked rules {tracked.path} are not UTF-8") from None
    return text, policy, found["identity"]


def frozen(case) -> InputPolicy | None:
    """The rules a case froze, or None when it follows the state root's rules."""
    if not case.rules:
        return None
    latest = case.rules[-1]
    return parse_rules(latest.text.encode("utf-8"), latest.path)


def compare(engine, root, case, tracked: Tracked, state_rules: InputPolicy, *,
            catalogue: str | None = None) -> dict:
    """How the repository's rules differ from those a case froze; never applies them.

    `state` is `current`, `pending` (a change for `policy refresh`, with its
    narrowings), `invalid`, `missing`, `unreadable`, `unsupported` or `closed`.
    """
    candidate = case.candidates[-1] if case.candidates else None
    latest = case.rules[-1] if case.rules else None
    base = {"path": tracked.path, "candidate": None if candidate is None else str(candidate.id),
            "frozen": None if latest is None else {"source": "tracked", "path": latest.path,
                                                   "blob": latest.blob,
                                                   "candidate": latest.candidate},
            "blob": None, "detail": "", "change": None}
    if latest is None:
        base["frozen"] = {"source": "state_root"}
    if case.state != "open":
        return {**base, "state": "closed", "detail": "a closed case keeps its frozen rules"}
    if candidate is None:
        return {**base, "state": "unsupported", "detail": "the case has no captured candidate"}
    found = read(engine, root, case.context, candidate, tracked)
    base.update(blob=found["identity"], detail=found["detail"])
    if found["state"] != "found":
        return {**base, "state": found["state"]}
    try:
        text, new, blob = load(engine, root, case.context, candidate, tracked,
                               catalogue=catalogue)
    except LedgislateError as error:
        return {**base, "state": "invalid", "detail": error.message}
    named = {name for revision in case.qualification.policy.gates
             for name in revision.inputs.sets or ()}
    undefined = sorted(named - new.by_name.keys())
    if undefined:
        return {**base, "state": "invalid",
                "detail": f"undefined input set: {', '.join(undefined)}"}
    if latest is not None and (latest.path, latest.text) == (tracked.path, text):
        return {**base, "state": "current"}
    old = frozen(case) if latest is not None else state_rules
    return {**base, "state": "pending", "change": rules_changes(old, new)}


__all__ = ["CEILINGS", "DEFAULTS", "RULE_TABLES", "compare", "frozen", "load", "parse_rules",
           "read", "require_classified", "rules_setting"]
