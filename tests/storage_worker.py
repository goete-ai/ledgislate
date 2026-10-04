"""Child process for storage recovery tests: submit or recover, optionally dying.

usage: storage_worker.py ROOT submit NUMBER KILL_INDEX [PAUSE_POINT...]
       storage_worker.py ROOT recover [pause]
       storage_worker.py ROOT upgrade NUMBER TARGET KILL_INDEX

`submit` publishes the deterministic request NUMBER and sends itself SIGKILL at
checkpoint KILL_INDEX (-1 never), and waits at each named PAUSE_POINT. `recover pause` stops at its first recovery
checkpoint until the controlling test releases it. Results are printed as JSON.
"""

import json
import os
from pathlib import Path
import signal
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import LedgislateError
from ledgislate.domain.identity import canonical_json, digest_bytes, new_id
from ledgislate.domain.records import Envelope
from ledgislate.storage.files import admit_root
from ledgislate.storage.publication import Batch
from ledgislate.storage.recovery import recover, submit


def ident(kind, number):
    return new_id(kind, number.to_bytes(16, "big"))


def request_body(number):
    return canonical_json({"request": number})


def projection(number):
    return canonical_json({"state": f"generation {number}"})


def builder(number):
    """Batch NUMBER changes qualification 1 and adds qualification NUMBER."""
    def build(head):
        envelope = Envelope(
            1 if head is None else head.sequence + 1, ident("operation", number),
            digest_bytes(request_body(number)), ident("generation", number),
            None if head is None else head.generation,
            None if head is None else head.transaction, ())
        changed = {str(ident("qualification", 1)): projection(number),
                   str(ident("qualification", number)): projection(number)}
        return Batch(envelope, tuple(changed.items()), (canonical_json({"policy": number}),))
    return build


def _index(root, shape, retain, checkpoint):
    """Test-only derived index of operations; shape 2 replaces shape 1 files."""
    import os
    from ledgislate.storage.files import read_regular, write_durable
    directory = root.path / "requests"
    directory.mkdir(mode=0o700, exist_ok=True)
    for name in sorted(os.listdir(root.path / "transactions")):
        sequence, operation = name[:-5].split("-", 1)
        target = f"{operation}.json"
        value = ({"sequence": int(sequence)} if shape == 1
                 else {"shape": 2, "sequence": int(sequence), "operation": operation})
        if shape == 2:
            retain(f"requests/{target}")
        checkpoint(f"index:{operation}")
        write_durable(directory, target, canonical_json(value), replace=True, token="index")


def test_steps():
    from ledgislate.storage.versions import Step
    return (Step(1, 2, "add a derived operation index",
                 lambda root, retain, checkpoint: _index(root, 1, retain, checkpoint)),
            Step(2, 3, "rewrite the operation index",
                 lambda root, retain, checkpoint: _index(root, 2, retain, checkpoint)))


def main(arguments):
    root = admit_root(arguments[0])
    try:
        if arguments[1] == "submit":
            number, kill_at = int(arguments[2]), int(arguments[3])
            seen = []
            pauses = arguments[4:]
            client = None
            if pauses:
                from tools.checks.process import CheckpointClient
                client = CheckpointClient.from_environment()

            def checkpoint(point):
                seen.append(point)
                if len(seen) - 1 == kill_at:
                    os.kill(os.getpid(), signal.SIGKILL)
                if point in pauses:
                    client.checkpoint(point.replace(":", "-"))

            receipt = submit(root, ident("operation", number), request_body(number),
                             builder(number), checkpoint=checkpoint)
            print(json.dumps({"sequence": receipt.pointer.sequence,
                              "transaction": str(receipt.pointer.transaction),
                              "replayed": receipt.replayed, "checkpoints": seen}))
        elif arguments[1] == "upgrade":
            from ledgislate.storage.versions import upgrade
            number, target, kill_at = (int(item) for item in arguments[2:5])
            seen = []

            def checkpoint(point):
                seen.append(point)
                if len(seen) - 1 == kill_at:
                    os.kill(os.getpid(), signal.SIGKILL)

            receipt = upgrade(root, ident("operation", number), target=target,
                              steps=test_steps(), checkpoint=checkpoint)
            print(json.dumps({"version": receipt.version, "replayed": receipt.replayed,
                              "checkpoints": seen}))
        else:
            pause = None
            if arguments[2:] == ["pause"]:
                from tools.checks.process import CheckpointClient
                client = CheckpointClient.from_environment()
                done = []

                def pause(point):
                    if not done:
                        done.append(point)
                        client.checkpoint("recovering")

            diagnosis = recover(root, checkpoint=pause)
            print(json.dumps({"state": diagnosis.state, "operation": diagnosis.operation}))
    except LedgislateError as error:
        print(json.dumps({"error": error.code, "message": error.message}))
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
