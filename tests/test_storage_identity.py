"""Typed identities, digests, canonical JSON and transaction envelopes.

Expected bytes and digests are literal fixtures or come directly from hashlib
over hand-written text, never from the production serializer under test.
"""

from dataclasses import FrozenInstanceError, replace
import hashlib
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest
from ledgislate.domain.identity import (ObjectID, TypedID, UnknownAlgorithm, canonical_json,
                                        digest_bytes, digest_value, new_id, parse_canonical,
                                        parse_digest, parse_id, verify_bytes)
from ledgislate.domain.records import (Chain, Envelope, Record, RecordRef, UnknownSchema,
                                       decode_envelope, encode_envelope, extend)
from ledgislate.storage.ids import random_id

EMPTY = "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
ABC = "sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def ident(kind, number):
    return new_id(kind, number.to_bytes(16, "big"))


def envelope(sequence=1, previous=None, records=(), operation=None, request=b"request"):
    return Envelope(
        sequence, operation or ident("operation", sequence), digest_bytes(request),
        ident("generation", sequence),
        None if previous is None else previous.generation,
        None if previous is None else previous.digest, tuple(records))


class Identities(unittest.TestCase):
    def test_text_form_carries_kind_and_round_trips(self):
        value = new_id("result", bytes(range(16)))
        self.assertEqual(str(value), "res_000102030405060708090a0b0c0d0e0f")
        self.assertEqual(parse_id(str(value)), value)
        self.assertEqual(parse_id(str(value), "result"), value)
        self.assertEqual([str(ident(kind, 1))[:5] for kind in
                          ("operation", "candidate", "qualification", "generation")],
                         ["op_00", "cand_", "qual_", "gen_0"])

    def test_same_entropy_under_different_kinds_is_a_different_identity(self):
        self.assertNotEqual(ident("result", 7), ident("candidate", 7))
        with self.assertRaisesRegex(InvalidRequest, "expected a result identity, not candidate"):
            parse_id(str(ident("candidate", 7)), "result")

    def test_malformed_identities_reject(self):
        for text in ("", "res_", "res_" + "0" * 31, "res_" + "0" * 33, "res_" + "G" * 32,
                     "RES_" + "0" * 32, "zzz_" + "0" * 32, "res-" + "0" * 32,
                     "res_" + "0" * 32 + "\n", None, 7):
            with self.subTest(text=text):
                with self.assertRaises(InvalidRequest):
                    parse_id(text)
        for entropy in (b"", bytes(15), bytes(17), "0" * 16, bytearray(16)):
            with self.assertRaises(InvalidRequest):
                new_id("result", entropy)
        with self.assertRaisesRegex(InvalidRequest, "unknown identity kind"):
            new_id("digest", bytes(16))
        with self.assertRaises(FrozenInstanceError):
            ident("result", 1).value = "0" * 32

    def test_random_identities_are_typed_and_distinct(self):
        values = {random_id("operation") for _ in range(200)}
        self.assertEqual(len(values), 200)
        self.assertTrue(all(parse_id(str(value), "operation") == value for value in values))

    def test_identity_is_not_a_content_digest(self):
        message = b"All unit checks passed."
        first, second = ident("result", 1), ident("result", 2)
        self.assertEqual(digest_bytes(message), digest_bytes(bytes(message)))
        self.assertNotEqual(first, second)
        with self.assertRaises(InvalidRequest):
            parse_id(str(digest_bytes(message)))
        with self.assertRaises(InvalidRequest):
            parse_digest(str(first))


class Digests(unittest.TestCase):
    def test_known_vectors(self):
        self.assertEqual(str(digest_bytes(b"")), EMPTY)
        self.assertEqual(str(digest_bytes(b"abc")), ABC)
        self.assertEqual(parse_digest(ABC), ObjectID("sha256", ABC[7:]))

    def test_unknown_algorithm_fails_explicitly(self):
        for call in (lambda: parse_digest("md5:" + "0" * 32),
                     lambda: parse_digest("sha512:" + "0" * 128),
                     lambda: digest_bytes(b"", "sha1"),
                     lambda: ObjectID("blake3", "0" * 64)):
            with self.assertRaisesRegex(UnknownAlgorithm, "unknown digest algorithm"):
                call()
        self.assertEqual(UnknownAlgorithm("x").code, "invalid_request")

    def test_malformed_digests_reject(self):
        for text in ("sha256:", "sha256:" + "0" * 63, "sha256:" + "0" * 65,
                     "sha256:" + "A" * 64, "SHA256:" + "0" * 64, "0" * 64,
                     "sha256:" + "0" * 64 + " ", None):
            with self.subTest(text=text):
                with self.assertRaises(InvalidRequest):
                    parse_digest(text)
        with self.assertRaises(InvalidRequest):
            digest_bytes("text")

    def test_hash_mismatch_is_an_integrity_failure(self):
        verify_bytes(parse_digest(ABC), b"abc")
        with self.assertRaisesRegex(IntegrityFailure, "content digest mismatch") as caught:
            verify_bytes(parse_digest(ABC), b"abd")
        self.assertEqual(caught.exception.code, "integrity_failure")
        with self.assertRaises(InvalidRequest):
            verify_bytes(ABC, b"abc")


class CanonicalJSON(unittest.TestCase):
    def test_literal_fixture(self):
        value = {"b": [1, True, None, -2], "a": "x", "": {"z": [], "y": {}}}
        expected = b'{"":{"y":{},"z":[]},"a":"x","b":[1,true,null,-2]}'
        self.assertEqual(canonical_json(value), expected)
        self.assertEqual(str(digest_value(value)),
                         "sha256:" + hashlib.sha256(expected).hexdigest())
        self.assertEqual(parse_canonical(expected), value)

    def test_key_order_and_tuple_form_do_not_change_bytes(self):
        self.assertEqual(canonical_json({"a": 1, "b": (1, 2)}),
                         canonical_json({"b": [1, 2], "a": 1}))

    def test_unicode_is_utf8_unnormalized_and_ordered_by_code_point(self):
        composed, decomposed = "\u00e9", "e\u0301"
        self.assertEqual(canonical_json(composed), b'"\xc3\xa9"')
        self.assertEqual(canonical_json(decomposed), b'"e\xcc\x81"')
        self.assertNotEqual(digest_value(composed), digest_value(decomposed))
        self.assertEqual(canonical_json({"\U0001f600": 1, "\uffff": 2, "Z": 3, "a": 4}),
                         '{"Z":3,"a":4,"\uffff":2,"\U0001f600":1}'.encode("utf-8"))
        self.assertEqual(canonical_json('\x00\n"\\<\x7f'), b'"\\u0000\\n\\"\\\\<\x7f"')

    def test_lone_surrogates_reject(self):
        for value in ("\ud800", {"\udfff": 1}, ["ok", "\ud83d"]):
            with self.assertRaisesRegex(InvalidRequest, "not valid Unicode"):
                canonical_json(value)
        with self.assertRaises(InvalidRequest):
            parse_canonical(b'"\\ud800"')

    def test_non_finite_and_fractional_numbers_reject(self):
        for value in (float("nan"), float("inf"), float("-inf"), 1.5, 1.0, {"a": [0.0]}):
            with self.subTest(value=value):
                with self.assertRaisesRegex(InvalidRequest, "no canonical form"):
                    canonical_json(value)
        for raw in (b"NaN", b"Infinity", b"-Infinity", b"1.0", b"1e3", b'{"a":1.5}'):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(InvalidRequest, "non-integer number"):
                    parse_canonical(raw)

    def test_integer_bounds(self):
        limit = 2**53 - 1
        self.assertEqual(canonical_json([limit, -limit]),
                         b"[9007199254740991,-9007199254740991]")
        for value in (limit + 1, -limit - 1):
            with self.assertRaisesRegex(InvalidRequest, "interoperable range"):
                canonical_json(value)
        with self.assertRaises(InvalidRequest):
            parse_canonical(b"9007199254740992")

    def test_unsupported_python_values_reject(self):
        for value in (b"bytes", {1: "a"}, {"a": {2: 3}}, {1, 2}, object(), 1 + 2j):
            with self.subTest(value=value):
                with self.assertRaises(InvalidRequest):
                    canonical_json(value)

    def test_only_canonical_bytes_are_admitted(self):
        for raw in (b'{"b":1,"a":2}', b'{"a": 1}', b'{"a":1}\n', b' {"a":1}', b'{"a":1,"a":1}',
                    b'{"a":1,"a":2}', b'"\\u00e9"', b'"\\/"', b"01", b"-0", b"\xff", b"",
                    b"[1,]", b"{'a':1}", b'\xef\xbb\xbf{"a":1}'):
            with self.subTest(raw=raw):
                with self.assertRaises(InvalidRequest):
                    parse_canonical(raw)
        with self.assertRaises(InvalidRequest):
            parse_canonical('{"a":1}')

    def test_bool_and_integer_are_distinct(self):
        self.assertNotEqual(canonical_json([True]), canonical_json([1]))
        self.assertIs(parse_canonical(b"[true]")[0], True)


def result(result_id, epoch, message=b"All unit checks passed."):
    digest = digest_bytes(message)
    return Record("result", str(result_id),
                  {"gate": "test/unit", "epoch": epoch, "outcome": "passed"},
                  (RecordRef("object", str(digest), digest),))


class Records(unittest.TestCase):
    def test_identical_messages_after_different_reset_cycles_are_distinct_records(self):
        first, second = result(ident("result", 1), 0), result(ident("result", 2), 1)
        self.assertEqual(first.references[0], second.references[0])
        self.assertNotEqual(first.id, second.id)
        self.assertNotEqual(first.digest, second.digest)
        same_epoch = result(ident("result", 3), 0)
        self.assertNotEqual(first.digest, same_epoch.digest)
        self.assertNotEqual(first.ref, same_epoch.ref)

    def test_record_digest_is_a_literal_canonical_fixture(self):
        record = Record("reset", "reset-1", {"gates": ["a"], "epoch": 2})
        expected = b'{"body":{"epoch":2,"gates":["a"]},"id":"reset-1","kind":"reset","references":[]}'
        self.assertEqual(str(record.digest), "sha256:" + hashlib.sha256(expected).hexdigest())

    def test_record_content_cannot_change_after_admission(self):
        body = {"gates": ["a"]}
        record = Record("reset", "reset-1", body)
        before = record.digest
        body["gates"].append("b")
        record.fields["gates"].append("c")
        self.assertEqual(record.fields, {"gates": ["a"]})
        self.assertEqual(record.digest, before)
        with self.assertRaises(FrozenInstanceError):
            record.id = "other"

    def test_invalid_records_and_references_reject(self):
        digest = digest_bytes(b"x")
        cases = (
            lambda: Record("checkbox", "a", {}),
            lambda: Record("result", " ", {}),
            lambda: Record("result", "a", []),
            lambda: Record("result", "a", b"[]"),
            lambda: Record("result", "a", b'{"b":1, "a":2}'),
            lambda: Record("result", "a", {"value": 1.5}),
            lambda: Record("result", "a", {}, [RecordRef("result", "b", digest)]),
            lambda: Record("result", "a", {}, (RecordRef("result", "b", digest),
                                               RecordRef("result", "b", digest_bytes(b"y")))),
            lambda: RecordRef("file", "a", digest),
            lambda: RecordRef("result", "a", str(digest)),
            lambda: RecordRef("object", "not-the-digest", digest),
        )
        for index, call in enumerate(cases):
            with self.subTest(case=index):
                with self.assertRaises(InvalidRequest):
                    call()


class Envelopes(unittest.TestCase):
    def test_literal_envelope_fixture_and_round_trip(self):
        value = envelope(records=(Record("reset", "reset-1", {"epoch": 1}),))
        expected = (
            b'{"generation":"gen_00000000000000000000000000000001",'
            b'"operation":"op_00000000000000000000000000000001",'
            b'"previous_generation":null,"previous_transaction":null,'
            b'"records":[{"body":{"epoch":1},"id":"reset-1","kind":"reset","references":[]}],'
            b'"request":"sha256:' + hashlib.sha256(b"request").hexdigest().encode() + b'",'
            b'"schema":1,"sequence":1}')
        self.assertEqual(encode_envelope(value), expected)
        self.assertEqual(str(value.digest), "sha256:" + hashlib.sha256(expected).hexdigest())
        self.assertEqual(decode_envelope(expected), value)
        self.assertEqual(decode_envelope(expected, value.digest), value)

    def test_unknown_schema_fails_before_other_fields_are_interpreted(self):
        for raw in (b'{"schema":2}', b'{"future":true,"schema":99}', b'{"schema":"1"}',
                    b'{"schema":true}', b'{"sequence":1}'):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(UnknownSchema, "unknown transaction envelope schema"):
                    decode_envelope(raw)
        with self.assertRaises(UnknownSchema):
            replace(envelope(), schema=2)
        self.assertEqual(UnknownSchema("x").code, "invalid_request")

    def test_tampered_or_noncanonical_bytes_reject(self):
        value = envelope(records=(Record("reset", "reset-1", {"epoch": 1}),))
        raw = encode_envelope(value)
        with self.assertRaisesRegex(IntegrityFailure, "recorded digest"):
            decode_envelope(raw.replace(b'"epoch":1', b'"epoch":2'), value.digest)
        for bad in (raw + b"\n", raw.replace(b'"sequence":1', b'"sequence":1,"extra":1'),
                    raw.replace(b',"sequence":1', b""),
                    raw.replace(b'"references":[]', b'"references":{}'),
                    raw.replace(b'"kind":"reset"', b'"kind":"unknown"'),
                    raw.replace(b"op_", b"res_"), raw.replace(b"sha256:", b"md5:"), b"[]"):
            with self.subTest(bad=bad[:40]):
                with self.assertRaises(InvalidRequest):
                    decode_envelope(bad)

    def test_previous_generation_binding_is_required_exactly_after_the_first(self):
        first = envelope()
        with self.assertRaisesRegex(InvalidRequest, "only the first transaction"):
            replace(first, previous_generation=ident("generation", 9))
        with self.assertRaisesRegex(InvalidRequest, "only the first transaction"):
            replace(envelope(2, first), previous_transaction=None)
        with self.assertRaisesRegex(InvalidRequest, "new generation"):
            replace(envelope(2, first), generation=first.generation)
        for fields in ({"sequence": 0}, {"sequence": True}, {"operation": ident("result", 1)},
                       {"generation": ident("operation", 1)}, {"request": "sha256:00"},
                       {"records": [Record("reset", "a", {})]}):
            with self.subTest(fields=tuple(fields)):
                with self.assertRaises(InvalidRequest):
                    replace(first, **fields)
        with self.assertRaisesRegex(InvalidRequest, "identity collision within"):
            envelope(records=(Record("reset", "a", {"n": 1}), Record("reset", "a", {"n": 2})))


class Chains(unittest.TestCase):
    def test_chain_extends_only_from_its_exact_head(self):
        chain, first = extend(Chain(), envelope())
        chain, second = extend(chain, envelope(2, first))
        self.assertEqual((chain.head, len(chain.envelopes)), (second, 2))
        stale = envelope(2, first, operation=ident("operation", 20))
        with self.assertRaisesRegex(Conflict, "does not follow the published head"):
            extend(chain, stale)
        forked = replace(envelope(3, second, operation=ident("operation", 30)),
                         previous_transaction=first.digest)
        with self.assertRaisesRegex(Conflict, "different generation"):
            extend(chain, forked)
        with self.assertRaisesRegex(Conflict, "does not follow"):
            extend(Chain(), envelope(2, first))

    def test_same_operation_retry_creates_no_second_event(self):
        chain, first = extend(Chain(), envelope())
        chain, second = extend(chain, envelope(2, first))
        retried, receipt = extend(chain, envelope(2, first))
        self.assertIs(retried, chain)
        self.assertEqual(receipt, second)
        # A retry prepared against the now-current head is still the same event.
        late = envelope(3, second, operation=second.operation)
        retried, receipt = extend(chain, late)
        self.assertIs(retried, chain)
        self.assertEqual((receipt, len(retried.envelopes)), (second, 2))

    def test_reused_operation_with_a_different_request_conflicts(self):
        chain, first = extend(Chain(), envelope())
        different = envelope(2, first, operation=first.operation, request=b"another request")
        with self.assertRaisesRegex(Conflict, "different request"):
            extend(chain, different)
        self.assertEqual(len(chain.envelopes), 1)

    def test_identity_collisions_across_transactions_conflict(self):
        chain, first = extend(Chain(), envelope(records=(result(ident("result", 1), 0),)))
        with self.assertRaisesRegex(Conflict, "record identity collision"):
            extend(chain, envelope(2, first, records=(result(ident("result", 1), 1),)))
        with self.assertRaisesRegex(Conflict, "record identity collision"):
            extend(chain, envelope(2, first, records=(result(ident("result", 1), 0),)))
        chain, second = extend(chain, envelope(2, first))
        collide = replace(envelope(3, second), generation=first.generation)
        with self.assertRaisesRegex(Conflict, "generation identity collision"):
            extend(chain, collide)

    def test_typed_references_resolve_to_exact_earlier_or_same_batch_records(self):
        base = result(ident("result", 1), 0)
        chain, first = extend(Chain(), envelope(records=(base,)))
        dependent = Record("action", "action-1", {"kind": "git.commit"}, (base.ref,))
        peer = Record("ticket", "ticket-1", {"gate": "test/unit"})
        using_peer = Record("result", str(ident("result", 2)), {"epoch": 0}, (peer.ref,))
        chain, second = extend(chain, envelope(2, first, records=(dependent, using_peer, peer)))
        self.assertEqual(len(chain.envelopes), 2)
        missing = Record("action", "action-2", {}, (
            RecordRef("result", str(ident("result", 99)), digest_bytes(b"?")),))
        with self.assertRaisesRegex(InvalidRequest, "dangling reference: result res_"):
            extend(chain, envelope(3, second, records=(missing,)))
        wrong_kind = Record("action", "action-2", {}, (
            RecordRef("ticket", base.id, base.digest),))
        with self.assertRaisesRegex(InvalidRequest, "dangling reference: ticket"):
            extend(chain, envelope(3, second, records=(wrong_kind,)))
        forged = Record("action", "action-2", {}, (
            RecordRef("result", base.id, digest_bytes(b"other")),))
        with self.assertRaisesRegex(IntegrityFailure, "reference digest differs"):
            extend(chain, envelope(3, second, records=(forged,)))

    def test_constructed_chain_is_revalidated(self):
        first = envelope()
        second = envelope(2, first)
        self.assertEqual(Chain((first, second)).head, second)
        with self.assertRaises(Conflict):
            Chain((second,))
        with self.assertRaises(Conflict):
            Chain((first, replace(second, previous_transaction=digest_bytes(b"x"))))
        with self.assertRaises(InvalidRequest):
            Chain([first])
        with self.assertRaises(InvalidRequest):
            extend(Chain(), "envelope")

    def test_deterministic_fixture_chain_digest(self):
        chain = Chain()
        previous = None
        for sequence in range(1, 4):
            chain, previous = extend(chain, envelope(
                sequence, previous, records=(result(ident("result", sequence), sequence - 1),)))
        again = Chain()
        previous = None
        for sequence in range(1, 4):
            again, previous = extend(again, envelope(
                sequence, previous, records=(result(ident("result", sequence), sequence - 1),)))
        self.assertEqual(chain, again)
        self.assertEqual([e.digest for e in chain.envelopes], [e.digest for e in again.envelopes])
        self.assertEqual(len({e.digest for e in chain.envelopes}), 3)


if __name__ == "__main__":
    unittest.main()
