"""Keep Ledgislate's own task evidence in a Ledgislate state root (tasks 21.01, 27.06).

The store is a state root outside every checkout (default
~/.local/state/ledgislate/self, or LEDGISLATE_EVIDENCE_ROOT). Since 27.06 every
piece of evidence is held by a case, so retention can age and reclaim it
(doc/run-evidence.md):

  record   one development run of a task: a case in context none:task-TASK with
           its captures (run/captures) and a summary (run/summary), then closed;
           the run is identified by everything it asserts, or by --run ID
  import   historical evidence (the in-tree verification/ directory, once):
           closed cases whose results keep imported_report provenance
  adopt    reclassify records published before 27.06, which no case held, into
           closed import cases that reference the same captures; nothing is
           rewritten or recaptured
  show     list the runs and records the store holds for a task
  verify   compare the tracked verification/ tree with the imported evidence
  check    verify every generation, record and evidence object in the store
  backup   copy one complete reachable generation into a new state root

Each step has a request ID derived from the run, so a repeated or interrupted
command replays instead of duplicating records. Cases use the `run` profile of
tools/self/GATES.md; its gates declare the `summary` and `bulky` retention
classes that tools/self/ledgislate.toml defines.
Development tooling only: it drives the public CLI and storage API, never the reverse.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ledgislate.domain.identity import TypedID, canonical_json, parse_id
from ledgislate.storage.evidence import directory_manifest, read_capture
from ledgislate.storage.files import admit_root, create_root
from ledgislate.storage.publication import read_root
from ledgislate.storage.snapshots import transactions

DEFAULT = Path.home() / ".local" / "state" / "ledgislate" / "self"
CATALOGUE = ROOT / "tools" / "self" / "GATES.md"
OUTCOMES = ("passed", "failed", "interrupted", "not_run")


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


def cli(*argv: str) -> dict:
    """Run one public CLI command against the store; its result, or exit on refusal."""
    from ledgislate.wiring import main
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = main([*argv, "--state-root", str(store_path()), "--json"])
    text = out.getvalue() or err.getvalue()
    value = json.loads(text) if text.strip() else {}
    if status not in (0, 1):
        raise SystemExit(f"ledgislate {' '.join(argv[:2])} failed: "
                         f"{value.get('error', {}).get('message', text)}")
    return value.get("result", value)


def tree_digest(path: Path) -> str:
    """A digest of a file's bytes, or of a directory's names and bytes, in chunks."""
    hasher = hashlib.sha256()
    paths = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
    for item in paths:
        hasher.update(str(item.relative_to(path) if item != path else "").encode() + b"\0")
        with open(item, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                hasher.update(chunk)
        hasher.update(b"\0")
    return hasher.hexdigest()


def _case(context: str, case: str):
    return next((c for c in cli("cases", "--context", context, "--archived")["cases"]
                 if c["id"] == case), None)


def _open(run: str, case: str, context: str, identity: dict) -> None:
    """Begin the run's case over a one-file identity candidate (27.05, gap E)."""
    with tempfile.TemporaryDirectory(prefix="ledgislate-identity-") as folder:
        Path(folder, "identity.json").write_bytes(canonical_json(identity))
        cli("begin", "--profile", "run", "--catalogue", str(CATALOGUE), "--context", context,
            "--path", folder, "--include", "identity.json", "--qualification", case,
            "--request-id", f"{run}:begin")


def _object(capture: str) -> str:
    return str(read_capture(open_store(), parse_id(capture, "capture")).object)


def record_run(task: str, path: Path, *, outcome: str, note: str, origin: str,
               source: str | None = None, import_run: str | None = None,
               name: str | None = None) -> dict:
    """One run as one closed case; repeating it (or resuming it) replays every step.

    A run is identified by everything it asserts (29.02): the task, origin,
    source, content, outcome and note, so recording the same content with a
    different outcome or note is a new run, never a replay of the earlier one.
    `name` identifies the run by the caller's own run ID instead: repeating it
    with the same assertion replays, and with a different one is refused.
    """
    digest = tree_digest(path)
    source = source or str(path)
    context = f"none:{'import' if import_run else 'task'}-{task}"
    asserted = {"task": task, "origin": origin, "source": source, "outcome": outcome,
                "note": note}
    summary = json.dumps({**asserted, "content": digest,
                          **({"run": name} if name is not None else {})}, sort_keys=True)
    if name is not None:
        run = _ident("operation", "named-run", task, name).value
    else:
        run = _ident("operation", "run", task, origin, source, digest, outcome, note).value
        # Before 29.02 a run omitted its outcome and note; such a run replays
        # only when it asserted exactly this, and is otherwise left alone.
        legacy = _ident("operation", "run", task, origin, source, digest).value
        prior = _case(context, str(_ident("qualification", "run", legacy)))
        if (prior is not None and prior["state"] != "open"
                and _summary(prior["id"]) == json.dumps(asserted, sort_keys=True)):
            run = legacy
    case = str(_ident("qualification", "run", run))
    known = _case(context, case)
    if known is None or known["state"] == "open":
        _open(run, case, context, {"task": task, "origin": origin, "content": digest,
                                   "source": source, "outcome": outcome, "note": note,
                                   **({"run": name} if name is not None else {})})
        imported = ("--import-run", import_run, "--actor", "importer") if import_run else ()
        kind = "--directory" if path.is_dir() else "--file"
        captured = cli("record", "--qualification", case, "--gate", "run/captures",
                       "--outcome", outcome, kind, str(path.resolve()), *imported,
                       "--request-id", f"{run}:captures")
        cli("record", "--qualification", case, "--gate", "run/summary", "--outcome", outcome,
            "--message", summary, *imported, "--request-id", f"{run}:summary")
        cli("close", "--qualification", case, "--reason", f"{origin} recorded",
            "--request-id", f"{run}:close")
        capture = captured["evidence"][0]
    else:
        # A derived run's identity is its assertion; a named run's is only its name.
        if name is not None and _summary(case) != summary:
            raise SystemExit(f"run {name} of task {task} already recorded a different "
                             "assertion; use a new run ID")
        capture = _captures(case)[0]
    return {"task": task, "qualification": case, "capture": capture, "object": _object(capture),
            "kind": "directory" if path.is_dir() else "file", "origin": origin,
            "source": source, "outcome": outcome, "replayed": known is not None
            and known["state"] != "open", **({"run": name} if name is not None else {})}


def _summary(case: str) -> str | None:
    """The run/summary message a run's case recorded, as text."""
    from ledgislate.storage.representations import read_object
    root = open_store()
    found = _book().get(parse_id(case, "qualification"))
    results = {r.id: r.gate_id for r in found.qualification.results}
    for row in found.evidence:
        if results.get(row.result_id) == "run/summary":
            for item in row.evidence:
                data = read_object(root, read_capture(root, parse_id(item.capture,
                                                                     "capture")).object)
                return None if data is None else data.decode()
    return None


def _captures(case: str) -> list[str]:
    """The run/captures evidence of a run's case, in recorded order."""
    book = _book()
    found = book.get(parse_id(case, "qualification"))
    results = {r.id: r.gate_id for r in found.qualification.results}
    return [item.capture for row in found.evidence if results.get(row.result_id) == "run/captures"
            for item in row.evidence]


def _book():
    from ledgislate.wiring import FileLedger
    engine = FileLedger()
    return engine.load_cases(engine.admit_root(str(store_path())))


def records(root) -> list[dict]:
    """Records published before 27.06: case-less, so never reclaimed until adopted."""
    rows = []
    for envelope in transactions(root):
        for record in envelope.records:
            if record.kind == "representation" and record.id.startswith("evidence:"):
                rows.append(record.fields)
    return rows


def runs(task: str | None = None) -> list[dict]:
    """Every run, import and adopted record held by a case, oldest first."""
    rows = []
    cases = sorted(_book().cases, key=lambda c: (int(dict(c.closing).get("closed_at", 0)),
                                                 str(c.id)))
    for case in cases:
        if not case.context.startswith(("none:task-", "none:import-", "none:legacy-")):
            continue
        task_of = case.context.split("-", 1)[1]
        if task is not None and task_of != task:
            continue
        results = {r.id: r for r in case.qualification.results}
        captures = [item.capture for row in case.evidence
                    if results[row.result_id].gate_id == "run/captures" for item in row.evidence]
        outcome = next((r.outcome for r in case.qualification.results), None)
        rows += [{"task": task_of, "qualification": str(case.id), "capture": capture,
                  "state": case.state, "outcome": outcome,
                  "origin": {"none:task": "development_evidence", "none:import": "imported_report",
                             "none:legacy": "adopted"}[case.context.split("-", 1)[0]]}
                 for capture in captures]
    return rows


def _repository(source: Path) -> Path:
    top = subprocess.run(["git", "-C", str(source), "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True, check=True).stdout.strip()
    return Path(top).resolve()


def do_import(args) -> int:
    open_store(create=True)
    source = Path(args.source).resolve()
    repository = _repository(source)
    for entry in sorted(source.iterdir()):
        task = entry.stem if entry.is_file() else entry.name
        # The original runs are unknown: the import is named, never a fresh execution.
        print(json.dumps(record_run(
            task, entry, outcome="not_run", origin="imported_report",
            source=str(entry.relative_to(repository)), import_run="verification-tree",
            note="imported from the in-tree verification/ directory; not observed by "
                 "Ledgislate, and its original outcome was not recorded")))
    return 0


def do_record(args) -> int:
    open_store(create=True)
    path = Path(args.path)
    if not path.is_absolute() or not path.exists():
        raise SystemExit("record takes an existing absolute path")
    # New work captures what is there now; an identical assertion replays its run.
    print(json.dumps(record_run(args.task, path, outcome=args.outcome,
                                note=args.note or "development verification for this task",
                                origin="development_evidence", name=args.run)))
    return 0


def do_adopt(args) -> int:
    """Hold every pre-27.06 record in a closed import case, referencing its capture."""
    root = open_store()
    adopted = []
    for row in records(root):
        run = _ident("operation", "adopt", row["task"], row["capture"]).value
        case = str(_ident("qualification", "adopt", run))
        context = f"none:legacy-{row['task']}"
        known = _case(context, case)
        if known is None or known["state"] == "open":
            _open(run, case, context, {"task": row["task"], "adopted": row["capture"],
                                       "origin": row["origin"], "source": row["source"]})
            # The batch publishes both records at once (28.05). If an earlier
            # attempt published it and stopped before closing, the case already
            # holds the capture: rebuilding the request from the advanced
            # revision would change its body, so continue to closure instead.
            if row["capture"] not in _captures(case):
                _adopt(case, run, row)
            cli("close", "--qualification", case, "--reason", "adopted pre-27.06 record",
                "--request-id", f"{run}:close")
        adopted.append({"task": row["task"], "capture": row["capture"], "qualification": case,
                        "replayed": known is not None and known["state"] != "open"})
    print(json.dumps(adopted, indent=2))
    return 0


def _adopt(case: str, run: str, row: dict) -> None:
    """Record one pre-27.06 record's capture and summary in its case, in one batch."""
    status = cli("status", "--qualification", case)
    request = {"schema": 1, "request_id": f"{run}:adopt",
               "expected": {case: status["revision"]},
               "operations": [{
                   "op": "record", "qualification": case, "gate": "run/captures",
                   # The record kept no outcome: nothing was observed, never a pass.
                   "outcome": "not_run", "actor": "adopt",
                   "evidence": [{"capture": row["capture"], "kind": row["kind"]}],
                   **({"import": {"run": f"legacy:{row['task']}", "epoch": 0}}
                      if row["origin"] == "imported_report" else {})}, {
                   "op": "record", "qualification": case, "gate": "run/summary",
                   "outcome": "not_run", "actor": "adopt",
                   "evidence": [{"message": json.dumps(
                       {"adopted": row["capture"], "origin": row["origin"],
                        "source": row["source"], "note": row["note"]},
                       sort_keys=True)}]}]}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
        json.dump(request, handle)
    try:
        cli("apply", "--request", handle.name)
    finally:
        os.unlink(handle.name)


def do_show(args) -> int:
    open_store()
    rows = runs(args.task)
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
    rows = [row for row in records(root) if row["origin"] == "imported_report"]
    rows += _imports()
    for row in rows:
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


def _imports() -> list[dict]:
    """Imported evidence held by import cases, with the source its summary names."""
    from ledgislate.storage.representations import read_object
    root = open_store()
    found = []
    for case in _book().cases:
        if not case.context.startswith("none:import-"):
            continue
        gates = {r.id: r.gate_id for r in case.qualification.results}
        by_gate: dict[str, list] = {}
        for row in case.evidence:
            by_gate.setdefault(gates[row.result_id], []).extend(row.evidence)
        summary = by_gate["run/summary"][0]
        record = read_capture(root, parse_id(summary.capture, "capture"))
        source = json.loads(read_object(root, record.object))["source"]
        found += [{"capture": item.capture, "source": source}
                  for item in by_gate.get("run/captures", [])]
    return found


def do_check(args) -> int:
    from ledgislate.storage.snapshots import snapshot
    root = open_store()
    view = snapshot(root)
    report = {"generation": view.pointer.sequence if view.pointer else 0,
              "coherent": view.coherent, "pending": list(view.pending),
              "problems": [[p.kind, p.subject, p.name, p.detail] for p in view.problems],
              "legacy_records": len(records(root)), "runs": len(runs())}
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
    record.add_argument("--outcome", choices=OUTCOMES, default="passed")
    record.add_argument("--run", help="identify the run by this ID instead of by what it "
                        "asserts; repeating it with a different assertion is refused")
    commands.add_parser("adopt")
    show = commands.add_parser("show")
    show.add_argument("task")
    verify = commands.add_parser("verify")
    verify.add_argument("--source", default=str(ROOT / "verification"))
    commands.add_parser("check")
    copy = commands.add_parser("backup")
    copy.add_argument("destination")
    args = parser.parse_args()
    return {"import": do_import, "record": do_record, "adopt": do_adopt, "show": do_show,
            "verify": do_verify, "check": do_check, "backup": do_backup}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
