"""Explicit, exact loss acknowledgements, published without rewriting history.

An acknowledgement is an audit fact, never replacement evidence. Only missing
files qualify. The retained history starts at an exact, verified root pointer;
every subsequent publication and all surviving bytes remain subject to normal
integrity checks. Imported acknowledgements describe their source only.
"""

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest
from ledgislate.domain.identity import (TypedID, canonical_json, digest_bytes, parse_digest,
                                        parse_id)

from .files import StateRoot, _OS, read_regular

WORKFLOW = "integrity.accept_loss"


def receipts(envelopes):
    """Native acknowledgements, in the order supplied by the verified chain."""
    for envelope in envelopes:
        for record in envelope.records:
            if record.kind != "batch_receipt":
                continue
            body = record.fields
            if body.get("workflow") == WORKFLOW:
                validate(body)
                base = body["base"]
                if (base["sequence"] != envelope.sequence - 1
                        or base["generation"] != str(envelope.previous_generation)
                        or base["transaction"] != str(envelope.previous_transaction)):
                    raise InvalidRequest("loss receipt does not bind its preceding generation")
                yield body


def validate(body):
    """Reject an unfamiliar receipt rather than broadening its interpretation."""
    from .publication import _pointer
    fields = {"schema", "workflow", "base", "history", "cases", "payloads", "references"}
    if type(body) is dict and "retained_captures" in body:
        fields.add("retained_captures")
    if (type(body) is not dict or set(body) != fields
            or type(body["schema"]) is not int or body["schema"] != 1):
        raise InvalidRequest("unknown loss acknowledgement schema or fields")
    if (body["workflow"] != WORKFLOW or type(body["cases"]) is not dict
            or type(body["payloads"]) is not dict or type(body["references"]) is not list):
        raise InvalidRequest("invalid loss acknowledgement declarations")
    base = _pointer(body["base"])
    history = body["history"]
    if history is not None:
        if type(history) is not dict or set(history) != {
                "start", "lost_sequences", "known_generations"}:
            raise InvalidRequest("invalid acknowledged history declaration")
        start = _pointer(history["start"])
        if not 1 < start.sequence <= base.sequence or history["lost_sequences"] != [
                1, start.sequence - 1]:
            raise InvalidRequest("invalid acknowledged history boundary")
    for name, row in body["cases"].items():
        parse_id(name, "qualification")
        if (type(row) is not dict or row.get("state") != "closed_finalized"
                or not isinstance(row.get("context"), str)
                or type(row.get("projections")) is not list or not row["projections"]):
            raise InvalidRequest("a lost case needs its last known finished state and context")
        for text in row["projections"]:
            parse_digest(text)
    for text, needs in body["payloads"].items():
        parse_digest(text)
        if type(needs) is not list or not needs or any(
                not isinstance(need, str) or not need.startswith("needed by ") for need in needs):
            raise InvalidRequest("an acknowledged payload names what needed it")
    for row in body["references"]:
        if type(row) is not dict or set(row) != {"kind", "id", "digest"}:
            raise InvalidRequest("invalid acknowledged record reference")
        from ledgislate.domain.records import RecordRef
        RecordRef(row["kind"], row["id"], parse_digest(row["digest"]))
    if type(body.get("retained_captures", [])) is not list:
        raise InvalidRequest("retained capture identities must be an array")
    for capture in body.get("retained_captures", []):
        parse_id(capture, "capture")


def summary(envelopes):
    """Exact declarations from retained native receipts, without a global cache."""
    found = {"receipts": [], "projections": {}, "payloads": {}, "references": {}, "captures": set()}
    for body in receipts(envelopes):
        found["receipts"].append(body)
        for case, row in body["cases"].items():
            found["projections"].update(dict.fromkeys(row["projections"], case))
        for digest, needs in body["payloads"].items():
            found["payloads"][digest] = sorted(set(found["payloads"].get(digest, []) + needs))
        for row in body["references"]:
            found["references"][(row["kind"], row["id"], row["digest"])] = row
        found["captures"].update(body.get("retained_captures", []))
    return found


def history_start(envelope):
    """The boundary declared by this transaction, if any (never a wildcard)."""
    from .publication import _pointer
    boundaries = [body["history"]["start"] for body in receipts((envelope,))
                  if body["history"] is not None]
    if not boundaries:
        return None
    start = _pointer(max(boundaries, key=lambda p: p["sequence"]))
    if start.sequence >= envelope.sequence:
        raise InvalidRequest("loss acknowledgement starts after its publication")
    return start


def audit_receipts(envelopes):
    """Native and imported source audit facts, without applying source waivers."""
    found, seen = [], set()
    for envelope in envelopes:
        rows = list(receipts((envelope,)))
        for record in envelope.records:
            if record.kind == "batch_receipt":
                rows.extend(record.fields.get("source_loss_acknowledgements", []))
        for body in rows:
            validate(body)
            digest = digest_bytes(canonical_json(body))
            if digest not in seen:
                seen.add(digest)
                found.append(body)
    return found


def plan(root: StateRoot, *, progress=None, ops=_OS):
    """Find losses with the production integrity checker; never write or repair.

    All retained payloads are hashed: presence alone cannot exclude alteration.
    Unknown case state is a refusal. A matching derived case index supplies the
    explicitly labelled last-known facts of a case whose bytes are all gone.
    """
    from .integrity import verify, _History, _Report
    from .inspection_index import Indexes
    from .publication import read_root, _manifest
    head = read_root(root, ops=ops)
    if head is None:
        raise InvalidRequest("an empty root has no losses to acknowledge")
    report = verify(root, payloads=True, progress=progress, ops=ops)
    if report["generation"] != str(head.generation) or read_root(root, ops=ops) != head:
        raise Conflict("root changed during the loss preview; inspect a new dry run")
    from ledgislate.domain.errors import LedgislateError
    try:
        manifest = _manifest(root, head, ops)
    except LedgislateError as error:
        # The head cannot supply a projection map or a safe publication base.
        # Keep the check's actual findings visible in the dry-run refusal list.
        refusals = report["problems"] or [{"kind": "corrupt", "subject": "manifest",
                    "name": str(head.generation), "detail": error.message}]
        return {"dry_run": True, "plan_digest": None, "receipt": None,
                "refusals": refusals, "problem_count": len(report["problems"]),
                "can_accept": False, "changed": True}
    with Indexes(root.path) as indexes:
        history_report = _Report()
        history = _History(root, head, history_report, ops, indexes)
        oldest = next(history._pointers(), None)
        prior = summary(history.envelopes())
        versions = indexes.index()
        for envelope in history.envelopes():
            _versions(envelope, versions)
        prefix, prefix_problems, prefix_receipts = _prefix(root, oldest, versions, ops)
        cases, case_problems = _lost_cases(root, head, manifest, versions, ops)
        refusals = prefix_problems + case_problems
        for name in report["pending"] + report.get("in_flight", []):
            refusals.append({"kind": "refused", "subject": "publication", "name": name,
                             "detail": "resolve the pending publication before accepting loss"})
        payloads, references = {}, []
        retained_captures = set(prior["captures"])
        if cases:
            # Lost case projections no longer tell us which surviving capture
            # records they owned. Keep the exact present identities as audit
            # references, without inventing their case ownership or gate meaning.
            folder = root.path / "staging"
            if folder.is_dir():
                retained_captures.update(name[:-5] for name in indexes.names(folder)
                                         if name.endswith(".json") and not name.startswith("."))
        accepted_projections = {d for row in cases.values() for d in row["projections"]}
        for problem in report["problems"]:
            kind, subject, name = (problem[k] for k in ("kind", "subject", "name"))
            if kind == "missing" and subject == "object":
                payloads.setdefault(name, []).append(problem["detail"])
            elif kind == "missing" and subject == "projection" and name in cases and any(
                    d in problem["detail"] for d in accepted_projections):
                continue
            elif kind == "missing" and subject in ("manifest", "transaction") and prefix:
                # Only the exact break encountered by this same chain walk.
                if problem not in history_report.problems:
                    refusals.append(problem)
            elif kind == "missing" and subject == "reference" and prefix:
                continue  # Bound to exact reference digests below.
            else:
                refusals.append(problem)
        if prefix:
            missing = {p["name"] for p in report["problems"]
                       if p["kind"] == "missing" and p["subject"] == "reference"}
            for envelope in history.envelopes():
                for record in envelope.records:
                    for ref in record.references:
                        if f"{ref.kind} {ref.id}" in missing:
                            row = ref.encoded()
                            if row not in references:
                                references.append(row)
        # Retain earlier declarations if a later loss cuts off their receipt.
        for body in prefix_receipts + prior["receipts"]:
            cases = {**body["cases"], **cases}
            for digest, needs in body["payloads"].items():
                payloads[digest] = sorted(set(payloads.get(digest, []) + needs))
            for row in body["references"]:
                if row not in references:
                    references.append(row)
            retained_captures.update(body.get("retained_captures", []))
        receipt = {"schema": 1, "workflow": WORKFLOW, "base": head.encoded(),
                   "history": prefix, "cases": dict(sorted(cases.items())),
                   "payloads": {d: sorted(set(needs)) for d, needs in sorted(payloads.items())},
                   "retained_captures": sorted(retained_captures),
                   "references": sorted(references, key=lambda r: (r["kind"], r["id"], r["digest"]))}
        unique = []
        for row in refusals:
            if row not in unique:
                unique.append(row)
        if read_root(root, ops=ops) != head:
            raise Conflict("root changed during the loss preview; inspect a new dry run")
        return {"dry_run": True, "plan_digest": str(digest_bytes(canonical_json(receipt))),
                "receipt": receipt, "refusals": unique,
                "problem_count": len(report["problems"]), "can_accept": not unique,
                "changed": bool(report["problems"])}


def _versions(envelope, versions):
    for record in envelope.records:
        if record.kind == "qualification":
            fields = record.fields
            case, digest = fields.get("case"), fields.get("projection")
            if case and digest:
                parse_id(case, "qualification")
                parse_digest(digest)
                versions[case] = sorted(set(versions.get(case, []) + [digest]))


def _prefix(root, start, versions, ops):
    """Inspect surviving prefix transactions too: alteration is never accepted.

    Missing manifests do not erase the transaction digest links. Those links
    still authenticate surviving case projection names in the lost prefix.
    Unknown generation IDs in a missing run are represented by their exact
    sequence interval, rather than invented names.
    """
    from .publication import _transaction_name
    from .files import entries
    from ledgislate.domain.records import decode_envelope
    from ledgislate.domain.identity import parse_canonical
    if start is None or start.sequence == 1:
        return None, [], []
    data = read_regular(root.path / "transactions" / _transaction_name(
        start.sequence, start.operation), ops=ops)
    first = decode_envelope(data, start.transaction)
    by_sequence = {}
    for name in entries(root.path / "transactions"):
        try:
            sequence = int(name.split("-", 1)[0])
        except ValueError:
            continue
        if sequence < start.sequence:
            by_sequence.setdefault(sequence, []).append(name)
    known, refusals, acknowledged = [], [], []
    sequence, generation, expected = start.sequence - 1, first.previous_generation, first.previous_transaction
    while sequence > 0:
        row = {"sequence": sequence, "generation": str(generation) if generation else None}
        names = by_sequence.get(sequence, [])
        if len(names) != 1:
            known.append(row)
            break
        try:
            envelope = decode_envelope(read_regular(root.path / "transactions" / names[0],
                                                    ops=ops), expected)
            if envelope.generation != generation or envelope.sequence != sequence:
                raise IntegrityFailure("prefix transaction binding differs")
            _versions(envelope, versions)
            acknowledged.extend(receipts((envelope,)))
            row["transaction"] = str(expected)
            path = root.path / "generations" / f"{generation}.json"
            if path.exists():
                value = parse_canonical(read_regular(path, ops=ops))
                if value.get("operation") != str(envelope.operation) or value.get(
                        "sequence") != sequence:
                    raise IntegrityFailure("prefix manifest binding differs")
            known.append(row)
            sequence -= 1
            generation, expected = envelope.previous_generation, envelope.previous_transaction
        except (InvalidRequest, IntegrityFailure) as error:
            refusals.append({"kind": "corrupt", "subject": "transaction", "name": names[0],
                             "detail": error.message})
            break
    return {"start": start.encoded(), "lost_sequences": [1, start.sequence - 1],
            "known_generations": sorted(known, key=lambda r: r["sequence"])}, refusals, acknowledged


def _lost_cases(root, head, manifest, versions, ops):
    from .case_index import _read
    from .publication import _exists
    index = _read(root, str(head.generation)) or {}
    found, refusals = {}, []
    for case, text in sorted(manifest["projections"].items()):
        if _exists(root.path / "projections" / f"{parse_digest(text).hex}.json", ops):
            continue
        digests = sorted(set(versions.get(case, []) + [text]))
        facts = index.get(case, {})
        if type(facts) is not dict:
            facts = {}  # A malformed derived entry proves no finished state.
        reason = None
        if any(_exists(root.path / "projections" / f"{parse_digest(d).hex}.json", ops)
               for d in digests):
            reason = "an earlier projection survives; use explicit rebuild/restore instead"
        elif (facts.get("digest") != text or facts.get("state") != "closed_finalized"
              or not isinstance(facts.get("context"), str) or facts.get("selected_in") != []):
            reason = "current case is open, selected, or its last known finished state is unavailable"
        if reason:
            refusals.append({"kind": "refused", "subject": "case", "name": case,
                             "detail": reason})
        else:
            found[case] = {"context": facts["context"], "state": facts["state"],
                           "projections": digests,
                           "last_known_facts": f"case-indexes/{head.generation}.json",
                           "current_projection": text}
    return found, refusals


def accept(root, operation, *, confirm=False, expected=None, progress=None, ops=_OS, wait=0.0):
    """Publish one receipt through ordinary request recovery and exact replay."""
    from ledgislate.domain.records import Envelope, Record
    from .files import collection_guard
    from .publication import Batch
    from .recovery import submit
    if not confirm:
        raise InvalidRequest("accept-loss requires --confirm-history-loss")
    if expected is not None:
        parse_digest(expected)
    request = canonical_json({"accept_loss": 1, "confirm_history_loss": True,
                              "plan_digest": expected})
    result = {}

    def build(head):
        proposed = plan(root, progress=progress, ops=ops)
        if expected is not None and expected != proposed["plan_digest"]:
            raise Conflict("losses or root changed since the dry run; inspect a new dry run")
        if proposed["refusals"]:
            raise IntegrityFailure("accept-loss refused: " + "; ".join(
                f"{r['subject']} {r['name']}: {r['detail']}" for r in proposed["refusals"][:5]))
        if not proposed["changed"]:
            raise InvalidRequest("no unacknowledged losses to accept")
        body = proposed["receipt"]
        validate(body)
        generation = TypedID("generation", operation.value)
        envelope = Envelope(head.sequence + 1, operation, digest_bytes(request), generation,
                            head.generation, head.transaction,
                            (Record("batch_receipt", str(operation), body),))
        result.update(body)
        from .publication import _manifest
        current = _manifest(root, head, ops)["projections"]
        return Batch(envelope, tuple((name, None) for name in body["cases"] if name in current))

    # Captures may recreate an absent payload without the writer lock. Freeze
    # them too, in the established guard-before-writer order, so the receipt
    # describes the missing set at publication, not an earlier observation.
    with collection_guard(root, exclusive=True, ops=ops):
        published = submit(root, operation, request, build, ops=ops, wait=wait)
    if published.replayed:
        from .publication import _transaction_name
        from ledgislate.domain.records import decode_envelope
        pointer = published.pointer
        data = read_regular(root.path / "transactions" / _transaction_name(
            pointer.sequence, pointer.operation), ops=ops)
        result = next(receipts((decode_envelope(data, pointer.transaction),)))
    return {"replayed": published.replayed, "generation": str(published.pointer.generation),
            "sequence": published.pointer.sequence, "receipt": result}
