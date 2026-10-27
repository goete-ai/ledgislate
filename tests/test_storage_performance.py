"""Task 18.02: storage, projection and query work without weaker correctness.

Deterministic work counts, never wall-clock thresholds, on real state roots:

- ordinary commands read the same number of transactions, manifests,
  capture records and payloads whatever the history length;
- a publication writes only the projections that changed;
- readiness and the evidence view, computed from just the evidence they
  need, equal a simple model that inspects every capture;
- the in-process projection cache never serves a file changed since it was
  decoded;
- there is no cap: a deep, wide directory is captured completely;
- an explicit budget refuses work with a typed failure, publishes nothing,
  and a retry within the budget succeeds.

`tools/measure_storage.py` reports the same counts with peak memory, timings
and environment details for chosen shapes.
"""

from collections import Counter
import json
import os
import stat
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import IntegrityFailure
from ledgislate.domain.identity import parse_id
from ledgislate.domain.readiness import assess, clearing_captures
from ledgislate.storage import cases as stored, files
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture
from test_storage_files import listing


class Counted:
    """Count storage opens by state-root directory, as a fresh process would see them."""

    def __init__(self, state):
        self.state, self.counts = state.resolve(), Counter()

    def __enter__(self):
        real = files.FileOps.open
        self.real = real

        def opened(path, flags, mode=0o777, *args, **kwargs):
            try:
                parts = Path(path).resolve().relative_to(self.state).parts
                self.counts[parts[0] if len(parts) > 1 else "root-files"] += 1
            except ValueError:
                self.counts["outside"] += 1
            return real(path, flags, mode, *args, **kwargs)

        stored._DECODED.clear()
        stored._RECORDS.clear()
        files.FileOps.open = staticmethod(opened)
        return self.counts

    def __exit__(self, *exc):
        files.FileOps.open = staticmethod(self.real)


class PerformanceFixture(RecordingFixture):
    def ledger(self):
        ledger = FileLedger()
        return ledger, ledger.admit_root(str(self.state))

    def history(self, count, start=0):
        for index in range(start, start + count):
            self.cli("done", *self.here(), "--gate", "review/diff", "--message",
                     f"result {index}", "--request-id", f"history-{index}")

    def work(self, *argv, expect=0):
        with Counted(self.state) as counts:
            self.cli(*argv, expect=expect)
        return dict(counts)


class HistoryIndependence(PerformanceFixture):
    COMMANDS = (("check",), ("status",), ("history",), ("evidence",), ("cases",))

    def measure(self):
        rows = {}
        for argv in self.COMMANDS:
            here = () if argv == ("cases",) else self.here()
            rows[argv[0]] = self.work(*argv, *here, expect=1 if argv[0] == "check" else 0)
        rows["done"] = self.work("done", *self.here(), "--gate", "test/unit", "--message",
                                 "probe", "--request-id", f"probe-{len(self.seen)}")
        self.seen.append(rows)
        return rows

    def test_ordinary_commands_do_not_grow_with_history(self):
        self.seen = []
        # Both measurements see the same selected gates; only history differs.
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "selected",
                 "--request-id", "selected")
        self.history(3)
        short = self.measure()
        self.history(40, start=3)
        long = self.measure()
        for command in ("check", "status", "history", "evidence", "cases", "done"):
            with self.subTest(command):
                for folder in ("transactions", "generations", "projections"):
                    self.assertEqual(long[command].get(folder, 0), short[command].get(folder, 0),
                                     (command, folder, short[command], long[command]))
        for command in ("check", "status", "history"):
            with self.subTest(command=command, evidence="clearing only"):
                for folder in ("staging", "objects"):
                    self.assertEqual(long[command].get(folder, 0), short[command].get(folder, 0))
        # The evidence view inspects one page, never the whole inventory.
        page = self.work("evidence", *self.here(), "--limit", "5")
        self.assertLessEqual(page.get("staging", 0), 3 * (5 + 3))

    def test_current_snapshots_and_replays_read_only_what_they_need(self):
        from ledgislate.storage.snapshots import snapshot
        self.history(30)
        ledger, root = self.ledger()
        with Counted(self.state) as counts:
            view = snapshot(root, history=False, verify_objects=False)
        self.assertEqual(len(view.receipts), 1)
        self.assertEqual(counts["transactions"], 1)  # Not one per generation in history.
        self.assertLessEqual(counts["generations"], 2)
        # Replaying the latest request walks back one transaction, not thirty.
        replay = self.work("done", *self.here(), "--gate", "review/diff", "--message",
                           "result 29", "--request-id", "history-29")
        self.assertLessEqual(replay.get("transactions", 0), 3)

    def test_a_publication_rewrites_only_the_changed_case(self):
        for index in range(8):
            self.cli("begin", *self.here(), "--profile", "commit", "--no-select",
                     "--request-id", f"other-{index}")
        before = set(os.listdir(self.state / "projections"))
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "one",
                 "--request-id", "one")
        written = set(os.listdir(self.state / "projections")) - before
        self.assertEqual(len(written), 1)


class Oracles(PerformanceFixture):
    def scenario(self):
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "unit")
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "rerun",
                 "--request-id", "reset")
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "again",
                 "--request-id", "unit-2")
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "reviewed",
                 "--request-id", "review")
        self.cli("done", *self.here(), "--gate", "test/integration", "--directory",
                 str(self.reports), "--request-id", "integration")
        self.history(6)

    def full_assessment(self):
        ledger, root = self.ledger()
        book = ledger.load_cases(root)
        case = book.get(parse_id(self.case, "qualification"))
        every = tuple(sorted({e.capture for row in case.evidence for e in row.evidence}))
        now = ledger.now()
        return (assess(book, case.id, now=now, evidence=ledger.evidence_status(root, every)),
                assess(book, case.id, now=now,
                       evidence=ledger.evidence_status(root, clearing_captures(case))))

    def assert_equal_assessments(self):
        full, clearing = self.full_assessment()
        self.assertEqual((clearing.ready, clearing.gates, clearing.missing_runtime),
                         (full.ready, full.gates, full.missing_runtime))
        check = self.cli("check", *self.here(), expect=0 if full.ready else 1)["result"]
        self.assertEqual(check["ready"], full.ready)

    def test_readiness_from_clearing_evidence_equals_inspecting_everything(self):
        self.scenario()
        self.assert_equal_assessments()
        ledger, root = self.ledger()
        case = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        clearing = set(clearing_captures(case))
        superseded = sorted({e.capture for row in case.evidence for e in row.evidence}
                            - clearing)
        current = sorted(clearing)
        # Deleting superseded evidence changes nothing; deleting clearing evidence does.
        self.cli("retention", "delete", "--capture", superseded[0], "--policy", "old",
                 "--request-id", "old")
        self.assert_equal_assessments()
        self.cli("retention", "delete", "--capture", current[0], "--policy", "now",
                 "--request-id", "now")
        self.assert_equal_assessments()
        self.assertFalse(self.full_assessment()[0].ready)

    def test_evidence_pages_equal_a_full_model(self):
        self.scenario()
        ledger, root = self.ledger()
        case = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        every = sorted({e.capture for row in case.evidence for e in row.evidence})
        model = ledger.inspect_evidence(root, tuple(every))
        for options in (("--limit", "3"), ("--offset", "2", "--limit", "4"), ()):
            shown = self.cli("evidence", *self.here(), *options)["result"]
            with self.subTest(options):
                self.assertEqual(shown["total"], sum(len(r.evidence) for r in case.evidence))
                for row in shown["evidence"]:
                    expected = model[row["capture"]]
                    self.assertEqual({k: row[k] for k in expected}, expected)
        unavailable = self.cli("retention", "delete", "--capture", every[0], "--policy", "x",
                               "--request-id", "x")
        self.assertTrue(unavailable["ok"])
        model = ledger.inspect_evidence(root, tuple(every))
        for availability in ("deleted_by_policy", "owned_original"):
            filtered = self.cli("evidence", *self.here(), "--availability", availability,
                                "--limit", "2")["result"]
            expected = sum(1 for row in case.evidence for item in row.evidence
                           if model[item.capture]["availability"] == availability)
            with self.subTest(availability):
                self.assertEqual(filtered["matched"], expected)  # Exact, not a page count.


def many_gates(chain=150, wide=150):
    """A catalogue with a deep `requires` chain and a wide diamond (302 gates)."""
    gates, ids = [], [f"chain/{i:03d}" for i in range(chain)]
    for index, gate in enumerate(ids):
        gates.append((gate, [ids[index - 1]] if index else []))
    middles = [f"diamond/m{i:03d}" for i in range(wide)]
    gates += [("diamond/root", [])] + [(m, ["diamond/root"]) for m in middles]
    gates.append(("diamond/sink", middles))
    lines = ["# Many gates", "", "## Profile commit — Many gates", "",
             "<!-- profile: " + json.dumps({"id": "commit", "action": "git.commit",
                                            "gates": [g for g, _ in gates]},
                                           separators=(",", ":")) + " -->", ""]
    for gate, requires in gates:
        lines += [f"- [ ] **{gate} — Gate {gate}**", "", "<!-- gate: " + json.dumps(
            {"id": gate, "required": True, "requires": requires, "after": [], "consumes": [],
             "inputs": {"mode": "candidate"},
             "evidence": {"accept": ["message", "file", "directory", "execution"]}},
            separators=(",", ":")) + " -->", "", f"Check {gate}.", ""]
    return "\n".join(lines), dict(gates)


class ManyGates(PerformanceFixture):
    def test_every_gate_counts_and_failures_follow_a_simple_model(self):
        text, requires = many_gates()
        catalogue = self.base / "many gates.md"
        catalogue.write_text(text)
        case = self.cli("begin", *self.here(), "--profile", "commit", "--catalogue",
                        str(catalogue), "--no-select", "--request-id", "many")["result"][
            "qualification"]
        ledger, root = self.ledger()
        revision = ledger.load_cases(root).get(parse_id(case, "qualification")
                                                ).qualification.revision
        request = self.base / "all gates.json"
        request.write_text(json.dumps({"schema": 1, "request_id": "all", "expected": {
            case: revision}, "operations": [
                {"op": "record", "qualification": case, "gate": gate, "outcome": "passed",
                 "evidence": [{"message": "ok " + gate}]} for gate in requires]}))
        self.cli("apply", "--request", str(request))
        checked = self.cli("check", "--qualification", case)["result"]
        self.assertEqual(len(checked["gates"]), len(requires))  # No gate was dropped.
        self.assertTrue(checked["ready"])
        dependents = {}
        for gate, prerequisites in requires.items():
            for prerequisite in prerequisites:
                dependents.setdefault(prerequisite, []).append(gate)
        failed = set()
        for gate in ("chain/149", "chain/000", "diamond/root"):
            self.cli("record", "--qualification", case, "--gate", gate, "--outcome", "failed",
                     "--message", "no", "--request-id", "failed-" + gate)
            failed.add(gate)
            # The model: failed gates and everything that transitively requires them.
            expected, work = set(), list(failed)
            while work:
                current = work.pop()
                if current not in expected:
                    expected.add(current)
                    work += dependents.get(current, [])
            checked = self.cli("check", "--qualification", case, expect=1)["result"]
            with self.subTest(gate):
                self.assertEqual(len(checked["gates"]), len(requires))
                self.assertEqual({g["gate"] for g in checked["gates"] if not g["ready"]},
                                 expected)
        self.assertEqual(len(expected), len(requires))  # The root failure reaches every gate.


class CachesCapsAndBudgets(PerformanceFixture):
    def test_a_cached_projection_is_never_served_after_its_file_changes(self):
        ledger, root = self.ledger()
        ledger.load_cases(root)  # Warm the cache.
        current = next(p for p in (self.state / "projections").iterdir())
        for path in (self.state / "projections").iterdir():
            data = path.read_bytes()
            path.write_bytes(data.replace(b'"open"', b'"OPEN"', 1))
        with self.assertRaises(IntegrityFailure):
            ledger.load_cases(root).cases  # Cases are decoded when used (30.08).
        self.assertTrue(current.exists())

    def test_deep_and_wide_directories_are_captured_completely(self):
        tree = self.base / "deep wide"
        path = tree
        for depth in range(120):
            path = path / f"d{depth}"
        path.mkdir(parents=True)
        (path / "leaf.txt").write_text("deepest\n")
        wide = tree / "wide"
        wide.mkdir()
        for index in range(2500):
            (wide / f"f{index:05d}.txt").write_text(f"{index}\n")
        self.cli("done", *self.here(), "--gate", "test/integration", "--directory",
                 str(tree), "--request-id", "tree")
        ledger, root = self.ledger()
        case = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        capture = next(i.capture for row in case.evidence for i in row.evidence
                       if i.kind == "directory")
        content = self.cli("evidence", *self.here(), "--capture", capture, "--limit", "1"
                           )["result"]["content"]
        files_seen = content["total"]
        self.assertGreaterEqual(files_seen, 2500 + 1)  # Nothing was dropped.

    def test_an_explicit_budget_refuses_typed_and_leaves_retryable_state(self):
        import subprocess
        from test_git_commit_wrapper import RUNTIME
        before = listing(self.state)
        oversized = b"x" * ((1 << 20) + 1)
        done = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "done", *self.here(), "--gate",
             "review/diff", "--message", "-", "--max-bytes", str(1 << 20), "--request-id",
             "budget", "--state-root", str(self.state), "--json"], input=oversized,
            capture_output=True, timeout=120,
            env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(done.returncode, 2, done.stderr[-300:])
        self.assertEqual(json.loads(done.stdout or done.stderr)["error"]["code"],
                         "invalid_request")
        # Nothing published or staged: a streamed capture may create the empty
        # staging directory, but no file appears (27.01).
        files = lambda rows: [row for row in rows if row[1] != stat.S_IFDIR]
        self.assertEqual(files(listing(self.state)), files(before))
        retried = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "done", *self.here(), "--gate",
             "review/diff", "--message", "-", "--request-id", "budget", "--state-root",
             str(self.state), "--json"], input=b"within the budget", capture_output=True,
            timeout=120, env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(retried.returncode, 0, retried.stderr[-300:])


if __name__ == "__main__":
    unittest.main()
