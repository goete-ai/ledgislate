"""Real outer runner for task 10.02 signal and publication-lock witnesses.

The request is test-owned data outside the candidate. The child under observation
uses explicit argv/environment, just as a direct public-boundary invocation does.
"""

import json
from pathlib import Path
import signal
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ledgislate.domain.executions import CapturePolicy, Command
from ledgislate.domain.identity import parse_id
from ledgislate.wiring import FileLedger


def main():
    request = json.loads(Path(sys.argv[1]).read_text())
    command = Command(tuple(request["argv"]))
    ledger = FileLedger()
    root = ledger.admit_root(request["root"])
    handlers = {number: signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)}
    run = ledger.run_candidate(
        root, parse_id(request["case"], "qualification"),
        parse_id(request["ticket"], "ticket"), command,
        destination=Path(request["destination"]),
        capture_policy=CapturePolicy(**request["policy"]))
    Path(request["result"]).write_text(json.dumps({
        "state": run.state, "returncode": run.returncode,
        "cancel_signal": run.cancel_signal,
        "handlers_restored": all(signal.getsignal(number) == handler
                                 for number, handler in handlers.items()),
    }))


if __name__ == "__main__":
    main()
