"""Versioned transaction envelopes, typed record references and chain admission.

An envelope is the complete logical batch of one operation. It binds the
generation it replaces and the transaction before it, so a retry or a competing
writer is recognized from the values alone. Writing envelopes durably and
advancing a root pointer are storage boundaries; these functions perform no I/O.
"""

from dataclasses import dataclass

from .errors import Conflict, IntegrityFailure, InvalidRequest
from .identity import (ObjectID, TypedID, canonical_json, digest_bytes, digest_value,
                       parse_canonical, parse_digest, parse_id)


class UnknownSchema(InvalidRequest):
    """A stored record declares a schema version this code does not implement."""


ENVELOPE_SCHEMA = 1
RECORD_KINDS = frozenset({
    "action", "batch_receipt", "candidate", "policy", "qualification", "representation", "reset",
    "result", "retention", "scope", "ticket"})
# Evidence bytes live in the object store and are referenced, never embedded.
REFERENCE_KINDS = RECORD_KINDS | {"object"}


def _name(value: object, label: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise InvalidRequest(f"{label} must be a nonblank string")


@dataclass(frozen=True, slots=True)
class RecordRef:
    """A typed pointer to an exact record or stored object."""

    kind: str
    id: str
    digest: ObjectID

    def __post_init__(self) -> None:
        if self.kind not in REFERENCE_KINDS:
            raise InvalidRequest(f"unknown reference kind: {self.kind!r}")
        _name(self.id, "reference ID")
        if not isinstance(self.digest, ObjectID):
            raise InvalidRequest("a reference binds an exact digest")
        if self.kind == "object" and self.id != str(self.digest):
            raise InvalidRequest("an object reference is named by its digest")

    def encoded(self) -> dict:
        return {"kind": self.kind, "id": self.id, "digest": str(self.digest)}


@dataclass(frozen=True, slots=True)
class Record:
    """One immutable structural fact with its identity and outgoing references."""

    kind: str
    id: str
    body: bytes
    references: tuple[RecordRef, ...] = ()

    def __post_init__(self) -> None:
        if self.kind not in RECORD_KINDS:
            raise InvalidRequest(f"unknown record kind: {self.kind!r}")
        _name(self.id, "record ID")
        # The body is held as canonical bytes: a caller's dictionary can change
        # later, but this record's content and digest cannot.
        body = self.body
        if type(body) is dict:
            body = canonical_json(body)
            object.__setattr__(self, "body", body)
        if type(body) is not bytes or type(parse_canonical(body)) is not dict:
            raise InvalidRequest("a record body is a canonical JSON object")
        if (not isinstance(self.references, tuple)
                or any(not isinstance(item, RecordRef) for item in self.references)):
            raise InvalidRequest("record references must be an immutable tuple of RecordRef")
        if len({(item.kind, item.id) for item in self.references}) != len(self.references):
            raise InvalidRequest("duplicate record reference")
        object.__setattr__(self, "references",
                           tuple(sorted(self.references, key=lambda r: (r.kind, r.id))))

    @property
    def fields(self) -> dict:
        """A fresh parsed copy of the body."""
        return parse_canonical(self.body)

    def encoded(self) -> dict:
        return {"kind": self.kind, "id": self.id, "body": self.fields,
                "references": [item.encoded() for item in self.references]}

    @property
    def digest(self) -> ObjectID:
        return digest_value(self.encoded())

    @property
    def ref(self) -> RecordRef:
        return RecordRef(self.kind, self.id, self.digest)


@dataclass(frozen=True, slots=True)
class Envelope:
    """The single transaction of one operation at one generation boundary.

    `previous_generation` and `previous_transaction` are both absent exactly for
    the first transaction. `request` is the digest of the canonical request body,
    which distinguishes a retry from a different request reusing an operation ID.
    """

    sequence: int
    operation: TypedID
    request: ObjectID
    generation: TypedID
    previous_generation: TypedID | None
    previous_transaction: ObjectID | None
    records: tuple[Record, ...]
    schema: int = ENVELOPE_SCHEMA

    def __post_init__(self) -> None:
        if self.schema != ENVELOPE_SCHEMA or type(self.schema) is not int:
            raise UnknownSchema(f"unknown transaction envelope schema: {self.schema!r}")
        if type(self.sequence) is not int or self.sequence < 1:
            raise InvalidRequest("transaction sequence starts at one")
        if not isinstance(self.operation, TypedID) or self.operation.kind != "operation":
            raise InvalidRequest("a transaction is identified by an operation ID")
        if not isinstance(self.generation, TypedID) or self.generation.kind != "generation":
            raise InvalidRequest("a transaction publishes a generation ID")
        if not isinstance(self.request, ObjectID):
            raise InvalidRequest("a transaction binds its canonical request digest")
        first = self.sequence == 1
        if first != (self.previous_generation is None) or first != (
                self.previous_transaction is None):
            raise InvalidRequest("only the first transaction has no previous generation")
        if not first:
            if (not isinstance(self.previous_generation, TypedID)
                    or self.previous_generation.kind != "generation"
                    or not isinstance(self.previous_transaction, ObjectID)):
                raise InvalidRequest("previous generation binding is malformed")
            if self.previous_generation == self.generation:
                raise InvalidRequest("a transaction must publish a new generation")
        if (not isinstance(self.records, tuple)
                or any(not isinstance(item, Record) for item in self.records)):
            raise InvalidRequest("transaction records must be an immutable tuple of Record")
        if len({(item.kind, item.id) for item in self.records}) != len(self.records):
            raise InvalidRequest("identity collision within one transaction")

    def encoded(self) -> dict:
        return {
            "schema": self.schema, "sequence": self.sequence,
            "operation": str(self.operation), "request": str(self.request),
            "generation": str(self.generation),
            "previous_generation": (None if self.previous_generation is None
                                    else str(self.previous_generation)),
            "previous_transaction": (None if self.previous_transaction is None
                                     else str(self.previous_transaction)),
            "records": [item.encoded() for item in self.records]}

    @property
    def digest(self) -> ObjectID:
        return digest_bytes(encode_envelope(self))


def encode_envelope(envelope: Envelope) -> bytes:
    if not isinstance(envelope, Envelope):
        raise InvalidRequest("only an Envelope can be encoded")
    return canonical_json(envelope.encoded())


_FIELDS = frozenset({"schema", "sequence", "operation", "request", "generation",
                     "previous_generation", "previous_transaction", "records"})


def _exact(value: object, fields: frozenset[str], label: str) -> dict:
    if type(value) is not dict or value.keys() != fields:
        raise InvalidRequest(f"{label} has missing or unknown fields")
    return value


def decode_envelope(data: bytes, expected: ObjectID | None = None) -> Envelope:
    """Admit canonical envelope bytes, checking the schema before any field."""
    if expected is not None:
        if not isinstance(expected, ObjectID):
            raise InvalidRequest("expected digest must be an ObjectID")
        if digest_bytes(data, expected.algorithm) != expected:
            raise IntegrityFailure("transaction bytes differ from their recorded digest")
    value = parse_canonical(data)
    if type(value) is not dict:
        raise InvalidRequest("a transaction envelope is a JSON object")
    if value.get("schema") != ENVELOPE_SCHEMA or type(value.get("schema")) is not int:
        raise UnknownSchema(f"unknown transaction envelope schema: {value.get('schema')!r}")
    _exact(value, _FIELDS, "transaction envelope")
    if type(value["records"]) is not list:
        raise InvalidRequest("transaction records must be an array")
    records = []
    for item in value["records"]:
        _exact(item, frozenset({"kind", "id", "body", "references"}), "record")
        if type(item["references"]) is not list:
            raise InvalidRequest("record references must be an array")
        references = tuple(
            RecordRef(ref["kind"], ref["id"], parse_digest(ref["digest"]))
            for ref in (_exact(ref, frozenset({"kind", "id", "digest"}), "reference")
                        for ref in item["references"]))
        records.append(Record(item["kind"], item["id"], item["body"], references))

    def optional(parse, field):
        return None if value[field] is None else parse(value[field])

    envelope = Envelope(
        value["sequence"], parse_id(value["operation"], "operation"),
        parse_digest(value["request"]), parse_id(value["generation"], "generation"),
        optional(lambda text: parse_id(text, "generation"), "previous_generation"),
        optional(parse_digest, "previous_transaction"), tuple(records), value["schema"])
    if encode_envelope(envelope) != data:
        raise InvalidRequest("transaction envelope is not in canonical form")
    return envelope


@dataclass(frozen=True, slots=True)
class Chain:
    """An admitted, gap-free transaction history from the first generation."""

    envelopes: tuple[Envelope, ...] = ()

    def __post_init__(self) -> None:
        if (not isinstance(self.envelopes, tuple)
                or any(not isinstance(item, Envelope) for item in self.envelopes)):
            raise InvalidRequest("a chain is an immutable tuple of Envelope")
        admitted: tuple[Envelope, ...] = ()
        for envelope in self.envelopes:
            _admit(admitted, envelope)
            admitted += (envelope,)

    @property
    def head(self) -> Envelope | None:
        return self.envelopes[-1] if self.envelopes else None


def _admit(history: tuple[Envelope, ...], envelope: Envelope) -> None:
    envelope.__post_init__()
    head = history[-1] if history else None
    if envelope.sequence != len(history) + 1:
        raise Conflict("transaction sequence does not follow the published head")
    if head is not None and (envelope.previous_generation != head.generation
                             or envelope.previous_transaction != head.digest):
        raise Conflict("transaction was prepared against a different generation")
    known: dict[tuple[str, str], ObjectID] = {}
    generations = set()
    for earlier in history:
        generations.add(earlier.generation)
        for record in earlier.records:
            known[(record.kind, record.id)] = record.digest
    if envelope.generation in generations:
        raise Conflict("generation identity collision")
    local = {(record.kind, record.id): record.digest for record in envelope.records}
    if known.keys() & local.keys():
        raise Conflict("record identity collision with an earlier transaction")
    known.update(local)
    for record in envelope.records:
        for reference in record.references:
            if reference.kind == "object":
                continue
            target = known.get((reference.kind, reference.id))
            if target is None:
                raise InvalidRequest(
                    f"dangling reference: {reference.kind} {reference.id}")
            if target != reference.digest:
                raise IntegrityFailure(
                    f"reference digest differs from its record: {reference.kind} {reference.id}")


def extend(chain: Chain, envelope: Envelope) -> tuple[Chain, Envelope]:
    """Admit one transaction, returning the chain and the authoritative receipt.

    An operation already in the chain with the same request digest is a retry:
    the chain is returned unchanged with the original envelope and no new event.
    The same operation with a different request is a conflict.
    """
    if not isinstance(chain, Chain) or not isinstance(envelope, Envelope):
        raise InvalidRequest("extension requires a Chain and an Envelope")
    for earlier in chain.envelopes:
        if earlier.operation == envelope.operation:
            if earlier.request != envelope.request:
                raise Conflict("operation ID was already used for a different request")
            return chain, earlier
    _admit(chain.envelopes, envelope)
    return Chain(chain.envelopes + (envelope,)), envelope
