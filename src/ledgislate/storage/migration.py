"""Migrate a root's cases to history entries (31.02).

Two explicit steps, each repeatable:

1. `upgrade` raises the storage format to `ENTRIES` (2). The step only
   declares the format: no transaction or projection byte changes, as every
   upgrade step must.
2. `migrate_cases` publishes one ordinary generation that re-encodes every
   current schema-1 case as a schema-2 record over history entries. Before
   publishing, each record is rebuilt and must equal the case's schema-1
   value byte for byte and decode to the same `Case`; any difference refuses
   the migration and publishes nothing. The receipt names each migrated case's
   schema-1 projection digest and the comparison. Earlier generations keep
   their schema-1 projections, so history still reads them.

The publication goes through `submit`: the same request ID replays its
receipt, and a migration killed at any point resumes through the ordinary
pending-intent protocol. A root whose cases are all schema 2 already has
nothing to migrate.
"""

from ledgislate.domain.errors import IntegrityFailure, InvalidRequest
from ledgislate.domain.identity import (TypedID, canonical_json, digest_bytes, parse_canonical,
                                        parse_digest, parse_id, verify_bytes)
from ledgislate.domain.records import Envelope, Record

from . import case_entries
from .files import StateRoot, _OS, read_regular
from .format import ENTRIES, storage_version
from .publication import Batch, RootPointer, _manifest
from .recovery import submit

WORKFLOW = "migrate-cases"


def migrate_cases(root: StateRoot, operation: TypedID, *, wait: float = 0.0) -> dict:
    """Re-encode every current schema-1 case as history entries, as one publication."""
    from ledgislate.domain.current import current_rows, summary
    from .cases import _decode_cases, _store_facts, _store_index, load_cases
    if not isinstance(operation, TypedID) or operation.kind != "operation":
        raise InvalidRequest("a migration is identified by an operation ID")
    if storage_version(root) < ENTRIES:
        raise InvalidRequest(f"the root is at storage format {storage_version(root)}; "
                             f"upgrade it to format {ENTRIES} before migrating its cases")
    request = canonical_json({"migrate-cases": ENTRIES})
    generation = TypedID("generation", operation.value)
    result: dict = {}

    def build(head: RootPointer | None) -> Batch:
        if head is None:
            raise InvalidRequest("an empty store has no cases to migrate")
        projections = _manifest(root, head, _OS)["projections"]
        files = case_entries.Files(root)
        book = load_cases(root)
        changed, compared = [], {}
        for name, text in sorted(projections.items()):
            digest = parse_digest(text)
            data = read_regular(root.path / "projections" / f"{digest.hex}.json")
            verify_bytes(digest, data)
            value = parse_canonical(data)
            if type(value) is not dict or value.get("schema") != 1:
                continue  # Already schema 2.
            case = book.get(parse_id(name, "qualification"))
            record = case_entries.encode(files, value, None, None, current_rows(case),
                                         summary(case))
            rebuilt = case_entries.rebuild(files, parse_canonical(record))
            if (rebuilt != value
                    or _decode_cases(((name, rebuilt),)).cases[0] != case):
                raise IntegrityFailure(f"migration refused: case {name} does not rebuild to "
                                       "its schema-1 value; nothing was published")
            changed.append((name, record))
            compared[name] = {"schema_1": text, "equal": True}
        if not changed:
            raise _Nothing()
        result["cases"] = compared
        result["book"] = book
        records = tuple(Record("qualification", f"{name}/{generation}",
                               {"case": name, "projection": str(digest_bytes(data))}, ())
                        for name, data in changed)
        records += (Record("batch_receipt", str(operation),
                           {"workflow": WORKFLOW, "format": ENTRIES, "cases": compared}),)
        envelope = Envelope(head.sequence + 1, operation, digest_bytes(request), generation,
                            head.generation, head.transaction, records)
        return Batch(envelope, tuple(changed),
                     history=tuple(files.added[d] for d in sorted(files.added)))

    try:
        published = submit(root, operation, request, build, wait=wait)
    except _Nothing:
        return {"migrated": {}, "replayed": False, "generation": None, "sequence": None}
    _store_index(root, published.pointer)
    if "book" in result:
        _store_facts(root, published.pointer, result["book"], sorted(result["cases"]))
        cases = result["cases"]
    else:
        cases = _receipt(root, published.pointer, operation)
    return {"migrated": cases, "replayed": published.replayed,
            "generation": str(published.pointer.generation),
            "sequence": published.pointer.sequence}


class _Nothing(Exception):
    """Every current case is schema 2 already: nothing to publish."""


def _receipt(root: StateRoot, pointer: RootPointer, operation: TypedID) -> dict:
    from .cases import lookup_request
    found = lookup_request(root, operation, canonical_json({"migrate-cases": ENTRIES}))
    receipt = found[1] if found else None
    return receipt.get("cases", {}) if isinstance(receipt, dict) else {}


__all__ = ["WORKFLOW", "migrate_cases"]
