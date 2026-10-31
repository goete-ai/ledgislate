"""Integrity checks of large roots: bounded memory, progress and scope (32.04).

On a consumer's root (1,003 generations, 779 projection files, 21 GB, the
largest 90 MB) a presence-only `verify` ran for over 70 minutes with its
memory still growing, and `diagnose` for 26 minutes; neither printed
anything. Now:

- the reports equal those of the previous implementation (commit 0202471,
  the last before 32.04, read from Git history) on a clean root and on every
  kind of injected damage, for `verify` and for `diagnose`;
- `verify` holds one decoded projection and a per-case summary: its peak
  memory does not grow with the number of versions it checks, where the
  previous implementation's grew with every one;
- `diagnose` runs one integrity check, not two;
- `--progress` writes one JSON line per step on standard error and leaves
  standard output unchanged; `--recent N` checks projections and cases of
  the head and N earlier generations only, and says so;
- bytes that match their recorded digest are parsed without a canonical
  re-encode, while duplicate keys and fractions are still refused.
"""

import contextlib
import gc
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tracemalloc
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import InvalidRequest, StorageFailure
from ledgislate.domain.identity import canonical_json, digest_bytes, parse_canonical, parse_recorded
from ledgislate.storage import cases as stored, integrity
from ledgislate.storage.files import admit_root
from ledgislate.storage.repair import diagnose
from ledgislate.storage.inspection_index import Indexes
from ledgislate.wiring import main
from test_storage_integrity import IntegrityFixture

# Read before fixtures sanitize the environment (see test_self_hosting).
HISTORY = os.environ.get("LEDGISLATE_GIT_HISTORY", str(ROOT))
BASELINE = "0202471"  # The last commit before 32.04.
PREVIOUS = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from ledgislate.storage.files import admit_root
root = admit_root(sys.argv[3])
if sys.argv[2] == "verify":
    from ledgislate.storage.integrity import verify
    print(json.dumps(verify(root, payloads=sys.argv[4] == "payloads")))
else:
    from ledgislate.storage.repair import diagnose
    print(json.dumps(diagnose(root, now=2 ** 40, payloads=sys.argv[4] == "payloads")))
"""


def previous_source() -> Path:
    """The baseline's `src`, extracted once per process from Git history."""
    if not hasattr(previous_source, "path"):
        target = Path(tempfile.mkdtemp(prefix="ledgislate-before-32.04-"))
        archive = subprocess.run(["git", "-C", HISTORY, "archive", BASELINE, "src"],
                                 capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
            bundle.extractall(target, filter="data")
        previous_source.path = target / "src"
    return previous_source.path


def comparable(report: dict) -> dict:
    """A report without the scope entry 32.04 adds."""
    report = json.loads(json.dumps(report))
    # 32.07 adds explicit audit fields; legacy roots must keep all earlier
    # findings, counts and scopes identical to the predecessor.
    report.pop("loss_acknowledgements", None)
    report.pop("verifiable_history_start", None)
    if "integrity_scope" in report:
        report.pop("declared_absent", None)
    report.get("scope", report.get("integrity_scope", {})).pop("projections_checked", None)
    if "integrity_scope" in report:
        report["integrity_scope"].pop("projections_checked", None)
    return report


class Oracle(IntegrityFixture):
    def current_history_nodes(self):
        from ledgislate.storage import case_entries
        from ledgislate.storage.snapshots import snapshot

        root = admit_root(self.state)
        projection = next(p for p in snapshot(root, history=False).projections
                          if p.qualification == self.case)
        record = parse_canonical(projection.data)  # value() reconstructs schema 1.
        self.assertEqual(record["schema"], case_entries.SCHEMA)
        reachable = case_entries.reachable(case_entries.Files(root), record)
        return [case_entries.path_of(root, digest) for digest in sorted(reachable)]

    def previous(self, command, state, payloads):
        result = subprocess.run(
            [sys.executable, "-B", "-c", PREVIOUS, str(previous_source()), command, str(state),
             "payloads" if payloads else "presence"],
            capture_output=True, text=True, timeout=600)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def assert_same_reports(self, state):
        root = admit_root(state)
        for payloads in (False, True):
            stored._DECODED.clear()
            stored._RECORDS.clear()
            with mock.patch.object(Indexes, "LIMIT", 1):
                now = comparable(integrity.verify(root, payloads=payloads))
            self.assertEqual(now, comparable(self.previous("verify", state, payloads)))
            with mock.patch.object(Indexes, "LIMIT", 1):
                found = comparable(diagnose(root, now=2 ** 40, payloads=payloads))
            self.assertEqual(found, comparable(self.previous("diagnose", state, payloads)))
        return now

    def damaged(self, label, damage):
        state = self.copy(label)
        damage(state)
        return state

    def test_reports_equal_the_previous_implementation_on_every_damage(self):
        def oldest(state, folder):
            return sorted((state / folder).iterdir(), key=lambda p: p.stat().st_mtime_ns)[0]

        def flip(path):
            data = bytearray(path.read_bytes())
            data[len(data) // 2] ^= 0x01
            path.chmod(0o600)
            path.write_bytes(bytes(data))

        def object_of(state):
            record = self.record(self.unit, state)
            return state / "objects" / "sha256" / record.object.hex

        def semantic(change):
            return lambda state: self.altered_json(change, state=state)

        def decreased_revision(value):
            value["qualification"]["revision"] = 0

        def unknown_selection(value):
            gate = next(g for g in value["qualification"]["gates"] if g["id"] == "review/diff")
            gate["selected"] = "result:not-recorded"

        damages = {
            "clean": lambda state: None,
            "missing-transaction": lambda state: os.unlink(sorted(
                (state / "transactions").iterdir())[2]),
            "flipped-transaction": lambda state: flip(sorted(
                (state / "transactions").iterdir())[1]),
            "missing-old-projection": lambda state: os.unlink(oldest(state, "projections")),
            "flipped-old-projection": lambda state: flip(oldest(state, "projections")),
            "missing-object": lambda state: os.unlink(object_of(state)),
            "flipped-object": lambda state: flip(object_of(state)),
            "decreased-revision": semantic(decreased_revision),
            "unknown-selection": semantic(unknown_selection),
        }
        problems = {}
        for label, damage in damages.items():
            with self.subTest(label):
                report = self.assert_same_reports(self.damaged(label, damage))
                problems[label] = {(p["kind"], p["subject"]) for p in report["problems"]}
        self.assertEqual(problems["clean"], set())
        for label in damages:
            if label != "clean":
                self.assertNotEqual(problems[label], set(), label)  # Each damage is seen.

    def test_schema_2_reports_equal_with_spilled_history_indexes(self):
        self.cli("migrate-cases", "--request-id", "migrate-for-integrity")
        self.assert_same_reports(self.state)
        by_kind = {}
        for path in self.current_history_nodes():
            by_kind.setdefault(json.loads(path.read_bytes())["kind"], path.relative_to(self.state))
        for kind in ("batch", "log", "map", "shared", "positions"):
            self.assertIn(kind, by_kind)
            # Missing position nodes escaped the predecessor's report boundary;
            # the dedicated test below covers that correction, without treating
            # an exception from the old implementation as a returned report.
            for label in (("flipped",) if kind == "positions" else ("missing", "flipped")):
                with self.subTest(kind=kind, damage=label):
                    state = self.copy(f"history-{kind}-{label}")
                    path = state / by_kind[kind]
                    if label == "missing":
                        path.unlink()
                    else:
                        path.chmod(0o600)
                        data = bytearray(path.read_bytes())
                        data[len(data) // 2] ^= 1
                        path.write_bytes(data)
                    self.assertFalse(self.assert_same_reports(state)["ok"])

    def test_missing_position_nodes_return_reports_with_or_without_a_history_cache(self):
        self.cli("migrate-cases", "--request-id", "migrate-missing-positions")
        nodes = [path for path in self.current_history_nodes()
                 if json.loads(path.read_bytes())["kind"] == "positions"]
        self.assertTrue(nodes)
        for index, node in enumerate(nodes):
            state = self.copy(f"missing-position-{index}")
            (state / node.relative_to(self.state)).unlink()
            for budget in (0, integrity.HISTORY_BUDGET):
                with self.subTest(node=node.name, history_budget=budget):
                    with mock.patch.object(integrity, "HISTORY_BUDGET", budget), (
                            mock.patch.object(Indexes, "LIMIT", 1)):
                        report = integrity.verify(admit_root(state))
                        self.assertFalse(report["ok"])
                        self.assertTrue(any(p["kind"] == "unreadable"
                                            and p["subject"] == "projection"
                                            and node.stem in p["detail"]
                                            for p in report["problems"]), report["problems"])
                        found = diagnose(admit_root(state), now=2 ** 40)
                        self.assertTrue(found["attention"])
                        self.assertIn(node.stem, json.dumps(found["findings"]))


class Bounded(IntegrityFixture):
    def peak(self, run):
        stored._DECODED.clear()
        stored._RECORDS.clear()
        gc.collect()
        # A full collection also empties CPython's bounded tuple free lists.
        # Warm those and lazy imports with two passes before tracing. One pass
        # can leave allocation pools growing during the measured pass, varying
        # the small metadata allowance by a few KiB on Python 3.11. Clear application
        # caches so a retaining reader cannot hide behind a previous call.
        run()
        run()
        stored._DECODED.clear()
        stored._RECORDS.clear()
        gc.collect(0)
        tracemalloc.start()
        try:
            base = tracemalloc.get_traced_memory()[0]
            run()
            return tracemalloc.get_traced_memory()[1] - base
        finally:
            tracemalloc.stop()

    def test_memory_does_not_grow_with_the_versions_checked(self):
        from ledgislate.storage.snapshots import snapshot

        root = admit_root(self.state)
        value = next(p for p in snapshot(root, history=False).projections
                     if p.qualification == self.case).value()
        sizes, digests = set(), set()

        def grow(start, stop):
            for number in range(start, stop):
                # Distinct, fixed-size valid versions: appending results here
                # also grew the largest decoded projection, confounding the
                # generation-count assertion on Python 3.11.
                value["qualification"]["revision"] = 1_000_000_000 + number
                data = canonical_json(value)
                sizes.add(len(data))
                digests.add(str(digest_bytes(data)))
                self.publish(((self.case, data),))

        def verify():
            report = integrity.verify(root)
            self.assertTrue(report["ok"], report["problems"])

        def diagnosis():
            report = diagnose(root, now=2 ** 40)
            self.assertFalse(report["attention"], report["findings"])

        # Put both measurements past the bounded index's warmup. SpillBound
        # separately checks the default shared budget, and the scale matrix
        # uses it unchanged. This witness isolates historical retention.
        with mock.patch.object(Indexes, "LIMIT", 0):
            grow(0, 10)
            small = {name: self.peak(run) for name, run in
                     (("verify", verify), ("diagnose", diagnosis))}
            grow(10, 40)
            large = {name: self.peak(run) for name, run in
                     (("verify", verify), ("diagnose", diagnosis))}
        self.assertEqual(len(sizes), 1)
        self.assertEqual(len(digests), 40)
        for name in small:
            with self.subTest(command=name):
                self.assertLess(large[name] - small[name], 4 * max(sizes))

    def test_memory_does_not_grow_with_the_number_of_large_cases(self):
        # Each case's candidate lists 400 files. Before 32.04 the check kept
        # every case's latest decoded version until the end; now only marks.
        root = admit_root(self.state)

        def add(count, start):
            for index in range(start, start + count):
                repo = self.repo(f"large {index}")
                for number in range(400):
                    path = repo / f"src/m{number % 16}/f{number}.py"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(f"value = {number}\n")
                self.git(repo, "add", "-A")
                self.cli("begin", "--repository", str(repo), "--profile", "commit",
                         "--request-id", f"large-{index}")

        add(1, 0)
        few = self.peak(lambda: integrity.verify(root))
        diagnosed_few = self.peak(lambda: diagnose(root, now=2 ** 40))
        add(6, 1)
        many = self.peak(lambda: integrity.verify(root))
        diagnosed_many = self.peak(lambda: diagnose(root, now=2 ** 40))
        largest = max(p.stat().st_size for p in (self.state / "projections").iterdir())
        self.assertLess(many - few, 2 * largest)
        self.assertLess(diagnosed_many - diagnosed_few, 4 * largest)

    def test_diagnose_runs_one_integrity_check(self):
        root = admit_root(self.state)
        real = integrity.verify
        with mock.patch.object(integrity, "verify", side_effect=real) as called:
            diagnose(root, now=2 ** 40)
        self.assertEqual(called.call_count, 1)

    def test_diagnose_does_not_load_a_case_book_when_capture_facts_are_missing(self):
        shutil.rmtree(self.state / "capture-index", ignore_errors=True)
        with mock.patch.object(stored, "load_cases", side_effect=AssertionError("case book")):
            found = diagnose(admit_root(self.state), now=2 ** 40)
        self.assertFalse(found["attention"], found["findings"])


class ScopeAndProgress(IntegrityFixture):
    def run_cli(self, *argv, state=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(state or self.state), "--json"])
        return status, out.getvalue(), err.getvalue()

    def test_progress_is_stderr_only_and_leaves_stdout_unchanged(self):
        for command in ("verify", "diagnose"):
            with self.subTest(command):
                status, plain, quiet = self.run_cli(command)
                again, traced, steps = self.run_cli(command, "--progress")
                self.assertEqual((status, quiet), (again, ""))
                # Everything but the clock diagnosis reports (`now`) is the same.
                self.assertEqual({k: v for k, v in json.loads(traced)["result"].items()
                                  if k != "now"},
                                 {k: v for k, v in json.loads(plain)["result"].items()
                                  if k != "now"})
                rows = [json.loads(line) for line in steps.splitlines()]
                self.assertEqual({tuple(sorted(row)) for row in rows},
                                 {("bytes", "generation", "phase")})
                phases = [row["phase"] for row in rows]
                for phase in ("generations", "records", "projections", "captures", "cases",
                              "evidence"):
                    self.assertIn(phase, phases)
                projected = [row["bytes"] for row in rows if row["phase"] == "projections"]
                self.assertEqual(projected, sorted(projected))  # Bytes read so far.

    def test_progress_counts_bytes_read_from_a_corrupt_projection(self):
        paths = list((self.state / "projections").iterdir())
        oldest = min(paths, key=lambda p: p.stat().st_mtime_ns)
        data = bytearray(oldest.read_bytes())
        data[len(data) // 2] ^= 1
        oldest.chmod(0o600)
        oldest.write_bytes(data)
        status, plain, _ = self.run_cli("verify")
        again, traced, steps = self.run_cli("verify", "--progress")
        self.assertEqual((status, plain), (again, traced))
        self.assertEqual(status, 1)
        rows = [json.loads(line) for line in steps.splitlines()]
        projected = [row for row in rows if row["phase"] == "projections"]
        self.assertEqual(projected[-1]["bytes"], sum(p.stat().st_size for p in paths))

    def test_recent_checks_only_recent_projections_and_says_so(self):
        state = self.copy("old-projection")
        oldest = sorted((state / "projections").iterdir(),
                        key=lambda p: p.stat().st_mtime_ns)[0]
        os.unlink(oldest)
        status, out, _ = self.run_cli("verify", state=state)
        whole = json.loads(out)["result"]
        self.assertIn(("missing", "projection"),
                      [(p["kind"], p["subject"]) for p in whole["problems"]])
        self.assertEqual(whole["scope"]["projections_checked"], "every generation")
        status, out, _ = self.run_cli("verify", "--recent", "1", state=state)
        recent = json.loads(out)["result"]
        self.assertEqual(status, 0, recent["problems"])  # The old projection is outside.
        self.assertEqual(recent["scope"]["projections_checked"],
                         "the head and 1 earlier generation(s)")
        self.assertFalse(recent["scope"]["complete"])
        self.assertEqual(recent["scope"]["generations"], whole["scope"]["generations"])
        status, out, _ = self.run_cli("verify", "--payloads", "--recent", "0", state=state)
        self.assertIn("--recent", json.loads(out)["result"]["partial"])
        # The transaction chain is still checked whole under --recent.
        broken = self.copy("old-transaction")
        os.unlink(sorted((broken / "transactions").iterdir())[1])
        status, out, _ = self.run_cli("verify", "--recent", "0", state=broken)
        self.assertIn("transaction", [p["subject"] for p in json.loads(out)["result"]["problems"]])
        status, out, err = self.run_cli("verify", "--recent", "-1")
        self.assertEqual((status, json.loads(out or err)["error"]["code"]),
                         (2, "invalid_request"))

    def test_process_progress_and_recent_scope_for_both_commands(self):
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        before = {str(p.relative_to(self.state)): (p.stat().st_size, p.stat().st_mtime_ns)
                  for p in self.state.rglob("*")}
        for command in ("verify", "diagnose"):
            argv = [sys.executable, "-B", "-m", "ledgislate", command,
                    "--state-root", str(self.state), "--json", "--recent", "0"]
            quiet = subprocess.run(argv, env=env, capture_output=True, text=True, check=True)
            traced = subprocess.run([*argv, "--progress"], env=env, capture_output=True,
                                    text=True, check=True)
            plain, progress = (json.loads(r.stdout)["result"] for r in (quiet, traced))
            plain.pop("now", None)
            progress.pop("now", None)
            self.assertEqual(plain, progress)
            self.assertEqual(quiet.stderr, "")
            rows = [json.loads(line) for line in traced.stderr.splitlines()]
            self.assertIn("projections", [r["phase"] for r in rows])
            scope = plain.get("scope", plain.get("integrity_scope"))
            self.assertEqual(scope["projections_checked"], "the head and 0 earlier generation(s)")
            self.assertFalse(scope["complete"])
        self.assertEqual(before, {str(p.relative_to(self.state)):
                                 (p.stat().st_size, p.stat().st_mtime_ns)
                                 for p in self.state.rglob("*")})

    def test_spill_cleanup_on_success_and_error_and_disk_refusal(self):
        from ledgislate.storage import inspection_index
        from test_storage_files import listing
        root = admit_root(self.state)
        before = listing(self.state)
        with tempfile.TemporaryDirectory() as folder:
            real = tempfile.TemporaryDirectory
            def temporary(**kwargs):
                return real(dir=folder, **kwargs)
            with mock.patch.object(Indexes, "LIMIT", 1), mock.patch.object(
                    inspection_index.tempfile, "TemporaryDirectory", side_effect=temporary):
                for command in (integrity.verify, lambda r: diagnose(r, now=2 ** 40)):
                    command(root)
                    self.assertEqual(list(Path(folder).iterdir()), [])
                def interrupted(step):
                    raise RuntimeError("interrupted")
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    integrity.verify(root, progress=interrupted)
                self.assertEqual(list(Path(folder).iterdir()), [])
            with mock.patch.object(Indexes, "LIMIT", 1), mock.patch.object(
                    inspection_index.tempfile, "TemporaryDirectory",
                    side_effect=OSError("no space")):
                with self.assertRaisesRegex(StorageFailure, "no space"):
                    integrity.verify(root)
        self.assertEqual(listing(self.state), before)

    def test_payload_scan_ignores_an_in_progress_packed_locator(self):
        packed = self.state / "objects" / "packed"
        packed.mkdir(parents=True, exist_ok=True)
        temporary = packed / ".tmp-in-progress.json"
        temporary.write_bytes(b"not a completed locator")
        self.assertTrue(self.cli("verify", "--payloads")["result"]["ok"])
        self.assertEqual(temporary.read_bytes(), b"not a completed locator")


class SpillBound(unittest.TestCase):
    def test_history_index_peak_stays_bounded_and_iteration_survives_spill(self):
        def peak(count):
            gc.collect()
            tracemalloc.start()
            try:
                with Indexes() as indexes:
                    rows = indexes.index()
                    for n in range(count):
                        rows[str(n)] = [n, "x" * 100]
                    self.assertEqual(len(rows), count)
                    for n, (key, value) in enumerate(rows.items(reverse=True)):
                        self.assertEqual((key, value[0]), (str(count - n - 1), count - n - 1))
                    return tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
        small = peak(1_000)
        large = peak(20_000)
        self.assertLess(large - small, 512 << 10)
        with Indexes() as indexes:
            first, second = indexes.index(), indexes.index()
            first["a"], first["b"] = 1, 2
            iterator = first.items()
            self.assertEqual(next(iterator), ("a", 1))
            with mock.patch.object(Indexes, "LIMIT", 1):
                second["other"] = 3  # Spill during the first index's pass.
            self.assertEqual(list(iterator), [("b", 2)])
            first.clear()
            self.assertEqual((len(first), list(first)), (0, []))
            first[("collection", 2, 3)] = ["batch", 4]
            self.assertEqual(first.get(("collection", 2, 3)), ["batch", 4])
            first["invalid-\udc80"] = None
            self.assertIn("invalid-\udc80", dict(first.items(lexical=True)))

    def test_spill_refuses_a_temporary_directory_inside_the_state_root(self):
        from ledgislate.storage import inspection_index
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.object(inspection_index.tempfile, "gettempdir", return_value=folder):
                with self.assertRaisesRegex(StorageFailure, "outside the state root"):
                    with Indexes(folder) as indexes, mock.patch.object(Indexes, "LIMIT", 0):
                        indexes.index()["first"] = "row"
                self.assertEqual(list(Path(folder).iterdir()), [])


class RecordedBytes(unittest.TestCase):
    def test_recorded_bytes_skip_only_the_re_encode(self):
        canonical = b'{"a":1,"b":[2,3]}'
        self.assertEqual(parse_recorded(canonical), parse_canonical(canonical))
        spaced = b'{"b": 1, "a": 2}'
        self.assertEqual(parse_recorded(spaced), {"b": 1, "a": 2})
        with self.assertRaises(InvalidRequest):
            parse_canonical(spaced)
        for refused in (b'{"a":1,"a":2}', b'{"a":1.5}', b"[NaN]", b"\xff"):
            with self.assertRaises(InvalidRequest):
                parse_recorded(refused)
        self.assertEqual(digest_bytes(canonical), digest_bytes(canonical))


if __name__ == "__main__":
    unittest.main()
