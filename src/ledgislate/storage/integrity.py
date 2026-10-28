"""Full structural and payload integrity checking (17.01).

`verify` reads a state root without locking, writing or repairing anything
and reports, with an explicit scope, everything that does not hold:

- **Generation chain.** Every transaction from the head back to the first is
  present, matches its digest and names its predecessor; every generation
  manifest agrees with its transaction, names its predecessor and keeps every
  earlier policy revision.
- **Record references.** Record identities never repeat; every non-object
  reference resolves to an earlier or same-transaction record with the same
  digest; every `qualification` record's projection is the one its
  generation's manifest names.
- **Projections and policy revisions.** Every projection any generation names
  (not only the current ones) and every retained policy revision exists and
  matches its digest. A projection with an unknown schema is reported as
  such, never decoded by guesswork.
- **Cases.** Each case decodes. A captured policy snapshot agrees with the
  case's `policy_id`; a selected result exists, belongs to its gate and is
  of the gate's current epoch; no result is from a future epoch; evidence rows
  bind recorded results; owned evidence names retained capture records.
  Across generations, gate epochs, selection revisions and case revisions
  never decrease.
- **Evidence.** Every capture record parses. Directory manifests parse and
  their members are present. An object whose every storing capture carries a
  retention tombstone is `deleted_by_policy`, never a missing object; a
  missing object any live capture or record needs is a problem.
- **Payloads (optional).** With `payloads=True` every retained representation
  is read: each loose object must match its digest and each packed member must
  decompress to its recorded bytes. Without it, objects are checked for
  presence only, and the report says the check is partial.

A successful check is structural and storage evidence only. It is never test
execution evidence and never makes a gate ready.
"""

from __future__ import annotations

import os

from ledgislate.domain.errors import InvalidRequest, LedgislateError
from ledgislate.domain.identity import digest_bytes, parse_canonical, parse_digest, parse_id

from .files import FileOps, StateRoot, _OS, read_regular, writer_active, entries
from .publication import _exists, _manifest, _object_path, pending_intents, read_root

PARTIAL = ("structural check with object presence only; payload bytes were not read, so "
           "this does not establish evidence integrity (use --payloads)")
NOTE = ("an integrity check is storage evidence only: it is not test execution evidence and "
        "never makes a gate ready")


class _Report:
    def __init__(self):
        self.problems: list[dict] = []
        self.counts: dict[str, int] = {}
        self.losses: list[dict] = []
        self.absent: dict[str, str] = {}

    def problem(self, kind: str, subject: str, name: str, detail: str) -> None:
        row = {"kind": kind, "subject": subject, "name": name, "detail": detail}
        if row not in self.problems:
            self.problems.append(row)

    def count(self, key: str, amount: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + amount


def verify(root: StateRoot, *, payloads: bool = False, ops: FileOps = _OS) -> dict:
    """Check the whole state root; see the module docstring for what is covered."""
    if not isinstance(root, StateRoot):
        raise InvalidRequest("integrity checking requires an admitted state root")
    if type(payloads) is not bool:
        raise InvalidRequest("payloads is a boolean")
    report = _Report()
    head = read_root(root, ops=ops)
    result = {"schema": 1, "generation": None if head is None else str(head.generation),
              "sequence": 0 if head is None else head.sequence,
              "pending": list(pending_intents(root))}
    if result["pending"] and writer_active(root, ops=ops):
        # A live writer's intent is not an interruption; its result is checked
        # by verifying again once it finishes (G18.1).
        result["in_flight"], result["pending"] = result["pending"], []
    envelopes, manifests = (), ()
    if head is not None:
        envelopes, manifests = _generations(root, head, report, ops)
    _records(envelopes, manifests, report)
    from .repair import acknowledged_losses
    acknowledged = acknowledged_losses(envelopes)
    projections = _projections(root, manifests, report, ops, acknowledged)
    captures = _capture_records(root, report, ops)
    tombstoned = _tombstones(root, report, ops)
    _derivations(root, captures, report, ops)
    _cases(projections, manifests, captures, report)
    from .portable import import_provenance
    provenance = import_provenance(envelopes)
    _imports(root, manifests, provenance, report)
    deleted, awaiting = _evidence(root, envelopes, captures, tombstoned, payloads, report, ops,
                                  provenance["absent_payloads"])
    if payloads:
        _all_payloads(root, report, ops)
    complete = payloads and len(envelopes) == result["sequence"]
    result.update(
        ok=not report.problems and not result["pending"],
        scope={"history": "complete" if len(envelopes) == result["sequence"] else "partial",
               "payloads": "all retained representations read" if payloads
               else "presence only", "complete": complete, **report.counts},
        problems=report.problems, acknowledged_losses=report.losses,
        declared_absent=dict(sorted(report.absent.items())),
        deleted_by_policy=sorted(deleted),
        awaiting_reclamation=sorted(awaiting), note=NOTE)
    if not complete:
        result["partial"] = PARTIAL if not payloads else "the generation history is incomplete"
    return result


# --- generations, transactions and manifests -----------------------------------

def _generations(root, head, report, ops):
    """Every envelope and manifest, oldest first, with their bindings checked."""
    from ledgislate.domain.records import decode_envelope
    from .publication import RootPointer, _transaction_name
    envelopes, manifests = [], []
    pointer, following = head, None
    while pointer is not None:
        name = _transaction_name(pointer.sequence, pointer.operation)
        path = root.path / "transactions" / name
        try:
            data = read_regular(path, ops=ops) if _exists(path, ops) else None
            if data is None:
                report.problem("missing", "transaction", name, "file does not exist")
                break
            if digest_bytes(data) != pointer.transaction:
                report.problem("corrupt", "transaction", name, "content differs from its digest")
                break
            envelope = decode_envelope(data)
        except LedgislateError as error:
            report.problem(_kind(data, 1), "transaction", name, error.message)
            break
        if (envelope.sequence, envelope.operation, envelope.generation) != (
                pointer.sequence, pointer.operation, pointer.generation):
            report.problem("corrupt", "transaction", name, "disagrees with its generation")
            break
        if following is not None and (following.previous_transaction != pointer.transaction
                                      or following.previous_generation != pointer.generation):
            report.problem("corrupt", "transaction", name,
                           "does not precede the transaction that names it")
            break
        try:
            manifest = _manifest(root, pointer, ops)
        except LedgislateError as error:
            raw = root.path / "generations" / f"{pointer.generation}.json"
            report.problem(_kind(read_regular(raw, ops=ops) if _exists(raw, ops) else None, 1),
                           "manifest", raw.name, error.message)
            break
        if manifest["previous"] != (None if envelope.previous_generation is None
                                    else str(envelope.previous_generation)):
            report.problem("corrupt", "manifest", f"{pointer.generation}.json",
                           "names a different previous generation than its transaction")
        envelopes.append(envelope)
        manifests.append(manifest)
        report.count("generations")
        following = envelope
        if envelope.previous_generation is None:
            break
        previous = root.path / "generations" / f"{envelope.previous_generation}.json"
        try:
            raw = read_regular(previous, ops=ops)
            value = parse_canonical(raw)
            pointer = RootPointer(envelope.previous_generation, envelope.sequence - 1,
                                  parse_id(value["operation"], "operation"),
                                  envelope.previous_transaction, digest_bytes(raw))
        except (LedgislateError, KeyError, TypeError) as error:
            report.problem("missing" if not _exists(previous, ops) else "corrupt", "manifest",
                           previous.name, getattr(error, "message", str(error)))
            break
    if envelopes and envelopes[-1].previous_generation is None and envelopes[-1].sequence != 1:
        report.problem("corrupt", "transaction", str(envelopes[-1].operation),
                       "the first generation is not sequence 1")
    if len(envelopes) != head.sequence and not report.problems:
        report.problem("missing", "transaction", "history",
                       "history ends before the first generation")
    return tuple(reversed(envelopes)), tuple(reversed(manifests))


def _records(envelopes, manifests, report) -> None:
    """Record identities, references and qualification records against manifests."""
    known: dict[tuple[str, str], object] = {}
    previous_policies: set = set()
    for envelope, manifest in zip(envelopes, manifests):
        label = f"{envelope.sequence}:{envelope.operation}"
        policies = set(manifest["policies"])
        if not previous_policies <= policies:
            report.problem("corrupt", "policy", label,
                           "a generation dropped an earlier policy revision")
        previous_policies = policies
        local = {}
        for record in envelope.records:
            key = (record.kind, record.id)
            report.count("records")
            if key in known or key in local:
                report.problem("corrupt", "record", f"{record.kind} {record.id}",
                               "record identity repeats an earlier record")
            local[key] = record.digest
        for record in envelope.records:
            for reference in record.references:
                report.count("references")
                if reference.kind == "object":
                    continue
                target = local.get((reference.kind, reference.id),
                                   known.get((reference.kind, reference.id)))
                if target is None:
                    report.problem("missing", "reference", f"{reference.kind} {reference.id}",
                                   f"dangling reference from {record.kind} {record.id}")
                elif target != reference.digest:
                    report.problem("corrupt", "reference", f"{reference.kind} {reference.id}",
                                   "reference digest differs from its record")
            if record.kind == "qualification":
                body = record.fields
                named = manifest["projections"].get(body.get("case")) if isinstance(
                    body, dict) else None
                if named is None or named != body.get("projection"):
                    report.problem("corrupt", "record", f"qualification {record.id}",
                                   "its projection is not the one its generation names")
        known.update(local)


# --- projections and cases -------------------------------------------------------

def _projections(root, manifests, report, ops, acknowledged=None) -> dict[str, object]:
    """Every projection any generation names, read once: digest -> value or None.

    A projection a recorded repair decision accepted as lost (17.02) is listed
    as an acknowledged loss, not as an open problem.
    """
    values: dict[str, object] = {}
    acknowledged = acknowledged or {}
    from . import case_entries
    history = case_entries.Files(root, ops=ops)  # Shared: versions share their history.
    from .format import ENTRIES, storage_version
    # Schema-2 records exist only at their storage format; below it they are unknown.
    entries_admitted = storage_version(root, ops=ops) >= ENTRIES
    for manifest in manifests:
        for name, text in manifest["projections"].items():
            if text in values:
                continue
            values[text] = None
            report.count("projections")
            if text in acknowledged:
                report.losses.append({"case": acknowledged[text], "projection": text})
                continue
            digest = parse_digest(text)
            path = root.path / "projections" / f"{digest.hex}.json"
            try:
                if not _exists(path, ops):
                    report.problem("missing", "projection", name, f"{text} does not exist")
                    continue
                data = read_regular(path, ops=ops)
            except LedgislateError as error:
                report.problem("unreadable", "projection", name, error.message)
                continue
            if digest_bytes(data) != digest:
                report.problem("corrupt", "projection", name, f"{text} differs from its digest")
                continue
            try:
                value = parse_canonical(data)
            except LedgislateError as error:
                report.problem("corrupt", "projection", name, error.message)
                continue
            if (type(value) is dict and value.get("schema") == case_entries.SCHEMA
                    and entries_admitted):
                value = _entries_value(history, name, text, value, report)
                if value is None:
                    continue
            elif type(value) is not dict or value.get("schema") != 1:
                report.problem("unknown_schema", "projection", name,
                               f"{text} has schema {value.get('schema') if type(value) is dict else None!r}"
                               "; it is not interpreted")
                continue
            values[text] = (name, value)
    for manifest in manifests:
        for text in manifest["policies"]:
            if f"policy:{text}" in values:
                continue
            values[f"policy:{text}"] = None
            report.count("policies")
            digest = parse_digest(text)
            path = root.path / "policy" / f"{digest.hex}.json"
            if not _exists(path, ops):
                report.problem("missing", "policy", text, "policy revision does not exist")
            elif digest_bytes(read_regular(path, ops=ops)) != digest:
                report.problem("corrupt", "policy", text, "content differs from its digest")
    return values


def _entries_value(history, name, text, record, report):
    """A schema-2 record's schema-1 value, once everything it reaches verifies (31.07).

    Its history files are checked, and the locations and derivations it keeps
    must be the ones the whole case gives. A problem is reported against the
    case's projection, so `rebuild` treats it as that projection's loss.
    """
    from . import case_entries
    before = history.reads
    value, problems = case_entries.check(history, record)
    report.count("history_files", history.reads - before)
    for kind, detail in problems:
        report.problem(kind, "projection", name, f"{text}: {detail}")
    if value is None:
        return None
    from ledgislate.domain.current import current_rows, summary
    try:
        from .cases import _decode_cases
        case = _decode_cases(((name, value),)).cases[0]
    except (LedgislateError, KeyError, TypeError, ValueError, RecursionError):
        return value  # Reported as undecodable by the case checks.
    located = {key: [row[0] for row in rows]
               for key, rows in (record.get("current") or {}).items()}
    expected = {key: list(rows) for key, rows in current_rows(case).items()}
    if "current" in record and located != expected:
        report.problem("corrupt", "projection", name,
                       f"{text}: its located rows are not the case's current rows")
    if "derived" in record and record["derived"] != summary(case):
        report.problem("corrupt", "projection", name,
                       f"{text}: its kept derivations are not the case's")
    return value


def _decode(name, value, report, decoded):
    from .cases import _decode_cases
    key = id(value)
    if key not in decoded:
        try:
            decoded[key] = _decode_cases(((name, value),)).cases[0]
        except (LedgislateError, KeyError, TypeError, ValueError, RecursionError) as error:
            report.problem("corrupt", "projection", name,
                           f"does not decode: {getattr(error, 'message', error)}")
            decoded[key] = None
    return decoded[key]


def _cases(projections, manifests, captures, report) -> None:
    decoded: dict = {}
    history: dict[str, tuple] = {}
    for manifest in manifests:
        for name, text in sorted(manifest["projections"].items()):
            entry = projections.get(text)
            if entry is None:
                continue
            case = _decode(name, entry[1], report, decoded)
            if case is None:
                continue
            marks = (case.qualification.revision,
                     {g.id: (g.epoch, g.selection_revision) for g in case.qualification.gates},
                     tuple((e.revision, e.previous.id, e.change.new_id)
                           for e in case.qualification.policy_events))
            before = history.get(name)
            if before is not None:
                if marks[0] < before[0]:
                    report.problem("corrupt", "case", name,
                                   f"revision decreased from {before[0]} to {marks[0]} at "
                                   f"generation {manifest['generation']}")
                for gate, (epoch, selection) in marks[1].items():
                    if gate not in before[1]:
                        continue
                    if epoch < before[1][gate][0]:
                        report.problem("corrupt", "case", f"{name} {gate}",
                                       f"epoch decreased from {before[1][gate][0]} to {epoch} "
                                       f"at generation {manifest['generation']}")
                    if selection < before[1][gate][1]:
                        report.problem("corrupt", "case", f"{name} {gate}",
                                       "selection revision decreased at generation "
                                       f"{manifest['generation']}")
                if marks[2][:len(before[2])] != before[2]:
                    report.problem("corrupt", "policy", name,
                                   "earlier policy refresh receipts changed or disappeared at "
                                   f"generation {manifest['generation']}")
            history[name] = marks
    if not manifests:
        return
    for name, text in sorted(manifests[-1]["projections"].items()):
        entry = projections.get(text)
        case = None if entry is None else _decode(name, entry[1], report, decoded)
        if case is None:
            continue
        report.count("cases")
        _bindings(name, case, captures, report)


def _bindings(name, case, captures, report) -> None:
    qualification = case.qualification
    if qualification.policy is not None and qualification.policy.id != qualification.policy_id:
        report.problem("corrupt", "case", name,
                       "its captured policy snapshot is not the revision it names")
    events = qualification.policy_events
    for index, event in enumerate(events):
        if index and event.revision <= events[index - 1].revision:
            report.problem("corrupt", "policy", name,
                           f"refresh receipt {index + 1} does not follow the revision of the "
                           "receipt before it")
        if event.revision > qualification.revision:
            report.problem("corrupt", "policy", name,
                           f"refresh receipt {index + 1} is after the case's revision")
        successor = (events[index + 1].previous.id if index + 1 < len(events)
                     else None if qualification.policy is None else qualification.policy.id)
        if event.change.new_id != successor:
            report.problem("corrupt", "policy", name,
                           f"refresh revision {event.revision} does not lead to the next "
                           "captured policy revision")
    results = {r.id: r for r in qualification.results}
    gates = {g.id: g for g in qualification.gates}
    for result in qualification.results:
        gate = gates.get(result.gate_id)
        if gate is not None and result.epoch > gate.epoch:
            report.problem("corrupt", "result", f"{name} {result.id}",
                           f"result epoch {result.epoch} is after its gate's epoch {gate.epoch}")
    for gate in qualification.gates:
        if gate.selected is None:
            continue
        chosen = results.get(gate.selected)
        if chosen is None:
            report.problem("missing", "result", f"{name} {gate.id}",
                           f"selected result {gate.selected} is not recorded")
        elif chosen.gate_id != gate.id or chosen.epoch != gate.epoch:
            report.problem("corrupt", "result", f"{name} {gate.id}",
                           f"selected result {gate.selected} belongs to "
                           f"{chosen.gate_id} epoch {chosen.epoch}")
    for row in case.evidence:
        if row.result_id not in results:
            report.problem("missing", "result", f"{name} {row.result_id}",
                           "an evidence row binds an unrecorded result")
        for item in row.evidence:
            if item.capture not in captures:
                report.problem("missing", "capture", item.capture,
                               f"evidence of {name} names no retained capture record")


# --- evidence ---------------------------------------------------------------------

def _capture_records(root, report, ops) -> dict:
    from .evidence import read_capture_metadata
    folder = root.path / "staging"
    found = {}
    if not folder.is_dir():
        return found
    for name in sorted(os.listdir(folder)):
        if name.startswith(".") or not name.endswith(".json"):
            continue
        report.count("captures")
        try:
            found[name[:-5]] = read_capture_metadata(root, parse_id(name[:-5], "capture"), ops=ops)
        except LedgislateError as error:
            report.problem(_kind(read_regular(folder / name, ops=ops), 1), "capture", name[:-5],
                           error.message)
    return found


def _kind(data, schema) -> str:
    """`unknown_schema` when the bytes name another integer schema, else `corrupt`."""
    try:
        value = parse_canonical(data) if data is not None else None
    except LedgislateError:
        return "corrupt"
    found = value.get("schema") if type(value) is dict else None
    return "unknown_schema" if type(found) is int and found != schema else "corrupt"


def _side_records(root, folder, report, ops):
    """Valid append-only capture annotations (tombstones, derivations) by capture."""
    path = root.path / folder
    found = {}
    if not path.is_dir():
        return found
    for name in sorted(os.listdir(path)):
        if name.startswith(".") or not name.endswith(".json"):
            continue
        report.count(folder)
        data = read_regular(path / name, ops=ops)
        try:
            value = parse_canonical(data)
            parse_id(name[:-5], "capture")
        except LedgislateError as error:
            report.problem("corrupt", folder[:-1], name[:-5], error.message)
            continue
        if type(value) is not dict or value.get("schema") != 1:
            report.problem(_kind(data, 1), folder[:-1], name[:-5],
                           "not a schema 1 record; it is not interpreted")
            continue
        found[name[:-5]] = value
    return found


def _tombstones(root, report, ops) -> set:
    """Captures deleted under a named policy; a malformed tombstone deletes nothing."""
    valid = set()
    for capture, value in _side_records(root, "tombstones", report, ops).items():
        if set(value) != {"schema", "policy"} or not isinstance(value["policy"], str) or (
                not value["policy"].strip()):
            report.problem("corrupt", "tombstone", capture,
                           "a tombstone names exactly the deleting policy")
            continue
        valid.add(capture)
    return valid


def _derivations(root, captures, report, ops) -> None:
    for capture, value in _side_records(root, "derivations", report, ops).items():
        original = value.get("original")
        if capture not in captures:
            report.problem("missing", "capture", capture,
                           "a derivation record names no retained derivative capture")
        if not isinstance(original, str) or original not in captures:
            report.problem("missing", "capture", str(original),
                           f"derivative {capture} names no retained original capture record")


def _imports(root, manifests, provenance, report) -> None:
    """Import markers (read-only enforcement) agree with recorded import receipts (17.03)."""
    from .cases import imported_cases
    markers = imported_cases(root)
    current = set(manifests[-1]["projections"]) if manifests else set()
    for name in sorted(set(provenance["cases"]) - markers):
        report.problem("missing", "import", name,
                       "an imported case lost its import marker, so local changes would "
                       "not be refused")
    for name in sorted((markers & current) - set(provenance["cases"])):
        report.problem("corrupt", "import", name,
                       "a local case is marked imported without an import receipt")
    if provenance["cases"]:
        report.count("imported_cases", len(provenance["cases"]))


def _evidence(root, envelopes, captures, tombstoned, payloads, report, ops,
              declared_absent=None):
    """Objects every live capture and record needs; deleted ones are not missing.

    A payload an import declared absent (a metadata-only or partial export,
    17.03) is reported under `declared_absent`, not as a missing object.
    """
    declared_absent = declared_absent or {}
    from ledgislate.domain.errors import IntegrityFailure
    from .representations import read_object, representation, verify_object
    holders: dict = {}
    for capture, record in captures.items():
        holders.setdefault(record.object, set()).add(capture)
    deleted, awaiting = set(), set()

    def check(digest, subject, name):
        where = representation(root, digest, ops=ops)
        if where is None and str(digest) in declared_absent:
            report.absent[str(digest)] = declared_absent[str(digest)]
            return None
        if where is None:
            report.problem("missing", "object", str(digest), f"needed by {subject} {name}")
            return None
        if not payloads:
            return where
        try:
            verify_object(root, digest, ops=ops)  # Streamed (27.04).
        except IntegrityFailure as error:
            report.problem("corrupt", "object", str(digest), error.message)
            return None
        return where

    for capture, record in sorted(captures.items()):
        if capture in tombstoned:
            if representation(root, record.object, ops=ops) is None:
                deleted.add(capture)
            else:
                awaiting.add(capture)
            continue
        report.count("objects_checked")
        where = check(record.object, "capture", capture)
        if where is None:
            continue
        if record.kind != "directory":
            if payloads and verify_object(root, record.object, ops=ops) != record.size:
                report.problem("corrupt", "capture", capture,
                               "recorded size differs from its object's bytes")
            continue
        try:
            manifest = parse_canonical(read_object(root, record.object, ops=ops))
            entries = manifest["entries"]
        except (LedgislateError, KeyError, TypeError) as error:
            report.problem("corrupt", "manifest", capture,
                           f"directory manifest does not parse: {getattr(error, 'message', error)}")
            continue
        report.count("directory_manifests")
        if type(entries) is list and all(type(e) is list and len(e) == 5 for e in entries) and (
                sum(e[4] for e in entries if e[1] == "file" and type(e[4]) is int)
                != record.size):
            report.problem("corrupt", "capture", capture,
                           "recorded size differs from its directory manifest's files")
        for entry in entries:
            if type(entry) is not list or len(entry) != 5:
                report.problem("corrupt", "manifest", capture, "malformed directory entry")
                continue
            if entry[1] == "file":
                report.count("objects_checked")
                check(parse_digest(entry[3]), "directory", capture)
    # Objects referenced by published records: present, or deleted under a policy.
    policy_deleted = {o for o, owners in holders.items() if owners <= tombstoned}
    for envelope in envelopes:
        for record in envelope.records:
            for reference in record.references:
                if reference.kind != "object":
                    continue
                if reference.digest in policy_deleted and representation(
                        root, reference.digest, ops=ops) is None:
                    continue
                check(reference.digest, "record", f"{record.kind} {record.id}")
    return deleted, awaiting


def _all_payloads(root, report, ops) -> None:
    """Read every retained representation, referenced or not."""
    from ledgislate.domain.errors import IntegrityFailure
    from .representations import _locator, _verify_member, verify_object
    loose = root.path / "objects" / "sha256"
    if loose.is_dir():
        for name in sorted(os.listdir(loose)):
            if name.startswith("."):
                continue
            report.count("payloads_read")
            try:
                digest = parse_digest("sha256:" + name)
            except LedgislateError:
                report.problem("corrupt", "object", name, "not named by a SHA-256 digest")
                continue
            try:  # The loose copy, hashed in chunks (27.04).
                verify_object(root, digest, ops=ops)
            except IntegrityFailure:
                report.problem("corrupt", "object", str(digest),
                               "content differs from its digest")
            except LedgislateError as error:
                report.problem("unreadable", "object", str(digest), error.message)
    packed = root.path / "objects" / "packed"
    if packed.is_dir():
        for name in entries(packed):
            if not name.endswith(".json"):
                continue
            report.count("payloads_read")
            digest = parse_digest("sha256:" + name[:-5])
            try:  # The packed member itself, even when a loose copy also exists.
                _verify_member(root, digest, _locator(root, digest, ops), ops)
            except (IntegrityFailure, LedgislateError) as error:
                report.problem("corrupt", "object", str(digest), error.message)


__all__ = ["verify"]
