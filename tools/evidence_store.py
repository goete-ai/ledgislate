"""Keep Ledgislate's own task evidence in a Ledgislate state root (task 21.01).

The store is a state root outside every checkout (default
~/.local/state/ledgislate/self, or LEDGISLATE_EVIDENCE_ROOT). Each piece of task
evidence is captured as owned directory or file evidence and a published
`representation` record ties it to its Queuetie task ID with its provenance:

  import   capture everything under verification/ once, as imported_report
  record   capture one task's evidence directory produced by new work
  show     list what the store holds for a task
  verify   compare the tracked verification/ tree with the imported manifests
  check    verify every generation, record and evidence object in the store
  backup   copy one complete reachable generation into a new state root

Records are published through the ordinary generation publisher with an
operation ID derived from the task and capture, so a repeated command replays.
Development tooling only: it imports the runtime's storage API, never the reverse.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ledgislate.domain.identity import (TypedID, canonical_json, digest_bytes, parse_canonical,
                                        parse_id)
from ledgislate.domain.records import Envelope, Record, RecordRef
from ledgislate.storage.evidence import (capture_directory, capture_file, directory_manifest,
                                         read_capture)
from ledgislate.storage.files import admit_root, create_root
from ledgislate.storage.publication import Batch, read_root
from ledgislate.storage.recovery import submit
from ledgislate.storage.snapshots import transactions

DEFAULT = Path.home() / ".local" / "state" / "ledgislate" / "self"


def store_path() -> Path:
    return Path(os.environ.get("LEDGISLATE_EVIDENCE_ROOT", DEFAULT))


def open_store(create: bool = False):
    path = store_path()
    if not path.exists():
        if not create:
            raise SystemExit(f"no evidence store at {path}; run 'import' or set "
                             "LEDGISLATE_EVIDENCE_ROOT")
        path.parent.mkdir(parents=True, exist_ok=True)
        return create_root(path, source_roots=(ROOT,))
    return admit_root(path, source_roots=(ROOT,))


def _ident(kind: str, *parts: str) -> TypedID:
    return TypedID(kind, hashlib.sha256("\0".join(parts).encode()).hexdigest()[:32])


def _publish(root, task: str, capture, origin: str, source: str, note: str) -> dict:
    body = {"task": task, "capture": str(capture.id), "kind": capture.kind,
            "object": str(capture.object), "size": capture.size, "origin": origin,
            "source": source, "note": note}
    operation = _ident("operation", "evidence", task, str(capture.object), origin)
    request = canonical_json(body)

    def build(head):
        record = Record("representation", f"evidence:{task}:{capture.object}", body,
                        (RecordRef("object", str(capture.object), capture.object),))
        return Batch(Envelope(1 if head is None else head.sequence + 1, operation,
                              digest_bytes(request), _ident("generation", str(operation)),
                              None if head is None else head.generation,
                              None if head is None else head.transaction, (record,)))

    receipt = submit(root, operation, request, build)
    return {**body, "generation": receipt.pointer.sequence, "replayed": receipt.replayed}


def _capture(root, task: str, path: Path, origin: str):
    capture = _ident("capture", task, str(path), origin)
    try:
        return read_capture(root, capture)
    except Exception:  # Not captured yet (or damaged): capture it now.
        pass
    if path.is_dir():
        return capture_directory(root, capture, path.resolve())
    return capture_file(root, capture, path.resolve(), allow_empty=True)


def records(root) -> list[dict]:
    rows = []
    for envelope in transactions(root):
        for record in envelope.records:
            if record.kind == "representation" and record.id.startswith("evidence:"):
                rows.append(record.fields)
    return rows


def _repository(source: Path) -> Path:
    top = subprocess.run(["git", "-C", str(source), "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True, check=True).stdout.strip()
    return Path(top).resolve()


def do_import(args) -> int:
    root = open_store(create=True)
    source = Path(args.source).resolve()
    repository = _repository(source)
    for entry in sorted(source.iterdir()):
        task = entry.stem if entry.is_file() else entry.name
        capture = _capture(root, task, entry, "imported_report")
        row = _publish(root, task, capture, "imported_report",
                       str(entry.relative_to(repository)),
                       "imported from the in-tree verification/ directory; not observed by "
                       "Ledgislate")
        print(json.dumps(row))
    return 0


def do_record(args) -> int:
    root = open_store(create=True)
    path = Path(args.path)
    if not path.is_absolute() or not path.exists():
        raise SystemExit("record takes an existing absolute path")
    # New work captures what is there now; identical content replays one record.
    from ledgislate.storage.ids import random_id
    capture = (capture_directory(root, random_id("capture"), path.resolve()) if path.is_dir()
               else capture_file(root, random_id("capture"), path.resolve(), allow_empty=True))
    existing = next((r for r in records(root) if r["task"] == args.task
                     and r["object"] == str(capture.object)), None)
    if existing is not None:
        # Identical content was already recorded; the new capture stays unreferenced.
        print(json.dumps({**existing, "replayed": True}))
        return 0
    print(json.dumps(_publish(root, args.task, capture, "development_evidence", str(path),
                              args.note or "development verification for this task")))
    return 0


def do_show(args) -> int:
    root = open_store()
    rows = [r for r in records(root) if r["task"] == args.task]
    print(json.dumps(rows, indent=2))
    return 0 if rows else 1


def _tracked(source: Path) -> dict[str, str]:
    repository = _repository(source)
    files = subprocess.run(["git", "-C", str(repository), "ls-files", "-z", "--",
                            str(source.relative_to(repository))],
                           capture_output=True, check=True).stdout.split(b"\0")
    digests = {}
    for name in filter(None, files):
        data = (repository / os.fsdecode(name)).read_bytes()
        digests[os.fsdecode(name)] = "sha256:" + hashlib.sha256(data).hexdigest()
    return digests


def do_verify(args) -> int:
    root = open_store()
    source = Path(args.source).resolve()
    repository = _repository(source)
    imported = {}
    for row in records(root):
        if row["origin"] != "imported_report":
            continue
        # The record names its capture, so any checkout of the tree can be compared.
        capture = read_capture(root, parse_id(row["capture"], "capture"))
        base = row["source"]
        if capture.kind == "directory":
            for path, kind, _, identity, _ in directory_manifest(root, capture)["entries"]:
                if kind == "file":
                    imported[f"{base}/{bytes.fromhex(path).decode()}"] = identity
        else:
            imported[base] = str(capture.object)
    tracked = _tracked(source)
    missing = sorted(set(tracked) - set(imported))
    different = sorted(p for p in tracked if p in imported and imported[p] != tracked[p])
    extra = sorted(set(imported) - set(tracked))
    report = {"tracked_files": len(tracked), "imported_files": len(imported),
              "matching": len(tracked) - len(missing) - len(different),
              "missing": missing, "different": different, "untracked_also_imported": extra,
              "store": str(store_path()), "generation": read_root(root).sequence}
    print(json.dumps(report, indent=2))
    return 0 if not missing and not different else 1


def do_check(args) -> int:
    from ledgislate.storage.snapshots import snapshot
    root = open_store()
    view = snapshot(root)
    report = {"generation": view.pointer.sequence if view.pointer else 0,
              "coherent": view.coherent, "pending": list(view.pending),
              "problems": [[p.kind, p.subject, p.name, p.detail] for p in view.problems],
              "evidence_records": len(records(root))}
    print(json.dumps(report, indent=2))
    return 0 if view.coherent and not view.pending else 1


def do_backup(args) -> int:
    """A complete, verified backup (17.04): records, captures, payloads and BACKUP.json."""
    import time
    from ledgislate.storage.backups import create_backup
    made = create_backup(open_store(), Path(args.destination).resolve(), now=int(time.time()))
    print(json.dumps({"backup": made["output"], "generation": made["source"]["generation"],
                      "files": made["files"]}))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    imports = commands.add_parser("import")
    imports.add_argument("--source", default=str(ROOT / "verification"))
    record = commands.add_parser("record")
    record.add_argument("task")
    record.add_argument("path")
    record.add_argument("--note")
    show = commands.add_parser("show")
    show.add_argument("task")
    verify = commands.add_parser("verify")
    verify.add_argument("--source", default=str(ROOT / "verification"))
    commands.add_parser("check")
    copy = commands.add_parser("backup")
    copy.add_argument("destination")
    args = parser.parse_args()
    return {"import": do_import, "record": do_record, "show": do_show,
            "verify": do_verify, "check": do_check, "backup": do_backup}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
