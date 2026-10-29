#!/usr/bin/env python3
"""Measure presence-only `verify` and `diagnose` on large roots (32.04).

Builds a real format-1 state root through the CLI: a repository of FILES
files makes one large case (its candidate inventory lists every file), and a
second, small case. Results are then recorded one at a time, each publishing a
generation, into the large case (`--grow large`: every generation writes a new
large projection) or into the small one (`--grow small`: the large projection
stays one file however many generations name it). At each checkpoint, a fresh
child process runs `verify` and then `diagnose` and reports its wall time,
peak resident memory and the report's counts. `--checkout` runs the checks
against another source tree, such as an earlier commit, with the same root.

    python3 -B tools/measure_integrity.py --files 4000 --grow large --checkpoint 10

`--projection-mb 1` or `50` instead builds bounded-size structured inventory
fixtures, with a retained provenance fact filling the larger shape. Every
generation has distinct projection bytes. Only fixture generation bypasses
publication syncing; the measured operations are the unmodified public CLI.
`--existing-root` makes isolated checkpoint views of generated immutable files
without writing the payloads again. Unreachable later generations are reported
separately from the generations actually checked. Each child reports storage
FileOps work and its runtime source identity, including a source-drift flag.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import shutil

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

CHILD = r"""
import collections, contextlib, hashlib, io, json, os, resource, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1] + "/src")
def source_identity():
    digest = hashlib.sha256()
    for path in sorted((Path(sys.argv[1]) / "src").rglob("*.py")):
        digest.update(str(path.relative_to(Path(sys.argv[1]))).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()
source_input = source_identity()
from ledgislate.storage.files import FileOps
from ledgislate.wiring import main
command, state = sys.argv[2], Path(sys.argv[3]).resolve()
counts = collections.Counter()
real_open, real_read = FileOps.open, FileOps.read

def opened(path, flags, mode=0o777, *args, **kwargs):
    try:
        category = Path(path).relative_to(state).parts[0]
    except (ValueError, TypeError, IndexError):
        category = "outside"
    counts["open:" + category] += 1
    return real_open(path, flags, mode, *args, **kwargs)

def read(fd, size):
    data = real_read(fd, size)
    counts["bytes_read"] += len(data)
    return data

FileOps.open, FileOps.read = staticmethod(opened), staticmethod(read)
out, err = io.StringIO(), io.StringIO()
start = time.perf_counter()
with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
    status = main([command, "--state-root", str(state), "--json"])
seconds = time.perf_counter() - start
report = json.loads(out.getvalue() or err.getvalue())
if status not in (0, 1) or "result" not in report:
    raise RuntimeError(report)
report = report["result"]
scope = report.get("scope", report.get("integrity_scope", {}))
shape = {"scope": scope, "status": status}
if command == "verify":
    shape.update(ok=report["ok"], problems=len(report["problems"]))
else:
    shape.update(attention=report["attention"], findings=len(report["findings"]))
report.pop("now", None)
scope.pop("projections_checked", None)
shape["report_digest"] = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
rss //= 1024 if sys.platform == "darwin" else 1
print(json.dumps({"seconds": round(seconds, 2), "max_rss_kib": rss,
                  "work": dict(counts), "source_input": source_input,
                  "source_drift": source_input != source_identity(), **shape}))
"""


def fixed_template(state, qualification, megabytes):
    """A bounded-size structured fixture, based on the case the CLI captured.

    Expand its inventory with distinct paths, then change only its fixed-width
    revision between generations. These are synthetic scale inputs; verification
    and diagnosis themselves run unmodified through the real CLI in fresh processes.
    """
    from ledgislate.domain.identity import canonical_json
    from ledgislate.storage.files import admit_root, _OS
    from ledgislate.storage.publication import _manifest, read_root
    root = admit_root(state)
    manifest = _manifest(root, read_root(root), _OS)
    digest = manifest["projections"][qualification].split(":")[1]
    value = json.loads((state / "projections" / f"{digest}.json").read_bytes())
    inventory = value["candidates"][0]["inventory"]["entries"]
    seed = inventory[0]
    entry_size = len(canonical_json({**seed, "path": {"$bytes": b"src/f00000000.py".hex()}})) + 1
    count = max(3, (min(megabytes, 1) * 1_000_000 - len(canonical_json(value))) // entry_size)
    inventory[:] = [{**seed, "path": {"$bytes": f"src/f{n:08d}.py".encode().hex()}}
                    for n in range(count)]
    from ledgislate.domain.codec import decode, encode
    value["qualification"]["candidate"] = encode(decode(value["candidates"][-1]).admitted())
    value["qualification"]["revision"] = 1_000_000_000
    # A retained, schema-valid provenance fact fills the larger shape. This
    # isolates retention of large versions without 250,000 inventory entries
    # per version; the real-root run separately covers dense inventories.
    padding = megabytes * 1_000_000 - len(canonical_json(value)) - 100
    if padding > 0:
        value["candidates"][-1]["provenance"]["facts"].append(["scale_payload", "x" * padding])
    from ledgislate.storage.cases import _decode_cases
    _decode_cases(((qualification, value),))  # Refuse an invalid scale fixture before measuring.
    return canonical_json(value)


def fixture_version(state, qualification, template, sequence):
    """Write an isolated format-1 fixture generation with exact production encoding.

    No publisher performance is measured here. Avoid reparsing the same 50 MB
    template in the fixture writer; only its canonical integer revision changes.
    Both old and new production readers must accept the resulting root.
    """
    from ledgislate.domain.identity import TypedID, canonical_json, digest_bytes
    from ledgislate.domain.records import Envelope, Record, encode_envelope
    from ledgislate.storage.files import admit_root, _OS
    from ledgislate.storage.publication import RootPointer, _manifest, _transaction_name, read_root
    root = admit_root(state)
    head = read_root(root)
    assert head.sequence + 1 == sequence
    before = _manifest(root, head, _OS)
    data = template.replace(b'"revision":1000000000',
                            f'"revision":{1_000_000_000 + sequence}'.encode())
    digest = digest_bytes(data)
    operation = TypedID("operation", f"{sequence:032x}")
    generation = TypedID("generation", operation.value)
    record = Record("qualification", f"{qualification}/{generation}",
                    {"case": qualification, "projection": str(digest)}, ())
    envelope = Envelope(sequence, operation, digest_bytes(str(sequence).encode()), generation,
                        head.generation, head.transaction, (record,))
    transaction = encode_envelope(envelope)
    manifest = canonical_json({**before, "generation": str(generation), "sequence": sequence,
        "operation": str(operation), "transaction": str(digest_bytes(transaction)),
        "previous": str(head.generation),
        "projections": {**before["projections"], qualification: str(digest)}})
    pointer = RootPointer(generation, sequence, operation, digest_bytes(transaction),
                          digest_bytes(manifest))
    (state / "projections" / f"{digest.hex}.json").write_bytes(data)
    (state / "transactions" / _transaction_name(sequence, operation)).write_bytes(transaction)
    (state / "generations" / f"{generation}.json").write_bytes(manifest)
    (state / "root.json").write_bytes(canonical_json(pointer.encoded()))



def build(base: Path, files: int):
    """A state root with one large case (a FILES-file candidate) and one small case."""
    from measure_storage import run
    from test_cli_workspace import GATES, POLICY
    state, repo, small = base / "state", base / "repo", base / "small"
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "m", "GIT_AUTHOR_EMAIL": "m@example.invalid",
           "GIT_COMMITTER_NAME": "m", "GIT_COMMITTER_EMAIL": "m@example.invalid"}
    for path, count in ((repo, files), (small, 3)):
        path.mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=path, check=True, env=env)
        for index in range(count):
            name = path / f"src/m{index % 64}/f{index}.py"
            name.parent.mkdir(parents=True, exist_ok=True)
            name.write_text(f"value = {index}\n")
        subprocess.run(["git", "add", "-A"], cwd=path, check=True, env=env)
    run(state, "init", "--state-root", str(state))
    (state / "GATES.md").write_text(GATES)
    (state / "ledgislate.toml").write_text(POLICY)
    large = run(state, "begin", "--repository", str(repo), "--profile", "commit",
                "--request-id", "large")["result"]["qualification"]
    tiny = run(state, "begin", "--repository", str(small), "--profile", "commit",
               "--request-id", "small")["result"]["qualification"]
    return state, large, tiny


def measure(checkout: Path, state: Path) -> dict:
    found = {}
    for command in ("verify", "diagnose"):
        result = subprocess.run([sys.executable, "-B", "-c", CHILD, str(checkout), command,
                                 str(state)], capture_output=True, text=True)
        found[command] = (json.loads(result.stdout) if result.returncode == 0
                          else {"error": result.stderr[-500:]})
    return found


def historical_view(existing: Path, destination: Path, checkpoint: int):
    """An isolated reader view of a checkpoint in an already generated fixture.

    Immutable files are hardlinked; top-level mutable files are copied. The new
    root pointer selects exactly the chain ending at CHECKPOINT. Later files
    remain unreachable and are not counted as checked projections. Never changes
    the existing fixture. This avoids writing 50 GB again for a reader-only rerun.
    """
    from ledgislate.domain.identity import canonical_json, digest_bytes
    existing = existing.resolve()
    def copy(source, target):
        return (shutil.copy2(source, target) if Path(source).parent == existing
                else os.link(source, target))
    shutil.copytree(existing, destination, copy_function=copy)
    projected, pointer = set(), None
    retained_generations = 0
    for path in (existing / "generations").iterdir():
        raw = path.read_bytes()
        manifest = json.loads(raw)
        retained_generations += 1
        if manifest["sequence"] <= checkpoint:
            projected.update(manifest["projections"].values())
        if manifest["sequence"] == checkpoint:
            pointer = {k: manifest[k] for k in ("schema", "generation", "sequence",
                                                "operation", "transaction")}
            pointer["manifest"] = str(digest_bytes(raw))
    if pointer is None:
        raise ValueError(f"no generation {checkpoint} in {existing}")
    (destination / "root.json").write_bytes(canonical_json(pointer))
    sizes = [(existing / "projections" / f"{text.split(':')[1]}.json").stat().st_size
             for text in projected]
    return {"generations": checkpoint, "retained_generations": retained_generations,
            "projection_files": len(sizes), "projection_bytes": sum(sizes),
            "largest_projection": max(sizes), "reader_root": str(destination)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--existing-root", type=Path,
                        help="reuse an immutable generated fixture at earlier checkpoints")
    parser.add_argument("--files", type=int, default=3)
    parser.add_argument("--projection-mb", type=int,
                        help="bounded inventory/provenance fixtures (decimal MB)")
    parser.add_argument("--grow", choices=("large", "small"), default="large")
    parser.add_argument("--checkpoint", type=int, action="append", default=[])
    parser.add_argument("--checkout", type=Path, action="append", default=[],
                        help="source trees to measure with (default: this one)")
    parser.add_argument("--base", type=Path, help="new directory for the root (kept)")
    args = parser.parse_args()
    from measure_storage import run
    base = (args.base or Path(tempfile.mkdtemp(prefix="ledgislate integrity "))).resolve()
    if args.existing_root:
        base.mkdir(parents=True, exist_ok=True)
        checkouts = [c.resolve() for c in args.checkout] or [ROOT]
        rows = []
        for checkpoint in sorted(args.checkpoint or [10]):
            state = base / f"at-{checkpoint}"
            row = historical_view(args.existing_root, state, checkpoint)
            row["checks"] = {str(c): measure(c, state) for c in checkouts}
            rows.append(row)
            print(json.dumps(row), file=sys.stderr, flush=True)
        print(json.dumps({"schema": 1, "existing_root": str(args.existing_root),
                          "environment": {"python": sys.version.split()[0],
                                          "platform": platform.platform()},
                          "rows": rows}, indent=1))
        return 0
    state, large, tiny = build(base, args.files)
    target = large if args.grow == "large" else tiny
    template = fixed_template(state, large, args.projection_mb) if args.projection_mb else None
    checkouts = [c.resolve() for c in args.checkout] or [ROOT]
    rows, done = [], 2 if template else 1  # Two CLI begin commands seeded the root.
    for checkpoint in sorted(args.checkpoint or [10]):
        while done < checkpoint:
            if template is not None:
                fixture_version(state, target, template, done + 1)
            else:
                run(state, "done", "--qualification", target, "--gate", "review/diff",
                    "--message", f"result {done}", "--request-id", f"grow-{done}")
            done += 1
        generations = len(list((state / "generations").iterdir()))
        projections = sorted(p.stat().st_size for p in (state / "projections").iterdir())
        row = {"generations": generations, "projection_files": len(projections),
               "projection_bytes": sum(projections), "largest_projection": projections[-1],
               "checks": {str(c): measure(c, state) for c in checkouts}}
        rows.append(row)
        print(json.dumps(row), file=sys.stderr, flush=True)
    print(json.dumps({"schema": 1, "files": args.files, "grow": args.grow, "projection_mb": args.projection_mb,
                      "root": str(state),
                      "environment": {"python": sys.version.split()[0],
                                      "platform": platform.platform()},
                      "rows": rows}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
