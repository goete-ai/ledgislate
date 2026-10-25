"""The size limit in force for ordinary evidence capture (27.01).

A state root's `ledgislate.toml` may set:

    [evidence]
    max_capture_bytes = 4294967296   # the default limit for each capture
    capture_ceiling = 17179869184    # the most any command may request

A command may name its own limit (`--max-bytes`, or `max_bytes` in the API),
which takes precedence over the configured default. Every limit stays at or
below the operator's `capture_ceiling`, which itself stays at or below the
built-in ceiling. A directory's limit covers the total of its files. The
limit applies to message, standard-input, file, directory and imported-report
captures; execution output has its own `--max-output-bytes`.
"""

from __future__ import annotations

from ledgislate.domain.errors import InvalidRequest

from .settings import resolve_settings

DEFAULT = 1 << 30   # 1 GiB
BUILT_IN = 1 << 40  # 1 TiB; no configuration layer can exceed it.
_DEFAULTS = {"max_capture_bytes": DEFAULT, "capture_ceiling": BUILT_IN}


def capture_limit(config: dict | None, explicit: int | None = None) -> tuple[int, str]:
    """(bytes, source) of the limit in force; `source` is explicit, workspace or default."""
    table = (config or {}).get("evidence", {})
    if type(table) is not dict:
        raise InvalidRequest("[evidence] is a table")
    if explicit is not None and (type(explicit) is not int or explicit <= 0):
        raise InvalidRequest("a capture limit is a positive number of bytes")
    ceiling = {s.name: s.value for s in resolve_settings(
        _DEFAULTS, workspace=table, ceilings={"capture_ceiling": BUILT_IN})}["capture_ceiling"]
    found = {s.name: s for s in resolve_settings(
        {"max_capture_bytes": DEFAULT},
        workspace={k: v for k, v in table.items() if k == "max_capture_bytes"},
        explicit={} if explicit is None else {"max_capture_bytes": explicit},
        ceilings={"max_capture_bytes": ceiling})}["max_capture_bytes"]
    if found.value <= 0 or ceiling <= 0:
        raise InvalidRequest("[evidence] limits are positive numbers of bytes")
    return found.value, found.source


def refusal(error: InvalidRequest, limit: int, source: str) -> InvalidRequest:
    """A limit refusal that says where the limit came from and how to change it."""
    where = {"explicit": "--max-bytes", "workspace": "[evidence] max_capture_bytes",
             "default": "the built-in default"}[source]
    return InvalidRequest(f"{error.message} (limit {limit} bytes from {where}; pass "
                          "--max-bytes or set [evidence] max_capture_bytes, up to "
                          "[evidence] capture_ceiling)")


__all__ = ["BUILT_IN", "DEFAULT", "capture_limit", "refusal"]
