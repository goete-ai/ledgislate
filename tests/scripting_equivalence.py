"""Shared, real-filesystem fixtures for the task 09.06 adapter qualification.

Only identity entropy and clock ports are controlled. The fixture is created by
the real CLI; all mutations below use the ordinary FileLedger, batch services,
public Python builders, parser and publisher. This module is self-contained so
the exact same witnesses can be copied outside the checkout and run installed.
"""

from __future__ import annotations

from contextlib import contextmanager, redirect_stderr, redirect_stdout
from dataclasses import asdict, dataclass
import hashlib
import io
import json
import os
from pathlib import Path
from unittest import mock

from ledgislate.api import v1 as api
from ledgislate.cli import main as cli_main
from ledgislate.domain.errors import LedgislateError
from ledgislate.domain.identity import TypedID
from ledgislate.services import batches
from ledgislate.storage.publication import read_root
from ledgislate.wiring import FileLedger


INTERFACES = ("service", "python", "json")
CLOCK = 1_800_000_123
GATES = ("unit", "integration", "package", "sign", "smoke", "publish", "ordered")
CONSUMES = {"package": ("integration",), "sign": ("package",),
            "publish": ("package", "unit")}
REQUIRES = {"smoke": ("package",)}
POLICY = '''schema = 1
[inputs]
unknown_changes = "invalidate-required"
global_sets = []
[input_sets.source]
include = ["src/**"]
'''


def plain(value):
    """JSON representation only: retain every value, including exact IDs."""
    return json.loads(json.dumps(value, ensure_ascii=True,
                                 default=lambda item: {"$bytes": item.hex()}
                                 if isinstance(item, bytes) else _unsupported(item)))


def _unsupported(value):
    raise TypeError(f"cannot represent {type(value).__name__}")


@contextmanager
def fixed_sources(seed="qualification"):
    """Use identical ID/clock input streams without replacing any operations."""
    count = 0

    def identity(_engine, kind):
        nonlocal count
        count += 1
        digest = hashlib.sha256(f"09.06:{seed}:{count}:{kind}".encode()).hexdigest()
        return TypedID(kind, digest[:32])

    with mock.patch.object(FileLedger, "new_id", identity), \
            mock.patch.object(FileLedger, "now", return_value=CLOCK):
        yield


def catalogue(*, execution_only=False):
    rows = ["# Adapter equivalence fixture", "",
            "## Profile commit — Qualify a synthetic local candidate", "",
            '<!-- profile: ' + json.dumps({"id": "commit", "action": "git.commit",
                                            "gates": list(GATES)}) + ' -->', ""]
    for gate in GATES:
        fields = {"id": gate, "required": True, "inputs": {"mode": "candidate"},
                  "evidence": {"accept": (["execution"]
                                             if execution_only and gate == "integration"
                                             else ["message", "file"])}}
        if gate in ("smoke", "ordered"):
            fields["satisfaction"] = ["waiver", "not_applicable"]
        if gate in CONSUMES:
            fields["consumes"] = list(CONSUMES[gate])
        if gate in REQUIRES:
            fields["requires"] = list(REQUIRES[gate])
        if gate == "publish":
            fields["after"] = ["smoke"]
        if gate == "ordered":
            fields["after"] = ["integration"]
        rows += [f"- [ ] **{gate} — Synthetic {gate} obligation**", "",
                 '<!-- gate: ' + json.dumps(fields) + ' -->', ""]
    return "\n".join(rows)


def cli(*arguments, engine=None):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = cli_main([*map(str, arguments), "--json"],
                          ledger=FileLedger() if engine is None else engine)
    text = out.getvalue() if status in (0, 1) else err.getvalue()
    if not text:
        raise AssertionError((arguments, status, out.getvalue(), err.getvalue()))
    return status, json.loads(text)


@dataclass(frozen=True)
class Fixture:
    state: Path
    source: Path
    report: Path
    qualifications: tuple[str, ...]

    @property
    def case(self):
        return self.qualifications[0]

    @property
    def other(self):
        return self.qualifications[1]

    def snapshot(self, qualification=None):
        return api.Ledger.open(str(self.state)).qualification(
            qualification or self.case).snapshot()

    def request(self, request_id, *operations, expected=None):
        if expected is None:
            names = sorted({operation["qualification"] for operation in operations})
            expected = {name: self.snapshot(name).revision for name in names}
        return {"schema": 1, "request_id": request_id, "expected": expected,
                "operations": list(operations)}


def make_fixture(base, *, state_name="state", cases=2, execution_only=False):
    """Create public configuration, exact candidate bytes and real open cases."""
    base = Path(base)
    base.mkdir(parents=True, exist_ok=True)
    state, source = base / state_name, base / "source"
    (source / "src").mkdir(parents=True, exist_ok=True)
    (source / "src" / "app.py").write_bytes(b"synthetic candidate; never executed\n")
    report = base / "synthetic report.txt"
    report.write_bytes(b"Synthetic imported assertion, not an observed test execution.\n")
    config = base / "equivalence-gates.md"
    config.write_text(catalogue(execution_only=execution_only), encoding="utf-8")
    names = []
    with fixed_sources("fixture"):
        status, value = cli("init", "--state-root", state)
        if status:
            raise AssertionError(value)
        (state / "ledgislate.toml").write_text(POLICY, encoding="utf-8")
        for index in range(cases):
            status, value = cli("begin", "--state-root", state,
                                "--context", f"none:equivalence-{index}",
                                "--path", source, "--include", "src", "--catalogue", config,
                                "--profile", "commit", "--request-id", f"eq-begin-{index}")
            if status:
                raise AssertionError(value)
            names.append(value["result"]["qualification"])
    return Fixture(state, source, report, tuple(names))


def python_batch(ledger, request):
    """Submit the exact request using only the supported Python builder methods.

    Callers supply canonical protocol requests. Evidence order is deliberately
    preserved and asserted; this helper never edits private Batch state to make
    requests fit. Imports retain unknown candidates as unknown.
    """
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
        options = {"qualification": operation["qualification"],
                   "outcome": operation["outcome"], "actor": operation.get("actor", "script"),
                   "evidence": evidence, "files": files, "messages": messages}
        if operation["op"] == "finish":
            batch.finish(ticket=operation["ticket"], **options)
        else:
            imported = operation.get("import")
            if imported is not None:
                options.update(imported_run=imported["run"], imported_epoch=imported["epoch"])
                if "candidate" in imported:
                    options["imported_candidate"] = imported["candidate"]
            batch.record(gate=operation["gate"], **options)
    if batch.request() != request:
        raise AssertionError("The Python builder changed the submitted canonical request")
    return batch


class BoundaryError(LedgislateError):
    """A decoded CLI error, retaining its real category and publication facts."""

    def __init__(self, status, envelope):
        self.code = envelope["error"]["code"]
        self.exit_status = status
        self.publication = envelope["publication"]
        super().__init__(envelope["error"]["message"])


def dispatch(interface, state, request, *, preview=False, expected_preview=None):
    """Run an actual boundary and only align its receipt's representation."""
    state = Path(state)
    if interface == "service":
        engine = FileLedger()
        root = engine.admit_root(str(state))
        parsed = batches.parse_request(json.dumps(request).encode("utf-8"))
        if preview:
            effects, fingerprint, readiness = batches.preview(engine, root, parsed)
            return {"request_id": request["request_id"], "fingerprint": fingerprint,
                    "effects": batches.effects_json(effects),
                    "readiness": [{"qualification": q, "ready": ready,
                                   "not_ready": list(missing)} for q, ready, missing in readiness]}
        effects, fingerprint, publication = batches.apply(
            engine, root, parsed, expected_preview=expected_preview)
        return plain({"request_id": request["request_id"], "state": publication["state"],
                "generation": publication["generation"], "sequence": publication["sequence"],
                "fingerprint": fingerprint, "effects": batches.effects_json(effects),
                "bindings": publication["receipt"]["bindings"]})
    if interface == "python":
        batch = python_batch(api.Ledger.open(str(state)), request)
        value = batch.preview() if preview else batch.apply(expected_preview=expected_preview)
        result = plain(asdict(value))
        if preview:
            result["request_id"] = request["request_id"]
        return result
    if interface != "json":
        raise AssertionError(f"unknown qualification interface: {interface}")
    path = state.parent / (state.name + "-request.json")
    path.write_text(json.dumps(request, ensure_ascii=True), encoding="utf-8")
    arguments = ["apply", "--state-root", str(state), "--request", str(path)]
    if preview:
        arguments.append("--preview")
    if expected_preview is not None:
        arguments += ["--expected-preview", expected_preview]
    status, value = cli(*arguments)
    if status:
        raise BoundaryError(status, value)
    result = {key: value for key, value in value["result"].items() if key != "applied"}
    if not preview:
        result.update({key: value["publication"][key] for key in ("generation", "sequence")})
    return result


def tree_digest(root):
    result = {}
    for path in sorted(Path(root).rglob("*")):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[name] = ("symlink", os.readlink(path))
        elif path.is_file():
            result[name] = ("file", path.stat().st_mode & 0o777,
                            hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            result[name] = ("directory", path.stat().st_mode & 0o777)
    return result


def observe(state):
    """Read complete persistent and public state; never hide generated identities."""
    engine = FileLedger()
    root = engine.admit_root(str(state))
    book = engine.load_cases(root)
    ledger = api.Ledger.open(str(state))
    captures = sorted({item.capture for case in book.cases for row in case.evidence
                       for item in row.evidence})
    return {"book": plain(asdict(book)), "root": plain(asdict(read_root(root))),
            "snapshots": [plain(asdict(ledger.qualification(str(case.id)).snapshot()))
                          for case in book.cases],
            "histories": [plain([asdict(row) for row in ledger.qualification(str(case.id)).history()])
                          for case in book.cases],
            "evidence": {capture: {"inspection": engine.inspect_evidence(root, (capture,))[capture],
                                    "digest": engine.evidence_object(root, capture)}
                         for capture in captures}}


def record(qualification, gate, *, outcome="passed", message=None, imported=None):
    row = {"op": "record", "qualification": qualification, "gate": gate,
           "outcome": outcome, "actor": "equivalence-script",
           "evidence": [] if message is None else [{"message": message}]}
    if imported is not None:
        row["import"] = imported
    return row


def reset(qualification, *gates, reason="Requalify exact obligations", epochs=None):
    row = {"op": "reset", "qualification": qualification, "gates": list(gates), "reason": reason}
    if epochs:
        row["expected_epochs"] = epochs
    return row
