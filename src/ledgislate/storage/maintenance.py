"""Maintenance intents: resumable, receipted application of a retention plan (16.06).

An intent file (`maintenance/<plan>.json`) is written before any destructive
step and removed only after the plan's receipt is published, so an
interrupted apply is visible and an exact retry resumes it. The steps
themselves (packing, deletion) are idempotent; this module only records
where an apply stands.
"""

import os

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.identity import canonical_json, parse_canonical

from .files import (FileOps, StateRoot, _OS, read_regular, sync_directory, write_durable,
                    unlink_guarded)
from .publication import _exists


def _name(plan: str) -> str:
    if not isinstance(plan, str) or not plan.isalnum():
        raise InvalidRequest("a maintenance plan is named by its alphanumeric digest")
    return f"{plan}.json"


def write_intent(root: StateRoot, plan: str, value: dict, *, ops: FileOps = _OS) -> None:
    folder = root.path / "maintenance"
    try:
        os.mkdir(folder, 0o700)
    except FileExistsError:
        pass
    write_durable(folder, _name(plan), canonical_json({"schema": 1, **value}), replace=True,
                  token="maint", ops=ops)


def read_intents(root: StateRoot, *, ops: FileOps = _OS) -> dict[str, dict]:
    folder = root.path / "maintenance"
    if not folder.is_dir():
        return {}
    return {name[:-5]: parse_canonical(read_regular(folder / name, ops=ops))
            for name in sorted(os.listdir(folder))
            if name.endswith(".json") and not name.startswith(".")}


RUNS = "maintenance-runs"


def write_run(root: StateRoot, name: str, value: dict, *, ops: FileOps = _OS) -> None:
    """Record one automatic maintenance run (25.02); its state is rewritten in place."""
    if not isinstance(name, str) or not name.replace("-", "").isalnum():
        raise InvalidRequest("a maintenance run is named by its start time and identity")
    folder = root.path / RUNS
    try:
        os.mkdir(folder, 0o700)
    except FileExistsError:
        pass
    write_durable(folder, f"{name}.json", canonical_json({"schema": 1, **value}), replace=True,
                  token="mrun", ops=ops)


def read_runs(root: StateRoot, *, ops: FileOps = _OS) -> list[dict]:
    """Every recorded automatic run, oldest first."""
    folder = root.path / RUNS
    if not folder.is_dir():
        return []
    return [parse_canonical(read_regular(folder / name, ops=ops))
            for name in sorted(os.listdir(folder))
            if name.endswith(".json") and not name.startswith(".")]


def clear_intent(root: StateRoot, plan: str, *, ops: FileOps = _OS) -> None:
    path = root.path / "maintenance" / _name(plan)
    if _exists(path, ops):
        unlink_guarded(path, ops=ops)
        sync_directory(root.path / "maintenance", ops=ops)
