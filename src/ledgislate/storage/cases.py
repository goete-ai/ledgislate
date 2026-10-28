"""Persist qualification cases as per-case projections of ledger generations.

Each case is one projection keyed by its qualification ID, holding the case
state and its complete encoded qualification. Changes publish through the
ordinary generation publisher with request idempotency, so readers see a whole
case book from one generation. At storage format `ENTRIES` (31.01) the
projection is a schema-2 current record over immutable history entries
(`case_entries`); it decodes to exactly the case its schema-1 value would.
"""

from ledgislate.domain.cases import Case, CaseBook, LazyCaseBook
from ledgislate.domain.candidates import retained_git_blobs
from ledgislate.domain.codec import decode, encode
from ledgislate.domain.errors import IntegrityFailure, InvalidRequest
from ledgislate.domain.identity import (TypedID, canonical_json, digest_bytes, parse_canonical,
                                        parse_digest, parse_id, verify_bytes)
from ledgislate.domain.records import Envelope, Record, RecordRef, decode_envelope

from . import case_entries
from .files import StateRoot, _OS, read_regular
from .publication import Batch, RootPointer, _manifest, _transaction_name
from .recovery import Receipt, lookup, submit
from .snapshots import snapshot


def _encode_case(case: Case, selected_in: tuple[str, ...]) -> bytes:
    return canonical_json({"schema": 1, "id": str(case.id), "context": case.context,
                           "state": case.state, "archived": case.archived,
                           "origin": None if case.origin is None else str(case.origin),
                           "closing": [list(pair) for pair in case.closing],
                           "selected_in": list(selected_in),
                           "candidates": encode(case.candidates),
                           "tickets": encode(case.tickets),
                           "attempts": [list(row) for row in case.attempts],
                           "evidence": encode(case.evidence),
                           "decisions": encode(case.decisions),
                           "revocations": [list(row) for row in case.revocations],
                           "predicates": encode(case.predicates),
                           "action_uses": [[a, list(r)] for a, r in case.action_uses],
                           "reset_requests": [list(r) for r in case.reset_requests],
                           "preparations": encode(case.preparations),
                           "actions": encode(case.actions),
                           "executions": encode(case.executions),
                           "reports": encode(case.reports),
                           "evaluations": encode(case.evaluations),
                           "result_choices": encode(case.result_choices),
                           # 13.01; omitted when empty so earlier projections keep their bytes.
                           **({"links": encode(case.links)} if case.links else {}),
                           **({"handoffs": encode(case.handoffs)} if case.handoffs else {}),
                           # 23.02; omitted when empty for the same reason.
                           **({"adoptions": encode(case.adoptions)} if case.adoptions else {}),
                           # 26.01; omitted when empty for the same reason.
                           **({"rules": encode(case.rules)} if case.rules else {}),
                           "qualification": encode(case.qualification)})


def _execution_references(case: Case, before: Case | None) -> tuple[RecordRef, ...]:
    """Keep newly published output reachable without requiring old payloads.

    Digests inside a projection are descriptive values. Reclamation and object
    integrity inspection follow explicit envelope references, including a
    durably captured prefix whose stream is marked incomplete. Earlier terminal
    transactions already reference historical outputs. Requiring those objects
    again would make missing historical evidence prevent an unrelated reset or
    new ticket; its absence must stay an integrity observation instead.
    """
    def captures(value: Case | None) -> set[tuple[str, str]]:
        return set() if value is None else {
            (output.capture_id, output.object_id)
            for run in value.executions for output in (run.stdout, run.stderr)
            if output is not None and output.capture_id is not None and output.object_id is not None}

    # A newly attached capture still needs an available object when its bytes
    # happen to deduplicate with an earlier stream. Only unchanged historical
    # capture/object pairs may rely on their earlier publication reference.
    prior_reports = set() if before is None else {(r.capture, r.object_id) for r in before.reports}
    new_reports = {(r.capture, r.object_id) for r in case.reports} - prior_reports
    prior_candidates = set() if before is None else {c.id for c in before.candidates}
    candidate_objects = {str(digest) for candidate in case.candidates
                         if candidate.id not in prior_candidates
                         for _, digest in retained_git_blobs(candidate)}
    identities = sorted({identity for _, identity in (captures(case) - captures(before)) | new_reports}
                        | candidate_objects)
    return tuple(RecordRef("object", identity, parse_digest(identity))
                 for identity in identities)


def load_cases(root: StateRoot) -> CaseBook:
    """The cases of the current generation, decoded as they are used (30.08).

    Damage is an error, never absence, when the damaged case is used.
    """
    return load_cases_snapshot(root)[0]


def load_every_case(root: StateRoot) -> CaseBook:
    """Every case of the current generation, decoded and verified now.

    For whole-store work that must see damage at once, such as diagnosis.
    """
    book = load_cases(root)
    return CaseBook(book.cases, book.selected)


def load_cases_snapshot(root: StateRoot) -> tuple[CaseBook, str | None]:
    """Read cases and their generation from the same immutable storage snapshot.

    A second root read could name a concurrent writer's newer generation while
    these projections still describe the previous one. Return the identity of
    the view used to decode the cases instead of a separately observed head.
    Only the root pointer, its manifest and the projections it names are read
    (18.02): history and policies are verified by `verify`, not by every read.
    """
    from .publication import read_root
    pointer = read_root(root)
    if pointer is None:
        return CaseBook(), None
    try:
        manifest = _manifest(root, pointer, _OS)
    except (IntegrityFailure, InvalidRequest) as error:
        raise IntegrityFailure(f"cannot read cases: corrupt manifest {pointer.generation}: "
                               f"{error.message}") from None
    # Cases are decoded when asked for (30.08): a one-case operation reads that
    # case, and a context's current case is found through the case index.
    return (LazyCaseBook(StoredCases(root, str(pointer.generation), manifest)),
            str(pointer.generation))


class StoredCases:
    """The cases of one generation, decoded on demand (30.08).

    Every lookup reads the projections that generation's manifest names, so a
    book over it stays one coherent snapshot however late a case is loaded:
    projections are immutable and content-addressed. Each loaded case is
    verified exactly as a full load verifies it.
    """

    __slots__ = ("root", "generation", "manifest", "persist", "_names", "_cases", "_index",
                 "_records")

    def __init__(self, root: StateRoot, generation: str, manifest: dict, *,
                 persist: bool = False) -> None:
        self.root, self.generation, self.manifest = root, generation, manifest
        self.persist = persist  # Only the writer of this generation stores its index.
        self._names = frozenset(manifest["projections"])
        self._cases: dict[str, tuple[Case, tuple[str, ...]]] = {}
        self._index = None
        self._records: dict[str, dict | None] = {}

    def _record(self, name: str) -> dict | None:
        if name not in self._records:
            self._records[name] = _record(self.root, name, self.manifest["projections"][name])
        return self._records[name]

    def names(self) -> frozenset[str]:
        return self._names

    def _decoded(self, name: str) -> tuple[Case, tuple[str, ...]]:
        if name not in self._cases:
            record = self._records.get(name)
            if record is not None:  # Already read for its header: rebuild, don't reread.
                try:
                    value = case_entries.rebuild(case_entries.Files(self.root), record)
                except (IntegrityFailure, InvalidRequest) as error:
                    raise IntegrityFailure(
                        f"cannot read cases: case {name}: {error.message}") from None
                book = _decode_cases(((name, value),))
                self._cases[name] = (book.cases[0], tuple(c for c, _ in book.selected))
            else:
                self._cases[name] = _projection(self.root, name,
                                                self.manifest["projections"][name])
        return self._cases[name]

    def load(self, name: str) -> Case:
        return self._decoded(name)[0]

    def derived(self, name: str) -> dict | None:
        """What `status` derives from the whole case, kept in its schema-2
        record (31.09); None for a schema-1 projection."""
        value = self._record(name)
        return None if value is None else value.get("derived")

    def view(self, name: str) -> Case:
        """The case's current state (31.08): from a schema-2 record, a partial case
        of only the rows current state reads, decoded without its history."""
        if name in self._cases:
            return self._cases[name][0]
        value = self._record(name)
        if value is None:
            return self.load(name)
        try:
            partial = case_entries.current_value(case_entries.Files(self.root), value)
        except (IntegrityFailure, InvalidRequest) as error:
            raise IntegrityFailure(f"cannot read cases: case {name}: {error.message}") from None
        return self.load(name) if partial is None else _decode_cases(((name, partial),)).cases[0]

    def index(self):
        if self._index is None:
            from .case_index import load_index
            self._index = load_index(self.root, self.generation, self.manifest,
                                     lambda name, _: self._decoded(name), persist=self.persist)
        return self._index

    def _selected_in(self, name: str) -> tuple[str, ...]:
        """The contexts a case is selected in, from its schema-2 record's header
        without its history (31.08), or from the decoded schema-1 case."""
        if name not in self._cases:
            value = self._record(name)
            if value is not None:
                return tuple(value["selected_in"])
        return self._decoded(name)[1]

    def current(self, context: str) -> str | None:
        name = self.index().selection(context)
        if name is not None and context not in self._selected_in(name):
            # The index is derived data: its answer must match the case itself.
            raise IntegrityFailure(f"cannot read cases: the case index names {name} as the "
                                   f"current case of {context}, but its projection does not")
        return name

    def selections(self) -> tuple[tuple[str, TypedID], ...]:
        return tuple((context, parse_id(name, "qualification"))
                     for context, name in self.index().selections())

    def summaries(self, context: str | None = None) -> tuple[dict, ...]:
        return self.index().summaries(context)

    def contexts(self, context: str) -> tuple[tuple[str, bool], ...]:
        index = self.index()
        return tuple((name, index.entries[name]["archived"]) for name in index.of_context(context))


class DecodeCache:
    """Values by projection digest, bounded by bytes (31.04).

    An entry is `(signature, value)` with a size in bytes; a hit is used only
    while the file's identity still equals its signature (18.02), so a file
    changed or replaced since it was decoded is read and verified again. A new
    version of a case drops the case's earlier versions, and the least recently
    used entries are evicted one at a time until the total fits the budget; an
    entry larger than the whole budget is not kept.
    """

    def __init__(self, budget: int) -> None:
        from collections import OrderedDict
        self.budget, self.size = budget, 0
        self._entries: "OrderedDict[str, tuple]" = OrderedDict()  # key -> (name, size, entry)
        self._names: dict[str, str] = {}  # case -> key of its kept version

    def get(self, key: str):
        found = self._entries.get(key)
        if found is None:
            return None
        self._entries.move_to_end(key)
        return found[2]

    def put(self, key: str, name: str, entry: tuple, size: int) -> None:
        self._drop(self._names.get(name))
        self._drop(key)
        if size > self.budget:
            return
        self._entries[key] = (name, size, entry)
        self._names[name] = key
        self.size += size
        while self.size > self.budget:
            self._drop(next(iter(self._entries)))

    def _drop(self, key: str | None) -> None:
        found = self._entries.pop(key, None) if key is not None else None
        if found is not None:
            self.size -= found[1]
            if self._names.get(found[0]) == key:
                del self._names[found[0]]

    def clear(self) -> None:
        self._entries.clear()
        self._names.clear()
        self.size = 0

    def __len__(self) -> int:
        return len(self._entries)


# Decoded cases and schema-2 records, bounded by the canonical JSON bytes they
# stand for (31.04): a decoded schema-2 case counts its whole rebuilt value.
DECODED_BUDGET = 32 << 20
RECORDS_BUDGET = 8 << 20
_DECODED = DecodeCache(DECODED_BUDGET)


def _book(root: StateRoot, manifest: dict) -> CaseBook:
    cases, selected = [], []
    for name, text in sorted(manifest["projections"].items()):
        case, contexts = _projection(root, name, text)
        cases.append(case)
        selected += [(context, case.id) for context in contexts]
    return CaseBook(tuple(cases), tuple(selected))


def _projection(root: StateRoot, name: str, text: str) -> tuple[Case, tuple[str, ...]]:
    import os
    digest = parse_digest(text)
    path = root.path / "projections" / f"{digest.hex}.json"
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        raise IntegrityFailure(f"cannot read cases: missing projection {name}") from None
    signature = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_mode)
    cached = _DECODED.get(text)
    if cached is not None and cached[0] == signature and str(cached[1].id) == name:
        return cached[1], cached[2]
    size = info.st_size
    record = _RECORDS.get(text)
    if record is not None and record[0] == signature:
        value = record[1]  # Read already for its header (31.08); verified then.
    else:
        try:
            data = read_regular(path)
            verify_bytes(digest, data)
            value = parse_canonical(data)
        except (IntegrityFailure, InvalidRequest) as error:
            raise IntegrityFailure(f"cannot read cases: corrupt projection {name}: "
                                   f"{error.message}") from None
    if type(value) is dict and value.get("schema") == case_entries.SCHEMA:
        try:
            value = case_entries.rebuild(case_entries.Files(root), value)
        except (IntegrityFailure, InvalidRequest) as error:
            raise IntegrityFailure(f"cannot read cases: case {name}: {error.message}") from None
        size = len(canonical_json(value))  # The whole case it stands for.
    book = _decode_cases(((name, value),))
    case, contexts = book.cases[0], tuple(context for context, _ in book.selected)
    _DECODED.put(text, name, (signature, case, contexts), size)
    return case, contexts


# Schema-2 records by digest, revalidated by file identity as `_DECODED` is: one
# read serves a header lookup, the full decode and the writer's extension (31.08).
_RECORDS = DecodeCache(RECORDS_BUDGET)


def _signature(path) -> tuple | None:
    import os
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_mode)


def _record(root: StateRoot, name: str, text: str) -> dict | None:
    """The case's schema-2 record, verified, or None for a schema-1 projection."""
    digest = parse_digest(text)
    path = root.path / "projections" / f"{digest.hex}.json"
    signature = _signature(path)
    cached = _RECORDS.get(text)
    if signature is not None and cached is not None and cached[0] == signature:
        return cached[1]
    try:
        data = read_regular(path)
        verify_bytes(digest, data)
        value = parse_canonical(data)
    except FileNotFoundError:
        raise IntegrityFailure(f"cannot read cases: missing projection {name}") from None
    except (IntegrityFailure, InvalidRequest) as error:
        raise IntegrityFailure(f"cannot read cases: corrupt projection {name}: "
                               f"{error.message}") from None
    if type(value) is dict and value.get("schema") == case_entries.SCHEMA:
        _RECORDS.put(text, name, (signature, value), len(data))
        return value
    return None


def _decode_cases(projections) -> CaseBook:
    cases, selected = [], []
    for qualification, value in projections:
        if type(value) is not dict or value.get("schema") != 1:
            raise InvalidRequest(f"case {qualification} has an unknown schema")
        case = Case(parse_id(value["id"], "qualification"), value["context"],
                    decode(value["qualification"]), value["state"], value["archived"],
                    None if value["origin"] is None else parse_id(value["origin"], "qualification"),
                    tuple(tuple(pair) for pair in value["closing"]),
                    decode(value.get("candidates", [])), decode(value.get("tickets", [])),
                    tuple(tuple(row) for row in value.get("attempts", [])),
                    decode(value.get("evidence", [])), decode(value.get("decisions", [])),
                    tuple(tuple(row) for row in value.get("revocations", [])),
                    decode(value.get("predicates", [])),
                    tuple((a, tuple(r)) for a, r in value.get("action_uses", [])),
                    tuple(tuple(r) for r in value.get("reset_requests", [])),
                    decode(value.get("preparations", [])),
                    decode(value.get("actions", [])),
                    decode(value.get("executions", [])),
                    decode(value.get("reports", [])),
                    decode(value.get("evaluations", [])),
                    decode(value.get("result_choices", [])),
                    decode(value.get("links", [])),
                    decode(value.get("handoffs", [])),
                    decode(value.get("adoptions", [])),
                    decode(value.get("rules", [])))
        if str(case.id) != qualification:
            raise IntegrityFailure("a case projection is stored under another case's ID")
        cases.append(case)
        selected += [(context, case.id) for context in value["selected_in"]]
    return CaseBook(tuple(cases), tuple(selected))


def _load_cases_at(root: StateRoot, pointer: RootPointer) -> CaseBook:
    """The cases of an already verified request receipt's generation.

    Decoded as they are used (31.01), so a replay reads only the cases its
    caller asks for, however many the generation holds.
    """
    return LazyCaseBook(StoredCases(root, str(pointer.generation),
                                    _manifest(root, pointer, _OS)))


def _stored_form(root: StateRoot, head: RootPointer | None, changed: list,
                 priors: dict, cases: dict) -> tuple[list, tuple[bytes, ...]]:
    """The projections to publish for `changed` (name, schema-1 bytes) cases.

    Below storage format `ENTRIES` they are the schema-1 bytes. At it, each is
    a schema-2 record extending the case's previous record, if it has one, with
    only the new entries (31.01). `priors[name]` is the schema-1 bytes of the
    case before the change, or None for a new case. `cases[name]` is the case
    itself, whose current-state rows the record locates (31.08).
    """
    from ledgislate.domain.current import current_rows, summary
    from . import format as formats
    if not changed or formats.storage_version(root) < formats.ENTRIES:
        return changed, ()
    stored = {} if head is None else _manifest(root, head, _OS)["projections"]
    files = case_entries.Files(root)
    out = []
    for name, data in changed:
        prior = None
        if priors.get(name) is not None and name in stored:
            prior = _record(root, name, stored[name])
        out.append((name, case_entries.encode(
            files, parse_canonical(data),
            None if prior is None else parse_canonical(priors[name]), prior,
            current_rows(cases[name]), summary(cases[name]))))
    return out, tuple(files.added[digest] for digest in sorted(files.added))


def lookup_request(root: StateRoot, operation: TypedID, request: bytes, *,
                   wait: float = 0.0) -> tuple[Receipt, dict | None] | None:
    """Return the original publication and its optional immutable service receipt.

    Older transactions have no ``batch_receipt`` record. The caller may replay
    those against ``load_request_cases`` instead of reconstructing effects from
    a later, potentially changed qualification or population.
    """
    published = lookup(root, operation, request, wait=wait)
    if published is None:
        return None
    pointer = published.pointer
    envelope = decode_envelope(read_regular(root.path / "transactions"
                                           / _transaction_name(pointer.sequence, operation)),
                               pointer.transaction)
    records = [record for record in envelope.records if record.kind == "batch_receipt"]
    if len(records) > 1 or (records and records[0].id != str(operation)):
        raise IntegrityFailure("transaction has conflicting batch receipt records")
    return published, records[0].fields if records else None


def load_request_cases(root: StateRoot, operation: TypedID, request: bytes) -> CaseBook:
    """The original post-publication case book of an identically bound request."""
    published = lookup(root, operation, request)
    if published is None:
        raise InvalidRequest("request has not been published")
    return _load_cases_at(root, published.pointer)


def save_cases(root: StateRoot, before: CaseBook, after: CaseBook, *, operation: TypedID,
               generation: TypedID, request: bytes, wait: float = 0.0) -> Receipt:
    """Publish the cases that differ between two books as one generation.

    `before` must be the book the change was computed from; the request is
    idempotent by operation ID and body digest.
    """
    if not isinstance(before, CaseBook) or not isinstance(after, CaseBook):
        raise InvalidRequest("saving cases needs the book before and after the change")
    _refuse_imported_changes(root, before, after)

    def selections(book: CaseBook) -> dict:
        found: dict = {}
        for context, case_id in book.selected:
            found.setdefault(case_id, []).append(context)
        return found

    old, new = selections(before), selections(after)
    earlier = {case.id: _encode_case(case, tuple(old.get(case.id, ()))) for case in before.cases}
    prior_cases = {case.id: case for case in before.cases}
    changed = []
    references = {}
    for case in after.cases:
        data = _encode_case(case, tuple(new.get(case.id, ())))
        if earlier.get(case.id) != data:
            changed.append((str(case.id), data))
            references[str(case.id)] = _execution_references(case, prior_cases.get(case.id))
    priors = {str(case_id): data for case_id, data in earlier.items()}
    current = {str(case.id): case for case in after.cases}

    def build(head: RootPointer | None) -> Batch:
        if load_cases(root) != before:
            raise InvalidRequest("cases changed since this request was computed; recompute it")
        projections, history = _stored_form(root, head, changed, priors, current)
        # One record per changed case and generation; record IDs never repeat.
        records = tuple(Record("qualification", f"{name}/{generation}",
                               {"case": name, "projection": str(digest_bytes(data))},
                               references[name])
                        for name, data in projections)
        envelope = Envelope(1 if head is None else head.sequence + 1, operation,
                            digest_bytes(request), generation,
                            None if head is None else head.generation,
                            None if head is None else head.transaction, records)
        return Batch(envelope, tuple(projections), history=history)

    published = submit(root, operation, request, build, wait=wait)
    if not published.replayed:
        _store_facts(root, published.pointer, after, [name for name, _ in changed])
    return published


def imported_cases(root: StateRoot) -> frozenset[str]:
    """Cases imported from another state root (17.03); read-only here.

    The markers in `imports/` are written before the import's publication; the
    import receipt in history is the authoritative record of their provenance.
    """
    import os
    folder = root.path / "imports"
    if not folder.is_dir():
        return frozenset()
    return frozenset(n[:-5] for n in os.listdir(folder)
                     if n.endswith(".json") and not n.startswith("."))


def _refuse_imported_changes(root: StateRoot, before: CaseBook, after: CaseBook) -> None:
    for name in imported_cases(root):
        qualification = parse_id(name, "qualification")
        old = before.get(qualification) if before.has(qualification) else None
        new = after.get(qualification) if after.has(qualification) else None
        if old is not None and old != new:
            raise InvalidRequest(
                f"case {name} was imported from another state root: its receipts stay "
                "imported and cannot be changed, extended or used for local actions here")


def transact(root: StateRoot, operation: TypedID, request: bytes,
             change, *, receipt=None, checkpoint=None,
             policies: tuple[bytes, ...] = (),
             unavailable: frozenset = frozenset(),
             wait: float = 0.0) -> tuple[Receipt, CaseBook]:
    """Apply `change(book) -> book` to the current cases as one idempotent publication.

    The change runs under the writer lock against the current generation, so
    concurrent processes serialize. A retry of the same operation and request
    returns the original receipt and its original case book without running the
    change again. ``receipt`` optionally computes a detached JSON object after
    the change; it is stored in that same transaction, before root publication.
    """
    if not callable(change):
        raise InvalidRequest("a case transaction applies a change function")
    if receipt is not None and not callable(receipt):
        raise InvalidRequest("a transaction receipt is a function returning a JSON object")
    generation = TypedID("generation", operation.value)
    result = {}

    def build(head: RootPointer | None) -> Batch:
        before = load_cases(root)
        after = change(before)
        if not isinstance(after, CaseBook):
            raise InvalidRequest("a case change returns a CaseBook")
        _refuse_imported_changes(root, before, after)
        result["book"] = after
        old_selected, new_selected = {}, {}
        for ctx, cid in before.selected:
            old_selected.setdefault(cid, []).append(ctx)
        for ctx, cid in after.selected:
            new_selected.setdefault(cid, []).append(ctx)
        if (isinstance(before, LazyCaseBook) and isinstance(after, LazyCaseBook)
                and after.source is before.source):
            # Only cases the change replaced or added, or whose selections it
            # changed, can differ (30.08); nothing else is decoded or encoded.
            touched = set(after.overlay) | {
                str(cid) for cid in set(old_selected) | set(new_selected)
                if sorted(old_selected.get(cid, ())) != sorted(new_selected.get(cid, ()))}
            candidates = [after.get(parse_id(name, "qualification")) for name in sorted(touched)]
            prior_cases = {case.id: before.get(case.id) for case in candidates
                           if before.has(case.id)}
        else:
            candidates = after.cases
            prior_cases = {case.id: case for case in before.cases}
        changed = []
        references = {}
        priors, current = {}, {}
        for case in candidates:
            prior = prior_cases.get(case.id)
            selection = tuple(new_selected.get(case.id, ()))
            # The same unchanged object with the same selections encodes to the
            # same bytes; skip encoding it (18.02: no per-case rewrite work).
            if prior is case and selection == tuple(old_selected.get(case.id, ())):
                continue
            data = _encode_case(case, selection)
            old = None if prior is None else _encode_case(
                prior, tuple(old_selected.get(case.id, ())))
            if old != data:
                changed.append((str(case.id), data))
                priors[str(case.id)] = old
                current[str(case.id)] = case
                references[str(case.id)] = _execution_references(case, prior_cases.get(case.id))
        result["changed"] = [name for name, _ in changed]
        changed, history = _stored_form(root, head, changed, priors, current)
        # An import may declare payloads its archive left out (17.03); those are
        # recorded as absent in its receipt instead of as required references.
        records = tuple(Record("qualification", f"{name}/{generation}",
                               {"case": name, "projection": str(digest_bytes(data))},
                               tuple(r for r in references[name] if r.id not in unavailable))
                        for name, data in changed)
        if receipt is not None:
            records += (Record("batch_receipt", str(operation), receipt()),)
        envelope = Envelope(1 if head is None else head.sequence + 1, operation,
                            digest_bytes(request), generation,
                            None if head is None else head.generation,
                            None if head is None else head.transaction, records)
        return Batch(envelope, tuple(changed), tuple(policies), history=history)

    published = submit(root, operation, request, build, checkpoint=checkpoint, wait=wait)
    _store_index(root, published.pointer)
    if "book" in result:
        _store_facts(root, published.pointer, result["book"], result.get("changed", ()))
    return published, result.get("book") or _load_cases_at(root, published.pointer)


def _store_facts(root: StateRoot, pointer: RootPointer, book: CaseBook, names) -> None:
    """Keep the capture index entries of the cases this writer published (31.07)."""
    try:
        from ledgislate.domain.holds import case_facts
        from .capture_index import store
        projections = _manifest(root, pointer, _OS)["projections"]
        store(root, {name: (projections[name], case_facts(book.get(parse_id(
            name, "qualification")))) for name in names if name in projections})
    except Exception:  # A cache: failing to keep it changes nothing.
        pass


def _store_index(root: StateRoot, pointer: RootPointer) -> None:
    """Keep the case index of a generation this writer published (30.08).

    Built from the previous generation's index plus the projections this
    publication changed. A cache: failing to keep it changes nothing.
    """
    try:
        StoredCases(root, str(pointer.generation), _manifest(root, pointer, _OS),
                    persist=True).index()
    except Exception:
        pass
