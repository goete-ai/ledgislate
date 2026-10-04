"""Child process for reset races: issue a ticket, wait, then finish the attempt.

usage: case_worker.py ROOT start GATE TICKET_NUMBER RESULT_ID [pause]

The child issues the ticket in its own transaction, optionally waits at the
`started` checkpoint while the controller resets, then records a passing result
in a second transaction. It prints the gate's applicability afterwards as JSON.
"""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.contracts import evaluate
from ledgislate.domain.identity import canonical_json, new_id
from ledgislate.domain.provenance import Origin
from ledgislate.domain.results import EvidenceRef, record_result
from ledgislate.domain.tickets import issue_ticket
from ledgislate.storage.cases import transact
from ledgislate.storage.files import admit_root

CASE = new_id("qualification", b"\x07" * 16)


def main(arguments):
    root = admit_root(arguments[0])
    gate, number, result_id = arguments[2], int(arguments[3]), arguments[4]
    ticket = new_id("ticket", number.to_bytes(16, "big"))
    transact(root, new_id("operation", (1000 + number).to_bytes(16, "big")),
             canonical_json({"start": number}),
             lambda book: issue_ticket(book, CASE, gate, ticket_id=ticket,
                                       request=f"start-{number}")[0])
    if arguments[5:] == ["pause"]:
        from tools.checks.process import CheckpointClient
        CheckpointClient.from_environment().checkpoint("started")
    _, book = transact(
        root, new_id("operation", (2000 + number).to_bytes(16, "big")),
        canonical_json({"finish": number}),
        lambda book: record_result(book, CASE, ticket, result_id=result_id, outcome="passed",
                                   evidence=(EvidenceRef("cap-log", "message", "owned_original"),),
                                   origin=Origin("manual_assertion", actor="worker")))
    state = {g.gate_id: g.applicability for g in evaluate(book.get(CASE).qualification).gates}
    print(json.dumps({"applicability": state[gate]}))


if __name__ == "__main__":
    main(sys.argv[1:])
