"""Derived per-case facts of the captures cases name, for whole-root readers (31.07).

Reclamation, diagnosis and retention need every case's references to
captures. Deriving them means decoding every case's whole history; at storage
format 2 that is every history batch. Each case's raw reference facts
(`domain.holds.case_facts`: captures and their classes, state, closure time and
sequence, unresolved gates, selected outcomes, pinned captures, unsettled and
active actions) are instead kept in `capture-index/<case>.json` beside the
digest of the projection they were derived from. Holds that depend on the
clock or on other cases are still decided when read (`references_from`).

It is derived data, not part of the published format. Only a writer stores
it, right after publishing; an entry is used only while its projection digest
is the one the current manifest names, and anything missing, unreadable or
stale is derived from the decoded case in memory. Reads never write it.
"""

from ledgislate.domain.errors import IntegrityFailure, InvalidRequest, StorageFailure
from ledgislate.domain.identity import canonical_json, parse_canonical

from .files import StateRoot, _OS, read_regular, write_durable

FOLDER = "capture-index"


def store(root: StateRoot, facts: dict[str, tuple[str, dict]]) -> None:
    """Best effort, by the writer: `facts[case] = (projection digest, case_facts)`."""
    folder = root.path / FOLDER
    try:
        folder.mkdir(mode=0o700, exist_ok=True)
        for name, (digest, value) in sorted(facts.items()):
            write_durable(folder, f"{name}.json", canonical_json(
                {"schema": 1, "projection": digest, "facts": value}),
                replace=True, token="captureindex", ops=_OS)
    except Exception:  # A cache: failing to keep it changes nothing.
        pass


def _read(root: StateRoot, name: str, digest: str) -> dict | None:
    try:
        value = parse_canonical(read_regular(root.path / FOLDER / f"{name}.json"))
    except (FileNotFoundError, IntegrityFailure, InvalidRequest, StorageFailure, OSError):
        return None
    if (type(value) is not dict or value.get("schema") != 1
            or value.get("projection") != digest or type(value.get("facts")) is not dict):
        return None
    return value["facts"]


def current_facts(root: StateRoot) -> dict[str, dict]:
    """Every current case's reference facts, without decoding a case the index covers."""
    from .cases import load_cases
    return facts_of(root, load_cases(root))


def facts_of(root: StateRoot, book) -> dict[str, dict]:
    """The reference facts of every case of `book`, a stored generation's book.

    The index answers for a case while its entry names the projection that
    generation names; any other case is decoded from the same book.
    """
    from ledgislate.domain.holds import case_facts
    from ledgislate.domain.identity import parse_id
    manifest = getattr(getattr(book, "source", None), "manifest", None)
    if manifest is None or getattr(book, "overlay", None):
        return {str(case.id): case_facts(case) for case in book.cases}
    found = {}
    for name, digest in sorted(manifest["projections"].items()):
        facts = _read(root, name, digest)
        found[name] = (facts if facts is not None
                       else case_facts(book.get(parse_id(name, "qualification"))))
    return found


__all__ = ["FOLDER", "current_facts", "facts_of", "store"]
