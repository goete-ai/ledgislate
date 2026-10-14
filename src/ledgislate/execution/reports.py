"""Explicit validation of owned imported reports through shared publication."""

from ledgislate.domain.codec import encode
from ledgislate.domain.errors import IntegrityFailure, InvalidRequest
from ledgislate.domain.identity import canonical_json, parse_id, verify_bytes
from ledgislate.domain.report_contract import MAX_BYTES
from ledgislate.domain.reports import prepare_validation, record_validation
from ledgislate.storage.cases import (load_cases, load_request_cases, lookup_request, transact)
from ledgislate.storage.evidence import read_capture_metadata
from ledgislate.storage.files import read_regular
from ledgislate.storage.inspection import evidence_ref


def validate_import(root, case_id, ticket_id, capture_id, *, operation, origin):
    """Check an already captured file; never reopen its original external path.

    Parsing and hashing happen outside the ledger lock. The publisher fences the
    ticket/observed-run snapshot and pins the exact report object by a transaction
    reference. An identical request replays its original validation, even when
    retention has since removed its payload. New validations require owned bytes.
    """
    if isinstance(capture_id, str):
        capture_id = parse_id(capture_id, "capture")
    if getattr(operation, "kind", None) != "operation":
        raise InvalidRequest("report validation needs an operation ID")
    request = canonical_json({"op": "validate_report", "case": str(case_id),
                              "ticket": str(ticket_id), "capture": str(capture_id),
                              "origin": encode(origin)})
    prior = lookup_request(root, operation, request)
    if prior is not None:
        _, receipt = prior
        book = load_request_cases(root, operation, request)
        return next(row for row in book.get(case_id).reports if row.id == receipt["validation"])
    before = load_cases(root)
    case = before.get(case_id)
    ticket = next((t for t in case.tickets if t.id == ticket_id), None)
    if ticket is None:
        raise InvalidRequest("report validation needs the original issued ticket")
    execution = next((r for r in case.executions if r.ticket.id == ticket_id), None)
    metadata = read_capture_metadata(root, capture_id)
    if metadata.kind != "file":
        raise InvalidRequest("structured report validation requires an owned file attachment")
    if metadata.size > MAX_BYTES:
        raise InvalidRequest("report exceeds the 8 MiB validation limit; it remains attachment-only")
    ref = evidence_ref(root, capture_id)
    if ref.availability != "owned_original":
        raise IntegrityFailure(f"report attachment is {ref.availability}; cannot validate its bytes")
    data = read_regular(root.path / "objects" / "sha256" / metadata.object.hex, limit=MAX_BYTES)
    verify_bytes(metadata.object, data)
    if len(data) != metadata.size:
        raise IntegrityFailure("report attachment size differs from its captured manifest")
    validation = prepare_validation(ticket, data, capture=str(capture_id), origin=origin,
                                    execution=execution)
    published, book = transact(root, operation, request,
             lambda book: record_validation(book, case_id, validation, ticket=ticket, execution=execution),
             receipt=lambda: {"validation": validation.id})
    if published.replayed:
        # Another caller may have published this exact request after our early
        # lookup, against a newer terminal execution snapshot. Return its stored
        # assessment, never our losing prepublication computation.
        _, receipt = lookup_request(root, operation, request)
        return next(row for row in book.get(case_id).reports if row.id == receipt["validation"])
    return validation
