#!/usr/bin/env python3
"""Preview or apply an external report through the installed public Python API.

The report is an assertion by its producer, never observed execution by this
script. Its exact UTF-8 text is retained as message evidence alongside the
declared files. File paths are relative to the report's directory unless absolute.
Copy this script anywhere; no source-tree imports or private state access occur.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import math
from pathlib import Path
import sys

from ledgislate.api.v1 import Conflict, InvalidRequest, Ledger, LedgislateError, StorageFailure


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise InvalidRequest(message)


def _fields(value, required, optional, where):
    if type(value) is not dict:
        raise InvalidRequest(f"{where} must be an object")
    if set(value) - required - optional or required - set(value):
        raise InvalidRequest(f"{where} has unknown or missing fields")


def _text(value, where, *, nonblank=True):
    if not isinstance(value, str) or (nonblank and not value.strip()):
        raise InvalidRequest(f"{where} must be a {'nonblank ' if nonblank else ''}string")
    return value


def read_report(path):
    """Read once: preserve precisely the report text that was validated."""
    def pairs(rows):
        result = {}
        for key, value in rows:
            if key in result:
                raise InvalidRequest(f"duplicate report field {key!r}")
            result[key] = value
        return result

    def nonfinite(value):
        raise InvalidRequest(f"nonfinite number {value!r} is not JSON")

    def number(value):
        result = float(value)
        return result if math.isfinite(result) else nonfinite(value)

    def unicode_text(value):
        if isinstance(value, str):
            value.encode("utf-8")  # Also rejects escaped lone surrogates.
        elif isinstance(value, dict):
            for key, item in value.items():
                unicode_text(key)
                unicode_text(item)
        elif isinstance(value, list):
            for item in value:
                unicode_text(item)

    try:
        text = path.read_bytes().decode("utf-8")
        report = json.loads(text, object_pairs_hook=pairs, parse_constant=nonfinite,
                            parse_float=number)
        unicode_text(report)
    except (UnicodeError, ValueError, RecursionError) as error:
        raise InvalidRequest(f"report must be valid UTF-8 JSON: {error}") from None
    return report, text


def import_batch(ledger, snapshot, report, text, base, request_id):
    _fields(report, {"schema", "run_id", "qualification_id", "candidate_id", "results"},
            {"fixture"}, "report")
    if type(report["schema"]) is not int or report["schema"] != 1:
        raise InvalidRequest("report schema must be integer 1")
    if "fixture" in report and type(report["fixture"]) is not bool:
        raise InvalidRequest("report.fixture must be boolean")
    run = _text(report["run_id"], "report.run_id")
    candidate = _text(report["candidate_id"], "report.candidate_id")
    if _text(report["qualification_id"], "report.qualification_id") != snapshot.id:
        raise InvalidRequest("report qualification does not match --qualification")
    if not snapshot.candidate.complete or snapshot.candidate.unknown_inputs:
        raise Conflict("cannot import a report while candidate inputs are unknown")
    if candidate != snapshot.candidate.id:
        raise Conflict("original report candidate does not match the inspected candidate")
    if type(report["results"]) is not list or not report["results"]:
        raise InvalidRequest("report.results must be a nonempty list")

    # Validate the entire report before constructing a batch or capturing anything.
    rows, seen = [], set()
    for index, row in enumerate(report["results"]):
        where = f"report.results[{index}]"
        _fields(row, {"gate_id", "epoch", "ticket_id", "outcome", "summary", "evidence"},
                set(), where)
        gate_id = _text(row["gate_id"], f"{where}.gate_id")
        if gate_id in seen:
            raise InvalidRequest(f"duplicate result gate {gate_id!r}")
        seen.add(gate_id)
        gate = snapshot.gate(gate_id)  # Exact lookup; no selectors or implicit targets.
        if type(row["epoch"]) is not int or row["epoch"] < 0:
            raise InvalidRequest(f"{where}.epoch must be a nonnegative integer")
        if row["epoch"] != gate.epoch:
            raise Conflict(f"original report epoch for {gate_id!r} is stale")
        _text(row["ticket_id"], f"{where}.ticket_id")
        _text(row["summary"], f"{where}.summary", nonblank=False)
        if row["outcome"] not in ("passed", "failed", "interrupted", "not_run"):
            raise InvalidRequest(f"{where}.outcome is unsupported")
        if type(row["evidence"]) is not list or not row["evidence"]:
            raise InvalidRequest(f"{where}.evidence must be a nonempty list")
        files = []
        for item in row["evidence"]:
            _fields(item, {"kind", "path"}, set(), f"{where}.evidence item")
            if item["kind"] != "file":
                raise InvalidRequest("report attachments must be files; list directory files explicitly")
            raw = Path(_text(item["path"], f"{where}.evidence path"))
            path = (raw if raw.is_absolute() else base / raw).resolve(strict=True)
            if not path.is_file():
                raise InvalidRequest(f"report attachment is not a regular file: {path}")
            if str(path) in files:
                raise InvalidRequest(f"duplicate report attachment: {path}")
            files.append(str(path))
        rows.append((row, files))

    batch = ledger.batch(request_id=request_id, expected={snapshot.id: snapshot.expected(seen)})
    for row, files in rows:
        batch.record(qualification=snapshot.id, gate=row["gate_id"], outcome=row["outcome"],
                     actor="temporary-report-import", files=files, messages=[text],
                     imported_run=run, imported_epoch=row["epoch"], imported_candidate=candidate)
    return batch


def main(argv=None):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--state-root", required=True)
    parser.add_argument("--qualification", required=True)
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--expected-preview")
    try:
        args = parser.parse_args(argv)
        if args.apply and not args.expected_preview:
            raise InvalidRequest("--apply requires --expected-preview from a prior dry run")
        if args.expected_preview is not None and not args.apply:
            raise InvalidRequest("--expected-preview requires --apply")
        report_path = args.report.resolve(strict=True)
        report, text = read_report(report_path)
        ledger = Ledger.open(args.state_root)
        snapshot = ledger.qualification(args.qualification).snapshot()
        batch = import_batch(ledger, snapshot, report, text, report_path.parent, args.request_id)
        preview = batch.preview()  # Reads and hashes; it does not stage evidence.
        output = {"schema": 1, "request": batch.request(), "preview": asdict(preview)}
        if args.apply:
            if preview.fingerprint != args.expected_preview:
                raise Conflict("reviewed preview changed; inspect a new dry run before applying")
            # The publication service checks again after capture and under its lock.
            output["receipt"] = asdict(batch.apply(expected_preview=args.expected_preview))
        print(json.dumps(output, ensure_ascii=True, indent=2))
        return 0
    except (LedgislateError, OSError, ValueError) as error:
        if not isinstance(error, LedgislateError):
            error = StorageFailure(str(error)) if isinstance(error, OSError) else InvalidRequest(str(error))
        print(json.dumps({"schema": 1, "error": {"code": error.code, "message": str(error)}},
                         ensure_ascii=True), file=sys.stderr)
        return 2 if error.code in {"invalid_request", "conflict", "not_ready", "unsupported_capability"} else 3


if __name__ == "__main__":
    raise SystemExit(main())
