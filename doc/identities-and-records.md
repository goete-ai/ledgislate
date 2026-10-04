# Identities, digests and transaction envelopes

Task 02.01 defines the pure values every stored record is built from. They live
in `domain.identity` and `domain.records` and perform no I/O. Durable files,
locks and the root pointer belong to tasks 02.02–02.04.

## Identity is not content

A `TypedID` names one event or entity: an operation, result, candidate,
qualification, action, ticket, capture or generation. Its text form is a kind
prefix and 32 lowercase hexadecimal digits, such as `res_000102…0e0f`. The 128
bits come from caller-supplied entropy; `storage.ids.random_id` supplies
operating-system randomness so the domain stays deterministic. A kind is always
carried by the prefix and `parse_id(text, kind)` rejects a mismatched kind.

An `ObjectID` names exact bytes: `sha256:` followed by 64 lowercase hexadecimal
digits. An unknown algorithm raises `UnknownAlgorithm` rather than being
compared as text. `verify_bytes` raises `IntegrityFailure` (code
`integrity_failure`) when bytes differ from their recorded digest.

Two results with the same message bytes share an object digest and remain
different records with different identities, whether they come from the same or
different reset epochs. Neither form parses as the other.

## Canonical JSON

`canonical_json(value)` yields the single accepted byte form of a value: UTF-8,
keys sorted by Unicode code point, no insignificant whitespace, and JSON's
minimal escapes. Text is not normalized, so differently composed strings stay
distinct. Values are null, booleans, integers within ±(2^53−1), strings, arrays
and string-keyed objects. All floating-point numbers are refused, including
non-finite ones; lone surrogates are refused. `parse_canonical(bytes)` admits
only bytes already in this form and rejects duplicate keys, alternate escapes,
reordered keys, whitespace and trailing data.

## Records and references

A `Record` has a kind, an ID, a JSON-object body and typed outgoing
`RecordRef`s. The body is held as canonical bytes, so later changes to a
caller's dictionary cannot alter the record or its digest. A `RecordRef` binds
kind, ID and the exact digest of its target. An `object` reference names stored
evidence bytes by digest; payloads are referenced, never embedded.

## Envelopes

An `Envelope` is the complete logical batch of one operation: schema version,
sequence, operation ID, the digest of the canonical request body, the published
generation ID, the previous generation ID, the previous transaction digest and
its records. Exactly the first transaction has no previous binding.
`encode_envelope` and `decode_envelope` use canonical JSON; decoding checks the
schema version before any other field, raises `UnknownSchema` for an unknown
version, and rejects missing or unknown fields and non-canonical bytes.

## Chain admission

`extend(chain, envelope)` returns the chain and the authoritative receipt:

- an operation ID already present with the same request digest is a retry and
  returns the unchanged chain with the original envelope, creating no event;
- the same operation ID with a different request digest conflicts;
- a sequence, previous generation or previous transaction that does not match
  the published head conflicts;
- a record or generation identity reused from an earlier transaction conflicts,
  and a duplicate within one transaction is invalid;
- a record reference must resolve to an earlier or same-batch record of that
  kind with the exact digest; a missing target is a dangling reference and a
  digest disagreement is an integrity failure.

This is admission logic over supplied values. It is not durable publication,
recovery or a storage layout; see [storage and recovery](storage-and-recovery.md).
