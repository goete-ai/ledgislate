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

import json
import os

from ledgislate.domain.errors import InvalidRequest, LedgislateError
from ledgislate.domain.identity import (digest_bytes, parse_canonical, parse_digest, parse_id,
                                        parse_recorded)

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
        self.history_start = None

    def problem(self, kind: str, subject: str, name: str, detail: str) -> None:
        row = {"kind": kind, "subject": subject, "name": name, "detail": detail}
        if row not in self.problems:
            self.problems.append(row)

    def count(self, key: str, amount: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + amount


def verify(root: StateRoot, *, payloads: bool = False, recent: int | None = None,
           progress=None, ops: FileOps = _OS) -> dict:
    """Check the whole state root; see the module docstring for what is covered.

    `recent` (32.04) limits the projection and case checks, the costly part, to
    the head generation and that many generations before it; the transaction
    chain, records and evidence are still checked whole, and the report says
    the check is partial. `progress`, when given, is called with one dict per
    step, `{"phase", "generation", "bytes"}`, and changes nothing else.
    """
    from .inspection_index import Indexes
    with Indexes(root.path if isinstance(root, StateRoot) else None) as indexes:
        return _verify(root, payloads=payloads, recent=recent, progress=progress,
                       ops=ops, indexes=indexes)


def _verify(root, *, payloads, recent, progress, ops, indexes):
    if not isinstance(root, StateRoot):
        raise InvalidRequest("integrity checking requires an admitted state root")
    if type(payloads) is not bool:
        raise InvalidRequest("payloads is a boolean")
    if recent is not None and (type(recent) is not int or recent < 0):
        raise InvalidRequest("recent is a nonnegative number of generations")

    def step(phase, generation=None, size=None):
        if progress is not None:
            progress({"phase": phase, "generation": generation, "bytes": size})

    report = _Report()
    head = read_root(root, ops=ops)
    result = {"schema": 1, "generation": None if head is None else str(head.generation),
              "sequence": 0 if head is None else head.sequence,
              "pending": list(pending_intents(root))}
    if result["pending"] and writer_active(root, ops=ops):
        # A live writer's intent is not an interruption; its result is checked
        # by verifying again once it finishes (G18.1).
        result["in_flight"], result["pending"] = result["pending"], []
    history = _History(root, head, report, ops, indexes)
    from .losses import summary
    accepted = summary(history.envelopes())
    step("generations", len(history))
    _records(history, report, accepted["references"])
    step("records", len(history))
    from .repair import acknowledged_losses
    acknowledged = acknowledged_losses(history.envelopes(), into=indexes.index())
    acknowledged.update(accepted["projections"])
    first = 0 if recent is None else max(0, len(history) - 1 - recent)
    cases = _Cases(len(history) - first, indexes)
    _projections(root, history.manifests(first), report, ops, acknowledged, cases,
                 progress=lambda phase, generation, size: step(phase, generation, size),
                 indexes=indexes, missing_only=accepted["projections"])
    captures = _capture_records(root, report, ops, indexes)
    for capture in sorted(accepted["captures"]):
        if capture not in captures:
            report.problem("missing", "capture", capture,
                           "retained by a loss acknowledgement receipt")
    tombstoned = _tombstones(root, report, ops, indexes)
    _derivations(root, captures, report, ops, indexes)
    step("captures")
    cases.report(history.last, captures, report, progress=lambda phase, _: step(phase))
    from .portable import import_provenance
    provenance = import_provenance(history.envelopes(), absent=indexes.index())
    provenance["absent_payloads"].update(dict.fromkeys(accepted["payloads"],
                                                     "acknowledged_loss"))
    _imports(root, history.last, provenance, report)
    deleted, awaiting = _evidence(root, history.envelopes(), captures, tombstoned, payloads,
                                  report, ops, provenance["absent_payloads"], indexes=indexes,
                                  acknowledged_payloads=accepted["payloads"])
    step("evidence")
    if payloads:
        _all_payloads(root, report, ops, indexes)
        step("payloads")
    whole = len(history) == result["sequence"] - (report.history_start.sequence - 1
                                                  if report.history_start else 0)
    complete = payloads and whole and first == 0
    result.update(
        ok=not report.problems and not result["pending"],
        scope={"history": ("acknowledged suffix" if report.history_start else "complete")
               if whole else "partial",
               "projections_checked": "every generation" if first == 0 else
               f"the head and {len(history) - 1 - first} earlier generation(s)",
               "payloads": "all retained representations read" if payloads
               else "presence only", "complete": complete, **report.counts},
        problems=report.problems, acknowledged_losses=report.losses,
        loss_acknowledgements=accepted["receipts"],
        verifiable_history_start=report.history_start.encoded() if report.history_start else None,
        lock_recreations=_lock_recreations(root, ops),
        declared_absent=dict(sorted(report.absent.items())),
        deleted_by_policy=sorted(deleted),
        awaiting_reclamation=sorted(awaiting), note=NOTE)
    if not complete:
        result["partial"] = (
            PARTIAL if not payloads else "the generation history is incomplete" if not whole
            else f"projections and cases were checked for the head and {recent} earlier "
                 "generation(s) only (--recent)")
    return result


def _lock_recreations(root, ops) -> list[dict]:
    """Lost lock files that `recover` recreated (32.02): listed, not problems."""
    from .recovery import lock_recreations
    try:
        return lock_recreations(root, ops=ops)
    except LedgislateError:
        return []


# --- generations, transactions and manifests -----------------------------------

class _History:
    """The generation chain, checked once and then read again, oldest first, per pass.

    Root pointers go into the bounded inspection index (32.04), rather than
    a Python list. Each pass reads envelopes and manifests again and verifies
    them against their digests. The head manifest is the per-case directory.
    """

    def __init__(self, root, head, report, ops, indexes):
        self.root, self.ops, self.pointers, self.last = root, ops, indexes.index(), None
        if head is not None:
            for pointer, _, manifest in _walk(root, head, report, ops):
                self.pointers[str(pointer.sequence)] = pointer.encoded()
                self.last = self.last or manifest  # The head's manifest.

    def __len__(self) -> int:
        return len(self.pointers)

    def __iter__(self):
        from ledgislate.domain.errors import IntegrityFailure
        from ledgislate.domain.records import decode_envelope
        from .publication import _transaction_name
        for pointer in self._pointers():
            name = _transaction_name(pointer.sequence, pointer.operation)
            data = read_regular(self.root.path / "transactions" / name, ops=self.ops)
            if digest_bytes(data) != pointer.transaction:
                raise IntegrityFailure(f"transaction {name} changed while it was checked")
            yield decode_envelope(data), _manifest(self.root, pointer, self.ops)

    def envelopes(self):
        return (envelope for envelope, _ in self)

    def manifests(self, first: int = 0):
        """Manifests from generation index `first` on; earlier ones are not read."""
        for index, pointer in enumerate(self._pointers()):
            if index >= first:
                yield _manifest(self.root, pointer, self.ops)

    def _pointers(self):
        from .publication import _pointer
        for _, value in self.pointers.items(reverse=True):
            yield _pointer(value)


def _walk(root, head, report, ops):
    """`(pointer, envelope, manifest)` from the head back, one at a time (31.05).

    A broken binding is reported and ends the walk; so does reaching the first
    generation, after which a history that ends early is reported too.
    """
    from ledgislate.domain.records import decode_envelope
    from .publication import RootPointer, _transaction_name
    pointer, following, walked, last, boundary = head, None, 0, None, None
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
        from .losses import history_start
        try:
            declared = history_start(envelope)
        except (LedgislateError, KeyError, TypeError, ValueError) as error:
            report.problem("corrupt", "transaction", name,
                           f"invalid loss acknowledgement: {error}")
            break
        if declared is not None and boundary is None:
            boundary = declared
        yield pointer, envelope, manifest
        walked, last = walked + 1, envelope
        report.count("generations")
        following = envelope
        if boundary is not None and pointer.sequence == boundary.sequence:
            if pointer != boundary:
                report.problem("corrupt", "manifest", f"{pointer.generation}.json",
                               "acknowledged history boundary differs from the chain")
            else:
                report.history_start = boundary
            break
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
    if last is not None and last.previous_generation is None and last.sequence != 1:
        report.problem("corrupt", "transaction", str(last.operation),
                       "the first generation is not sequence 1")
    expected = head.sequence - (report.history_start.sequence - 1 if report.history_start else 0)
    if walked != expected and not report.problems:
        report.problem("missing", "transaction", "history",
                       "history ends before the first generation")


def _records(history, report, acknowledged=()) -> None:
    """Record identities, references and qualification records against manifests."""
    known = history.pointers.owner.index()
    previous_policies: set = set()
    for envelope, manifest in history:
        label = f"{envelope.sequence}:{envelope.operation}"
        policies = set(manifest["policies"])
        if not previous_policies <= policies:
            report.problem("corrupt", "policy", label,
                           "a generation dropped an earlier policy revision")
        previous_policies = policies
        local = {}
        for record in envelope.records:
            key = json.dumps([record.kind, record.id])
            report.count("records")
            if key in known or key in local:
                report.problem("corrupt", "record", f"{record.kind} {record.id}",
                               "record identity repeats an earlier record")
            local[key] = str(record.digest)
        for record in envelope.records:
            for reference in record.references:
                report.count("references")
                if reference.kind == "object":
                    continue
                key = json.dumps([reference.kind, reference.id])
                target = local.get(key, known.get(key))
                if target is None:
                    if (reference.kind, reference.id, str(reference.digest)) not in acknowledged:
                        report.problem("missing", "reference", f"{reference.kind} {reference.id}",
                                       f"dangling reference from {record.kind} {record.id}")
                elif target != str(reference.digest):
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

def _projections(root, manifests, report, ops, acknowledged, cases, progress=None,
                 indexes=None, missing_only=()):
    """Every projection any generation names, read once; returns their digests.

    A projection a recorded repair decision accepted as lost (17.02) is listed
    as an acknowledged loss, not as an open problem. Each readable projection
    is handed to `cases` and then dropped, so the check holds one projection
    at a time, never every version (31.05).
    """
    seen = indexes.index()
    acknowledged = acknowledged or {}
    from . import case_entries
    # Shared, so versions share their history, but bounded (31.05).
    history = case_entries.Files(root, ops=ops, budget=HISTORY_BUDGET, indexes=indexes)
    from .format import ENTRIES, storage_version
    # Schema-2 records exist only at their storage format; below it they are unknown.
    entries_admitted = storage_version(root, ops=ops) >= ENTRIES

    def read(name, text, quiet=False):
        """The projection's schema-1 value, or None with its problem reported."""
        problem = (lambda *row: None) if quiet else report.problem
        digest = parse_digest(text)
        path = root.path / "projections" / f"{digest.hex}.json"
        try:
            if not _exists(path, ops):
                problem("missing", "projection", name, f"{text} does not exist")
                return None
            data = read_regular(path, ops=ops)
        except LedgislateError as error:
            problem("unreadable", "projection", name, error.message)
            return None
        counted["bytes"] += len(data)
        if digest_bytes(data) != digest:
            problem("corrupt", "projection", name, f"{text} differs from its digest")
            return None
        try:
            # The bytes match the digest a writer recorded for canonical bytes, so
            # they need no canonical re-encoding to compare (32.04).
            value = parse_recorded(data)
        except LedgislateError as error:
            problem("corrupt", "projection", name, error.message)
            return None
        del data  # Only the parsed value is needed from here.
        if (type(value) is dict and value.get("schema") == case_entries.SCHEMA
                and entries_admitted):
            return _entries_value(history, name, text, value, report, quiet)
        if type(value) is not dict or value.get("schema") != 1:
            problem("unknown_schema", "projection", name,
                    f"{text} has schema {value.get('schema') if type(value) is dict else None!r}"
                    "; it is not interpreted")
            return None
        return value

    cases.reread = lambda name, text: read(name, text, quiet=True)
    counted = {"bytes": 0}
    policies = indexes.index()  # Every revision any generation keeps, in order.
    for index, manifest in enumerate(manifests):
        policies.update(dict.fromkeys(manifest["policies"]))
        for name, text in sorted(manifest["projections"].items()):
            if text not in seen:
                seen.add(text)
                report.count("projections")
                if text in acknowledged and (text not in missing_only or not _exists(
                        root.path / "projections" / f"{parse_digest(text).hex}.json", ops)):
                    report.losses.append({"case": acknowledged[text], "projection": text})
                    cases.skip(text)
                else:
                    value = read(name, text)
                    if value is None:
                        cases.skip(text)
                    else:
                        cases.first(name, text, value)
                        del value  # Released before the next projection is read.
            cases.at(index, manifest, name, text)
        if progress is not None:
            progress("projections", manifest["sequence"], counted["bytes"])
    for text in policies:
        report.count("policies")
        digest = parse_digest(text)
        path = root.path / "policy" / f"{digest.hex}.json"
        if not _exists(path, ops):
            report.problem("missing", "policy", text, "policy revision does not exist")
        elif digest_bytes(read_regular(path, ops=ops)) != digest:
            report.problem("corrupt", "policy", text, "content differs from its digest")
    return seen


# Decoded history files kept while checking a schema-2 root (31.05).
HISTORY_BUDGET = 16 << 20


def _entries_value(history, name, text, record, report, quiet=False):
    """A schema-2 record's schema-1 value, once everything it reaches verifies (31.07).

    Its history files are checked, and the locations and derivations it keeps
    must be the ones the whole case gives. A problem is reported against the
    case's projection, so `rebuild` treats it as that projection's loss.
    """
    from . import case_entries
    before = len(history.distinct)  # Files reread after eviction count once (31.05).
    value, problems = case_entries.check(history, record)
    if quiet:  # Read again for a case's checks; counted and reported the first time.
        return value
    report.count("history_files", len(history.distinct) - before)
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


class _Cases:
    """Case checks fed one projection at a time, in generation order (31.05, 32.04).

    Each projection is decoded once, when first read, for its marks (revision,
    gate epochs and selection revisions, policy refresh receipts), then
    released. Per case only the marks of its latest version are kept, and per
    projection only whether it could not be read or decoded, so memory is one
    decoded projection plus a per-case summary, whatever the generation
    count. The head generation's cases are decoded again, one at a time, for
    their bindings. Problems are reported in the order checking every decoded
    version after the evidence would report them.
    """

    def __init__(self, generations: int, indexes):
        self.last = generations - 1
        self.current: dict[str, tuple] = {}  # case -> (projection, marks) of its latest version
        self.failed = indexes.index()  # projections unread, lost or undecodable
        self.fresh: tuple | None = None  # (projection, marks) just decoded
        self.deferred: list[tuple] = []
        self.reread = None

    def first(self, name, text, value) -> None:
        case = self._decode(name, value)
        if case is None:
            self.failed.add(text)
        else:
            self.fresh = (text, _marks(case))

    def skip(self, text) -> None:
        self.failed.add(text)

    def _decode(self, name, value):
        from .cases import _decode_cases
        try:
            return _decode_cases(((name, value),)).cases[0]
        except (LedgislateError, KeyError, TypeError, ValueError, RecursionError) as error:
            self.deferred.append(("corrupt", "projection", name,
                                  f"does not decode: {getattr(error, 'message', error)}"))
            return None

    def _marks_of(self, name, text):
        """The marks of `text` for case `name`, or None when it does not decode."""
        if text in self.failed:
            return None
        if self.current.get(name, (None,))[0] == text:
            return self.current[name][1]
        if self.fresh is not None and self.fresh[0] == text:
            marks, self.fresh = self.fresh[1], None
            return marks
        value = self.reread(name, text)  # A version seen earlier came back.
        case = None if value is None else self._decode(name, value)
        if case is None:
            self.failed.add(text)
            return None
        return _marks(case)

    def at(self, index, manifest, name, text) -> None:
        marks = self._marks_of(name, text)
        if marks is None:
            return
        before = self.current.get(name, (None, None))[1]
        if before is not None:
            generation = manifest["generation"]
            if marks[0] < before[0]:
                self.deferred.append(("corrupt", "case", name,
                                      f"revision decreased from {before[0]} to {marks[0]} at "
                                      f"generation {generation}"))
            for gate, (epoch, selection) in marks[1].items():
                if gate not in before[1]:
                    continue
                if epoch < before[1][gate][0]:
                    self.deferred.append(("corrupt", "case", f"{name} {gate}",
                                          f"epoch decreased from {before[1][gate][0]} to "
                                          f"{epoch} at generation {generation}"))
                if selection < before[1][gate][1]:
                    self.deferred.append(("corrupt", "case", f"{name} {gate}",
                                          "selection revision decreased at generation "
                                          f"{generation}"))
            if marks[2][:len(before[2])] != before[2]:
                self.deferred.append(("corrupt", "policy", name,
                                      "earlier policy refresh receipts changed or disappeared "
                                      f"at generation {generation}"))
        self.current[name] = (text, marks)

    def report(self, last, captures, report, progress=None) -> None:
        for row in self.deferred:
            report.problem(*row)
        if last is None:
            return
        for name, text in sorted(last["projections"].items()):
            if text in self.failed:
                continue
            value = self.reread(name, text)  # One decoded case at a time (32.04).
            case = None if value is None else self._decode(name, value)
            if case is None:
                del value, case
                continue
            report.count("cases")
            _bindings(name, case, captures, report)
            if progress is not None:
                progress("cases", None)
            # Release this case before reading/decoding the next. Otherwise
            # assignment keeps the previous large value and case alive while
            # constructing their replacements, doubling the live case data.
            del value, case


def _marks(case) -> tuple:
    return (case.qualification.revision,
            {g.id: (g.epoch, g.selection_revision) for g in case.qualification.gates},
            tuple((e.revision, e.previous.id, e.change.new_id)
                  for e in case.qualification.policy_events))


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

def _capture_records(root, report, ops, indexes):
    from .evidence import read_capture_metadata
    folder = root.path / "staging"
    found = indexes.index()
    if not folder.is_dir():
        return found
    for name in indexes.names(folder):
        if name.startswith(".") or not name.endswith(".json"):
            continue
        report.count("captures")
        try:
            found[name[:-5]] = read_capture_metadata(
                root, parse_id(name[:-5], "capture"), ops=ops).encoded()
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


def _side_records(root, folder, report, ops, indexes):
    """Valid append-only capture annotations (tombstones, derivations) by capture."""
    path = root.path / folder
    found = indexes.index()
    if not path.is_dir():
        return found
    for name in indexes.names(path):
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


def _tombstones(root, report, ops, indexes):
    """Captures deleted under a named policy; a malformed tombstone deletes nothing."""
    valid = indexes.index()
    for capture, value in _side_records(root, "tombstones", report, ops, indexes).items():
        if set(value) != {"schema", "policy"} or not isinstance(value["policy"], str) or (
                not value["policy"].strip()):
            report.problem("corrupt", "tombstone", capture,
                           "a tombstone names exactly the deleting policy")
            continue
        valid.add(capture)
    return valid


def _derivations(root, captures, report, ops, indexes) -> None:
    for capture, value in _side_records(root, "derivations", report, ops, indexes).items():
        original = value.get("original")
        if capture not in captures:
            report.problem("missing", "capture", capture,
                           "a derivation record names no retained derivative capture")
        if not isinstance(original, str) or original not in captures:
            report.problem("missing", "capture", str(original),
                           f"derivative {capture} names no retained original capture record")


def _imports(root, last, provenance, report) -> None:
    """Import markers (read-only enforcement) agree with recorded import receipts (17.03)."""
    from .cases import imported_cases
    markers = imported_cases(root)
    current = set(last["projections"]) if last else set()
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
              declared_absent=None, *, indexes, acknowledged_payloads=None):
    """Objects every live capture and record needs; deleted ones are not missing.

    A payload an import declared absent (a metadata-only or partial export,
    17.03) is reported under `declared_absent`, not as a missing object.
    """
    declared_absent = declared_absent or {}
    acknowledged_payloads = acknowledged_payloads or {}
    from ledgislate.domain.errors import IntegrityFailure
    from .representations import read_object, representation, verify_object
    holders = indexes.index()  # Object -> whether all its storing captures are tombstoned.
    for capture, record in captures.items():
        digest = record["object"]
        holders[digest] = holders.get(digest, True) and capture in tombstoned
    deleted, awaiting = set(), set()

    def check(digest, subject, name):
        where = representation(root, digest, ops=ops)
        needs = f"needed by {subject} {name}"
        accepted = (str(digest) not in acknowledged_payloads
                    or needs in acknowledged_payloads[str(digest)])
        if where is None and str(digest) in declared_absent and accepted:
            report.absent[str(digest)] = declared_absent[str(digest)]
            return None
        if where is None:
            report.problem("missing", "object", str(digest), needs)
            return None
        if not payloads:
            return where
        try:
            verify_object(root, digest, ops=ops)  # Streamed (27.04).
        except IntegrityFailure as error:
            report.problem("corrupt", "object", str(digest), error.message)
            return None
        return where

    for capture, record in captures.items():
        digest = parse_digest(record["object"])
        if capture in tombstoned:
            if representation(root, digest, ops=ops) is None:
                deleted.add(capture)
            else:
                awaiting.add(capture)
            continue
        report.count("objects_checked")
        where = check(digest, "capture", capture)
        if where is None:
            continue
        if record["kind"] != "directory":
            if payloads and verify_object(root, digest, ops=ops) != record["size"]:
                report.problem("corrupt", "capture", capture,
                               "recorded size differs from its object's bytes")
            continue
        try:
            manifest = parse_canonical(read_object(root, digest, ops=ops))
            entries = manifest["entries"]
        except (LedgislateError, KeyError, TypeError) as error:
            report.problem("corrupt", "manifest", capture,
                           f"directory manifest does not parse: {getattr(error, 'message', error)}")
            continue
        report.count("directory_manifests")
        if type(entries) is list and all(type(e) is list and len(e) == 5 for e in entries) and (
                sum(e[4] for e in entries if e[1] == "file" and type(e[4]) is int)
                != record["size"]):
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
    for envelope in envelopes:
        for record in envelope.records:
            for reference in record.references:
                if reference.kind != "object":
                    continue
                if holders.get(str(reference.digest), False) and representation(
                        root, reference.digest, ops=ops) is None:
                    continue
                check(reference.digest, "record", f"{record.kind} {record.id}")
    return deleted, awaiting


def _all_payloads(root, report, ops, indexes) -> None:
    """Read every retained representation, referenced or not."""
    from ledgislate.domain.errors import IntegrityFailure
    from .representations import _locator, _verify_member, verify_object
    loose = root.path / "objects" / "sha256"
    if loose.is_dir():
        for name in indexes.names(loose):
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
        for name in indexes.names(packed):
            if name.startswith(".tmp-") or not name.endswith(".json"):
                continue
            report.count("payloads_read")
            digest = parse_digest("sha256:" + name[:-5])
            try:  # The packed member itself, even when a loose copy also exists.
                _verify_member(root, digest, _locator(root, digest, ops), ops)
            except (IntegrityFailure, LedgislateError) as error:
                report.problem("corrupt", "object", str(digest), error.message)


__all__ = ["verify"]
