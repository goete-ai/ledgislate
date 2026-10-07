"""Real-process batch client with explicit publication/recovery fault seams.

The parent supplies an ordinary schema-1 request. The JSON path runs the CLI;
the Python path rebuilds the same request with the supported Batch methods.
Only the writer-entry barrier and existing publication checkpoints are injected:
validation, evidence acquisition, publication and receipt retrieval are real.
"""

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import signal
import sys
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from ledgislate.cli import main as cli_main
from ledgislate.domain.errors import LedgislateError
from ledgislate.storage import cases as case_storage
from ledgislate.storage.files import admit_root
from ledgislate.storage.recovery import recover
from ledgislate.wiring import FileLedger
from tools.checks.process import CheckpointClient


def python_batch(ledger, request):
    """Build through public methods, retaining the protocol's canonical body."""
    batch = ledger.batch(request_id=request["request_id"], expected=request["expected"])
    for operation in request["operations"]:
        if operation["op"] == "reset":
            batch.reset(qualification=operation["qualification"], gates=operation["gates"],
                        reason=operation["reason"],
                        expected_epochs=operation.get("expected_epochs"))
            continue
        evidence, files, messages = [], [], []
        for item in operation.get("evidence", []):
            if "file" in item:
                files.append(item["file"])
            elif "message" in item:
                messages.append(item["message"])
            else:
                evidence.append(api.EvidenceHandle(item["capture"], item["kind"],
                                                    item.get("availability", "owned_original")))
        arguments = {"qualification": operation["qualification"],
                     "outcome": operation["outcome"], "evidence": evidence,
                     "files": files, "messages": messages,
                     "actor": operation.get("actor", "script")}
        if operation["op"] == "finish":
            batch.finish(ticket=operation["ticket"], **arguments)
        else:
            imported = operation.get("import")
            if imported is not None:
                arguments.update(imported_run=imported["run"], imported_epoch=imported["epoch"])
            batch.record(gate=operation["gate"], **arguments)
    # Test callers construct canonical requests with Batch.request(); a worker
    # must not change their bodies on the way through the other public surface.
    if batch.request() != request:
        raise AssertionError("Python worker changed the submitted request body")
    return batch


def main(arguments):
    parser = argparse.ArgumentParser()
    parser.add_argument("state")
    parser.add_argument("action", choices=("apply", "recover"))
    parser.add_argument("--request")
    parser.add_argument("--interface", choices=("json", "python"), default="json")
    parser.add_argument("--pause", action="append", default=[])
    parser.add_argument("--kill")
    args = parser.parse_args(arguments)
    client = CheckpointClient.from_environment(timeout=60) if args.pause else None

    def checkpoint(point):
        if point == args.kill:
            os.kill(os.getpid(), signal.SIGKILL)
        if point in args.pause:
            client.checkpoint(point)

    class ControlledLedger(FileLedger):
        def transact(self, *arguments, **options):
            # Both competitors have finished acquiring request inputs, and have
            # not acquired the writer lock. The parent determines publication
            # order after witnessing both clients at this boundary.
            checkpoint("before-transaction")
            return super().transact(*arguments, **options)

    original_submit = case_storage.submit

    def controlled_submit(*arguments, **options):
        previous = options.get("checkpoint")

        def hit(point):
            if previous is not None:
                previous(point)
            checkpoint(point)

        return original_submit(*arguments, **{**options, "checkpoint": hit})

    try:
        if args.action == "recover":
            diagnosis = recover(admit_root(args.state), checkpoint=checkpoint)
            print(json.dumps({"state": diagnosis.state, "operation": diagnosis.operation}))
            return 0
        if args.request is None:
            parser.error("apply needs --request")
        engine = ControlledLedger()
        with mock.patch.object(case_storage, "submit", controlled_submit):
            if args.interface == "json":
                return cli_main(["apply", "--request", args.request,
                                 "--state-root", args.state, "--json"], ledger=engine)
            ledger = api.Ledger.open(args.state)
            object.__setattr__(ledger, "_engine", engine)
            request = json.loads(Path(args.request).read_bytes())
            receipt = python_batch(ledger, request).apply()
            print(json.dumps({"result": asdict(receipt),
                              "publication": {"state": receipt.state,
                                              "generation": receipt.generation,
                                              "sequence": receipt.sequence}}))
            return 0
    except LedgislateError as error:
        print(json.dumps({"error": {"code": error.code, "message": error.message}}))
        return 2
    finally:
        if client is not None:
            client.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
