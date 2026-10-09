"""Installed public clients qualifying G09.1, without private product imports.

Each interface imports 64 synthetic reports across two qualifications in one
publication, selectively resets exact gates, and rejects a mixed ten-operation
request whose first nine operations are independently valid. All fixture setup
uses ordinary CLI commands and documented configuration. The synthetic imported
assertions are never represented as locally observed test execution.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import asdict
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import ledgislate.api.v1 as api


CHECKS = tuple(f"check/{number:02}" for number in range(28))
GATES = (*CHECKS, "bundle/package", "bundle/sign", "bundle/publish", "review/diff")
CONSUMES = {"bundle/package": ("check/00",), "bundle/sign": ("bundle/package",),
            "bundle/publish": ("bundle/package", "check/01")}
POLICY = '''schema = 1
[inputs]
unknown_changes = "invalidate-required"
global_sets = []
[input_sets.source]
include = ["src/**"]
'''
INTERFACE: str
COMMAND_LOG: Path | None = None


def encoded(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def digest(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def plain(value):
    return json.loads(json.dumps(value))


def tree_digest(root):
    """Observational byte/mode witnesses; no state format is interpreted."""
    result = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[name] = ("symlink", os.readlink(path))
        elif path.is_file():
            result[name] = ("file", path.stat().st_mode & 0o777,
                            hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            result[name] = ("directory", path.stat().st_mode & 0o777)
    return result


def catalogue():
    rows = ["# Scripting gate fixture", "",
            "## Profile commit — Qualify synthetic imported claims", "",
            '<!-- profile: ' + json.dumps({"id": "commit", "action": "git.commit",
                                            "gates": list(GATES)}) + ' -->', ""]
    for gate in GATES:
        fields = {"id": gate, "required": True, "inputs": {"mode": "candidate"},
                  "evidence": {"accept": ["file"]}}
        if gate in CONSUMES:
            fields["consumes"] = list(CONSUMES[gate])
        rows += [f"- [ ] **{gate} — Synthetic report obligation**", "",
                 '<!-- gate: ' + json.dumps(fields) + ' -->', ""]
    return "\n".join(rows)


def installed_runtime(expected, forbidden):
    """Bind the installed product to all tested source bytes, including origins."""
    distribution = metadata.distribution("ledgislate")
    direct_url = json.loads(distribution.read_text("direct_url.json") or "{}")
    if direct_url.get("dir_info", {}).get("editable", False):
        raise AssertionError("Scripting gate requires a non-editable installation")
    recorded = {str(path) for path in distribution.files or ()
                if str(path).startswith("ledgislate/") and str(path).endswith(".py")}
    if recorded != set(expected):
        raise AssertionError(f"Installed/source Python inventories differ: "
                             f"{sorted(recorded ^ set(expected))}")
    runtime = {}
    for name, identity in expected.items():
        path = Path(distribution.locate_file(name)).resolve()
        if any(path == root or root in path.parents for root in forbidden):
            raise AssertionError(f"Product resolves inside the caller/checkout: {path}")
        if digest(path.read_bytes()) != identity:
            raise AssertionError(f"Installed product differs from tested source: {name}")
        runtime[name] = path
    package = runtime["ledgislate/__init__.py"].parent
    if {path.resolve() for path in package.rglob("*.py")} != set(runtime.values()):
        raise AssertionError("Installed package has missing or unrecorded source files")
    for name, module in sys.modules.items():
        if name == "ledgislate" or name.startswith("ledgislate."):
            filename = getattr(module, "__file__", None)
            if filename is None or Path(filename).resolve() not in runtime.values():
                raise AssertionError(f"Product module escaped the verified installation: {name}")
    return {"version": distribution.version, "api_origin": str(Path(api.__file__).resolve()),
            "runtime_files": len(runtime), "runtime_inventory": digest(encoded(expected))}


class WholeRequests(unittest.TestCase):
    def trace(self, stage, **facts):
        print(json.dumps({"scripting_gate": {"interface": INTERFACE, "stage": stage,
                                              **facts}}, sort_keys=True), flush=True)

    def cli(self, *arguments, expected=0, input_text=None):
        argv = [sys.executable, "-I", "-B", "-m", "ledgislate", *map(str, arguments),
                "--state-root", str(self.state), "--json"]
        run = subprocess.run(argv, cwd=self.caller, env=self.environment, input=input_text,
                             capture_output=True, text=True, timeout=60)
        row = {"interface": INTERFACE, "scenario": self._testMethodName,
               "argv": argv, "cwd": str(self.caller),
               "expected_exit_status": expected, "exit_status": run.returncode,
               "stdout": digest(run.stdout.encode()), "stderr": digest(run.stderr.encode())}
        if input_text is not None:
            row["stdin"] = digest(input_text.encode("utf-8"))
        if run.stderr:
            row["stderr_excerpt"] = run.stderr[:1000]
        if COMMAND_LOG is not None:
            with COMMAND_LOG.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, ensure_ascii=True, sort_keys=True) + "\n")
        self.assertEqual(run.returncode, expected, (argv, run.stdout, run.stderr))
        self.assertNotIn("Traceback", run.stderr)
        stream = run.stdout if expected in (0, 1) else run.stderr
        self.assertEqual(len(stream.splitlines()), 1, stream)
        self.assertEqual(run.stderr if expected in (0, 1) else run.stdout, "")
        return json.loads(stream)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix=f"scripting gate {INTERFACE} ")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.state = self.base / "state"
        self.source = self.base / "source"
        (self.source / "src").mkdir(parents=True)
        (self.source / "src/app.py").write_bytes(
            b"raise RuntimeError('candidate bytes must never be executed')\n")
        self.caller = self.base / "unrelated caller"
        self.caller.mkdir()
        self.environment = {key: value for key, value in os.environ.items()
                            if key in ("PATH", "SYSTEMROOT", "WINDIR", "TMPDIR", "TEMP",
                                       "TMP", "LANG", "LC_ALL", "TZ")}
        self.environment["HOME"] = str(self.base / "empty home")
        Path(self.environment["HOME"]).mkdir()
        self.cli("init")
        (self.state / "ledgislate.toml").write_text(POLICY, encoding="utf-8")
        gates = self.base / "gates.md"
        gates.write_text(catalogue(), encoding="utf-8")
        self.qualifications = []
        for number in range(2):
            result = self.cli("begin", "--context", f"none:scripting-gate-{number}",
                              "--path", self.source, "--include", "src", "--catalogue", gates,
                              "--profile", "commit", "--no-select", "--request-id",
                              f"gate-begin-{number}")
            self.qualifications.append(result["result"]["qualification"])
            self.sequence = result["publication"]["sequence"]
        self.ledger = api.Ledger.open(str(self.state))
        self.incoming = self.base / "incoming synthetic reports"
        self.incoming.mkdir()
        self.input_bytes = {}
        self.input_identities = {}

    def snapshots(self):
        return {name: self.ledger.qualification(name).snapshot() for name in self.qualifications}

    def observe(self):
        return (self.snapshots(), self.ledger.cases(),
                {name: self.ledger.qualification(name).history() for name in self.qualifications})

    def batch(self, request):
        batch = self.ledger.batch(request_id=request["request_id"], expected=request["expected"])
        for operation in request["operations"]:
            if operation["op"] == "reset":
                batch.reset(qualification=operation["qualification"], gates=operation["gates"],
                            reason=operation["reason"], expected_epochs=operation["expected_epochs"])
                continue
            options = {"qualification": operation["qualification"], "gate": operation["gate"],
                       "outcome": operation["outcome"], "actor": operation["actor"],
                       "files": [row["file"] for row in operation["evidence"] if "file" in row],
                       "messages": [row["message"] for row in operation["evidence"]
                                    if "message" in row],
                       "evidence": [api.EvidenceHandle(row["capture"], row["kind"],
                                                       row["availability"])
                                    for row in operation["evidence"] if "capture" in row]}
            if "import" in operation:
                claim = operation["import"]
                options.update(imported_run=claim["run"], imported_epoch=claim["epoch"],
                               imported_candidate=claim["candidate"])
            batch.record(**options)
        self.assertEqual(batch.request(), request, "Python builder altered the exact request")
        return batch

    def dispatch(self, request, *, preview=False, fingerprint=None, interface=None,
                 error=None, transport="stdin"):
        interface = interface or INTERFACE
        if interface == "python":
            try:
                batch = self.batch(request)
                value = batch.preview() if preview else batch.apply(expected_preview=fingerprint)
            except api.LedgislateError as failure:
                if error is None:
                    raise
                self.assertEqual(failure.code, error)
                self.trace("expected_rejection", request_id=request["request_id"],
                           mode="preview" if preview else "apply", boundary=interface,
                           request=digest(encoded(request)), code=failure.code,
                           message=failure.message)
                return
            self.assertIsNone(error, f"Expected {error}, but the Python request succeeded")
            result = plain(asdict(value))
            if preview:
                result["request_id"] = request["request_id"]
            return result
        self.assertEqual(interface, "json")
        arguments = ["apply", "--request", "-"]
        input_text = encoded(request).decode("utf-8")
        if transport == "file":
            path = self.caller / "reviewed-request.json"
            path.write_text(input_text, encoding="utf-8")
            arguments[-1] = str(path)
            input_text = None
        if preview:
            arguments.append("--preview")
        if fingerprint is not None:
            arguments += ["--expected-preview", fingerprint]
        value = self.cli(*arguments, expected=2 if error else 0, input_text=input_text)
        if error:
            self.assertEqual(value["error"]["code"], error)
            self.assertIsNone(value["result"])
            self.trace("expected_rejection", request_id=request["request_id"],
                       mode="preview" if preview else "apply", boundary=interface,
                       request=digest(encoded(request)), code=error,
                       message=value["error"]["message"], publication=value["publication"])
            return
        result = {key: field for key, field in value["result"].items() if key != "applied"}
        if not preview:
            result.update({key: value["publication"][key] for key in ("generation", "sequence")})
        return result

    def make_request(self, identity, operations, snapshots=None):
        snapshots = self.snapshots() if snapshots is None else snapshots
        touched = {}
        for row in operations:
            touched.setdefault(row["qualification"], set()).update(
                row["gates"] if row["op"] == "reset" else (row["gate"],))
        return {"schema": 1, "request_id": identity,
                "expected": {name: snapshots[name].expected(sorted(gates))
                             for name, gates in touched.items()}, "operations": operations}

    def import_request(self, snapshots):
        operations = []
        for number, (name, snapshot) in enumerate(snapshots.items()):
            for gate in GATES:
                path = self.incoming / f"case-{number}-{gate.replace('/', '-')}.log"
                report = {"fixture": True, "qualification": name, "gate": gate,
                          "candidate": snapshot.candidate.id, "epoch": snapshot.gate(gate).epoch,
                          "run": f"synthetic-external-run-{number}",
                          "assertion": "passed; imported claim, not observed execution"}
                raw = encoded(report) + b"\n"
                path.write_bytes(raw)
                self.input_bytes[path] = raw
                self.input_identities[path.name] = digest(raw)
                operations.append({"op": "record", "qualification": name, "gate": gate,
                                   "outcome": "passed", "actor": "scripting-gate-import",
                                   "evidence": [{"file": str(path)}],
                                   "import": {"run": report["run"], "candidate": report["candidate"],
                                              "epoch": report["epoch"]}})
        return self.make_request("gate-many-import", operations, snapshots)

    def assert_bindings(self, receipt, before, after, request):
        self.assertEqual({row["qualification"] for row in receipt["bindings"]},
                         set(request["expected"]))
        for binding in receipt["bindings"]:
            name = binding["qualification"]
            old, new = before[name], after[name]
            self.assertEqual((binding["before_revision"], binding["revision"]),
                             (old.revision, new.revision))
            self.assertEqual((binding["candidate_id"], binding["candidate_epoch"],
                              binding["policy_revision"], binding["policy_epoch"],
                              binding["population_revision"]),
                             (old.candidate.id, old.candidate_epoch, old.policy,
                              old.policy_epoch, old.population_revision))
            self.assertEqual({row["gate"] for row in binding["gates"]},
                             set(request["expected"][name]["gates"]))
            for row in binding["gates"]:
                was, now = old.gate(row["gate"]), new.gate(row["gate"])
                self.assertEqual((row["before_epoch"], row["epoch"],
                                  row["before_revision"], row["revision"]),
                                 (was.epoch, now.epoch, was.revision, now.revision))

    def test_integrated_whole_request_workflow(self):
        initial_tree, source_tree = tree_digest(self.state), tree_digest(self.source)
        initial = self.snapshots()
        initial_observation = self.observe()
        self.assertEqual(tree_digest(self.state), initial_tree)
        self.assertFalse(any(case.current for case in self.ledger.cases()))
        self.assertEqual({len(snapshot.gates) for snapshot in initial.values()}, {32})
        self.assertTrue(all(snapshot.candidate.complete for snapshot in initial.values()))
        imported = self.import_request(initial)
        preview = self.dispatch(imported, preview=True)
        self.assertEqual(tree_digest(self.state), initial_tree, "Preview created managed writes")
        self.assertEqual(self.observe(), initial_observation)
        self.assertEqual(len(preview["effects"]), 64)
        self.assertEqual({row["qualification"] for row in preview["readiness"]}, set(initial))
        self.assertTrue(all(row["ready"] and not row["not_ready"] for row in preview["readiness"]))
        for operation, effect in zip(imported["operations"], preview["effects"]):
            self.assertEqual((effect["operation"], effect["qualification"]),
                             ("record", operation["qualification"]))
            facts = dict(effect["facts"])
            raw = self.input_bytes[Path(operation["evidence"][0]["file"])]
            self.assertEqual((facts["gate"], facts["epoch"], facts["outcome"], facts["evidence"]),
                             (operation["gate"], "0", "passed", "sha256:" + digest(raw)["sha256"]))
        self.trace("reviewed_many_gate_import", request=digest(encoded(imported)),
                   request_id=imported["request_id"], expected=imported["expected"],
                   inputs=self.input_identities, fingerprint=preview["fingerprint"],
                   effects=len(preview["effects"]), readiness=preview["readiness"])

        # The review binds actual bytes, not merely the report path. The failed
        # acquisition may leave unreferenced captures, never a result/publication.
        changed = next(iter(self.input_bytes))
        changed.write_bytes(b"changed after review; must not be imported\n")
        self.dispatch(imported, fingerprint=preview["fingerprint"], error="conflict")
        self.assertEqual(self.observe(), initial_observation)
        changed.write_bytes(self.input_bytes[changed])
        receipt = self.dispatch(imported, fingerprint=preview["fingerprint"])
        self.assertEqual((receipt["state"], receipt["sequence"]), ("published", self.sequence + 1))
        self.sequence = receipt["sequence"]
        self.assertEqual(receipt["effects"], preview["effects"])
        self.assertEqual(receipt["fingerprint"], preview["fingerprint"])
        after_import = self.snapshots()
        self.assert_bindings(receipt, initial, after_import, imported)
        for name, snapshot in after_import.items():
            self.assertEqual(snapshot.generation, receipt["generation"])
            self.assertEqual(snapshot.revision, initial[name].revision + 32)
            self.assertEqual(snapshot.candidate, initial[name].candidate)
            self.assertTrue(snapshot.ready)
            self.assertEqual(len(snapshot.results), 32)
            self.assertEqual({row.gate for row in snapshot.results}, set(GATES))
            self.assertTrue(all(row.current and row.epoch == 0 and row.outcome == "passed"
                                and row.candidate == snapshot.candidate.id
                                and row.provenance == "imported_report" for row in snapshot.results))
            self.assertTrue(all(len(row.evidence) == 1 and row.evidence[0].kind == "file"
                                and row.evidence[0].availability == "owned_original"
                                for row in snapshot.results))
            events = [dict(event.facts) for event in self.ledger.qualification(name).history()
                      if event.kind == "result"]
            self.assertEqual(len(events), 32)
            self.assertEqual({event["provenance"] for event in events}, {"imported_report"})
            self.assertEqual({event["candidate"] for event in events}, {snapshot.candidate.id})
            self.assertTrue(self.cli("check", "--qualification", name)["result"]["ready"])
        self.trace("published_many_gate_import", request_id=receipt["request_id"],
                   generation=receipt["generation"], sequence=receipt["sequence"],
                   effects=len(receipt["effects"]), fingerprint=receipt["fingerprint"],
                   bindings=receipt["bindings"])

        first, second = self.qualifications
        selected = {first: ("check/00", "check/07"), second: ("check/03",)}
        resets = [{"op": "reset", "qualification": name, "gates": list(gates),
                   "reason": "Requalify these exact synthetic reports",
                   "expected_epochs": {gate: after_import[name].gate(gate).epoch for gate in gates}}
                  for name, gates in selected.items()]
        reset_request = self.make_request("gate-selective-reset", resets, after_import)
        before_reset_tree = tree_digest(self.state)
        reset_preview = self.dispatch(reset_request, preview=True)
        self.assertEqual(tree_digest(self.state), before_reset_tree)
        self.assertEqual(len(reset_preview["effects"]), 2)
        self.assertEqual({row["qualification"]: set(row["not_ready"])
                          for row in reset_preview["readiness"]},
                         {first: {"check/00", "check/07", *CONSUMES}, second: {"check/03"}})
        reset_receipt = self.dispatch(reset_request, fingerprint=reset_preview["fingerprint"])
        self.assertEqual((reset_receipt["state"], reset_receipt["sequence"]),
                         ("published", self.sequence + 1))
        self.sequence = reset_receipt["sequence"]
        after_reset = self.snapshots()
        self.assert_bindings(reset_receipt, after_import, after_reset, reset_request)
        for name, snapshot in after_reset.items():
            self.assertEqual(snapshot.generation, reset_receipt["generation"])
            self.assertEqual(snapshot.revision, after_import[name].revision + 1)
            self.assertEqual(snapshot.candidate, after_import[name].candidate)
            self.assertFalse(snapshot.ready)
            self.assertEqual([row.id for row in snapshot.results],
                             [row.id for row in after_import[name].results])
            for gate in snapshot.gates:
                old = after_import[name].gate(gate.id)
                if gate.id in selected[name]:
                    self.assertEqual((gate.epoch, gate.selected, gate.applicability, gate.ready),
                                     (1, None, "missing", False))
                elif name == first and gate.id in CONSUMES:
                    self.assertEqual((gate.epoch, gate.selected, gate.applicability, gate.ready),
                                     (old.epoch, old.selected, "stale", False))
                else:
                    self.assertEqual(gate, old, "An unrelated gate changed during selective reset")
            current = {row.gate for row in snapshot.results if row.current}
            stale = set(CONSUMES) if name == first else set()
            self.assertEqual(current, set(GATES) - set(selected[name]) - stale)
            self.assertEqual(len([event for event in self.ledger.qualification(name).history()
                                 if event.kind == "reset"]), 1)
            self.assertFalse(self.cli("check", "--qualification", name,
                                      expected=1)["result"]["ready"])
        self.trace("published_selective_reset", request=digest(encoded(reset_request)),
                   generation=reset_receipt["generation"], sequence=reset_receipt["sequence"],
                   effects=reset_receipt["effects"], bindings=reset_receipt["bindings"],
                   readiness=reset_preview["readiness"])

        # This is a new request using a previously captured read set, not a
        # replay. A changed gate revision/epoch cannot silently broaden its scope.
        stale = deepcopy(reset_request)
        stale["request_id"] = "gate-stale-reset"
        unchanged = self.observe()
        unchanged_tree = tree_digest(self.state)
        self.dispatch(stale, preview=True, error="conflict")
        self.dispatch(stale, fingerprint=reset_preview["fingerprint"], error="conflict")
        self.assertEqual(self.observe(), unchanged)
        self.assertEqual(tree_digest(self.state), unchanged_tree)

        # Construct nine valid mixed operations and prove their prefix previews.
        # Operation ten tries to relabel the pre-reset report for check/12.
        by_gate = {row.gate: row for row in after_reset[second].results}
        operations = []
        for number in range(9):
            gate = f"check/{number + 4:02}"
            name = first if number % 2 == 0 and number < 8 else second
            if number % 2 == 0:
                operations.append({"op": "reset", "qualification": name, "gates": [gate],
                                   "reason": "Mixed proposal must remain atomic",
                                   "expected_epochs": {gate: after_reset[name].gate(gate).epoch}})
            else:
                operations.append({"op": "record", "qualification": name, "gate": gate,
                                   "outcome": "passed", "actor": "scripting-gate-manual-assertion",
                                   "evidence": [asdict(by_gate[gate].evidence[0])]})
        prefix = self.make_request("gate-valid-nine", operations, after_reset)
        valid = self.dispatch(prefix, preview=True)
        self.assertEqual(len(valid["effects"]), 9)
        invalid_last = {"op": "record", "qualification": second, "gate": "check/12",
                        "outcome": "passed", "actor": "scripting-gate-import",
                        "evidence": [asdict(by_gate["check/12"].evidence[0])],
                        "import": {"run": "synthetic-external-run-1", "epoch": 0,
                                   "candidate": after_reset[second].candidate.id}}
        mixed = self.make_request("gate-failed-mixed", [*operations, invalid_last], after_reset)
        self.dispatch(mixed, preview=True, error="conflict")
        self.dispatch(mixed, error="conflict")
        self.assertEqual(self.observe(), unchanged, "A rejected mixed request published a prefix")
        self.assertEqual(tree_digest(self.state), unchanged_tree)
        self.trace("failed_mixed_batch_atomic", request=digest(encoded(mixed)),
                   request_id=mixed["request_id"], operations=10, valid_prefix_effects=9,
                   generations={name: snapshot.generation for name, snapshot in after_reset.items()},
                   snapshots_and_history_unchanged=True, full_state_tree_unchanged=True)

        # Same identity and body retrieve the original receipt after later
        # revisions and even after every mutable report source has disappeared.
        for path in self.input_bytes:
            path.unlink()
        replay_tree = tree_digest(self.state)
        for boundary in ("python", "json"):
            replay = self.dispatch(imported, interface=boundary, transport="file")
            self.assertEqual(replay, {**receipt, "state": "replayed"})
            reset_replay = self.dispatch(reset_request, interface=boundary, transport="file")
            self.assertEqual(reset_replay, {**reset_receipt, "state": "replayed"})
            self.trace("successful_original_receipt_replay", boundary=boundary,
                       import_request_id=replay["request_id"],
                       import_receipt=digest(encoded(replay)),
                       reset_request_id=reset_replay["request_id"],
                       reset_receipt=digest(encoded(reset_replay)))
            changed_body = deepcopy(imported)
            changed_body["operations"][0]["actor"] = "different-body-same-identity"
            self.dispatch(changed_body, interface=boundary, error="conflict")
        self.assertEqual(self.observe(), unchanged)
        self.assertEqual(tree_digest(self.state), replay_tree)
        self.assertEqual(tree_digest(self.source), source_tree)
        self.assertFalse(any(case.current for case in self.ledger.cases()))

        # A public handle is a claim about a real capture, not authority to
        # change its kind. Installed adapters must verify owned metadata before
        # allowing message bytes to satisfy this fixture's file-only policy.
        [message] = self.ledger.stage(messages=("Synthetic message; this is not a file report.",))
        self.assertEqual(message.kind, "message")
        forged = self.make_request("gate-forged-kind", [{
            "op": "record", "qualification": first, "gate": "check/26", "outcome": "passed",
            "actor": "scripting-gate-kind-check", "evidence": [{
                "capture": message.capture, "kind": "file", "availability": message.availability}],
        }])
        staged_tree = tree_digest(self.state)
        self.dispatch(forged, preview=True, error="invalid_request")
        self.dispatch(forged, error="invalid_request")
        self.assertEqual(self.observe(), unchanged)
        self.assertEqual(tree_digest(self.state), staged_tree)
        self.trace("forged_evidence_kind_refused", capture=message.capture,
                   stored_kind="message", claimed_kind="file", gate_policy=["file"],
                   request=digest(encoded(forged)), publication_unchanged=True)

        self.trace("original_receipts_replayed_across_interfaces", source_inputs_removed=64,
                   import_generation=receipt["generation"], import_sequence=receipt["sequence"],
                   reset_generation=reset_receipt["generation"], reset_sequence=reset_receipt["sequence"],
                   current_generation=after_reset[first].generation,
                   publication_count_for_64_imports_and_two_resets=2,
                   source_unchanged=True, current_selection_unchanged=True)


def main():
    global INTERFACE, COMMAND_LOG
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interface", choices=("python", "json"), required=True)
    parser.add_argument("--runtime-manifest", type=Path, required=True)
    parser.add_argument("--forbidden-root", type=Path, required=True)
    parser.add_argument("--command-log", type=Path)
    args = parser.parse_args()
    INTERFACE = args.interface
    COMMAND_LOG = args.command_log.resolve() if args.command_log else None
    if not sys.flags.isolated or not sys.flags.dont_write_bytecode:
        raise AssertionError("Installed public client must run with -I -B")
    forbidden = (args.forbidden_root.resolve(), Path(__file__).resolve().parent)
    expected = json.loads(args.runtime_manifest.read_text(encoding="utf-8"))
    origin = installed_runtime(expected, forbidden)
    print(json.dumps({"scripting_gate_runtime": {"interface": INTERFACE,
                      "python": sys.executable, "worker": digest(Path(__file__).read_bytes()),
                      **origin}}, sort_keys=True), flush=True)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(WholeRequests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    installed_runtime(expected, forbidden)
    passed = result.wasSuccessful() and not result.skipped and result.testsRun == 1
    print(json.dumps({"scripting_gate_outcome": {"interface": INTERFACE,
                      "tests_run": result.testsRun, "failures": len(result.failures),
                      "errors": len(result.errors), "skips": len(result.skipped),
                      "passed": passed}}, sort_keys=True), flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
