#!/usr/bin/env python3
"""Measure case metadata growth and one file per write for its nodes (31.06).

Builds a real state root (a Git repository and one case) at storage format 1
or 2 and records results one at a time. At each checkpoint it reports
`metadata_usage` (the figures `status` and `maintenance plan` show) next to an
independent count of the same files, so the two can be compared.

At format 2 it also records which history files each write adds, by kind
(batch, log, map, positions, shared), and models storing a write's new log and
row-map nodes in one file instead of one file each:

- files written per write, each way;
- bytes read by a row-map lookup (`map_get`), averaged over every key: one
  file per node reads each node on the path; one file per write reads the
  whole file of each write that wrote a node on the path;
- bytes read to list the log (`log_items`), each way.

    python3 -B tools/measure_metadata.py --format 2 --checkpoint 10 --checkpoint 100
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]


def direct(state: Path) -> dict:
    """Files and bytes per metadata folder, counted with os.walk; nothing shared with `usage`."""
    found = {}
    for folder in ("transactions", "generations", "projections", "history", "policy"):
        files = size = 0
        for path, _, names in os.walk(state / folder):
            for name in names:
                if not name.startswith("."):
                    files += 1
                    size += os.path.getsize(os.path.join(path, name))
        found[folder] = {"files": files, "bytes": size}
    return found


def history_files(state: Path) -> dict[str, int]:
    return {p.stem: p.stat().st_size for p in (state / "history").rglob("*.json")}


def nodes_model(state: Path, created: dict, kinds: dict, sizes: dict) -> dict:
    """One file per node against one file per write for log and map nodes."""
    from ledgislate.domain.identity import parse_canonical
    from ledgislate.storage import case_entries
    from ledgislate.storage.files import admit_root
    from ledgislate.storage.publication import _manifest, read_root
    root = admit_root(state)
    manifest = _manifest(root, read_root(root), case_entries._OS)
    text = next(iter(manifest["projections"].values()))
    record = parse_canonical((state / "projections" / f"{text.split(':')[1]}.json").read_bytes())
    files = case_entries.Files(root)
    bundle = {}  # write -> bytes of its log and map nodes
    for hexed, write in created.items():
        if kinds[hexed] in ("log", "map"):
            bundle[write] = bundle.get(write, 0) + sizes[hexed]

    def cost(nodes):
        hexes = [n.split(":", 1)[1] for n in nodes]
        return (sum(sizes[h] for h in hexes),
                sum(bundle[w] for w in {created[h] for h in hexes}))

    paths = []  # Every key's path through the map.

    def walk(digest, path):
        node = files.get(digest, "map")
        path = path + [digest]
        if "children" in node:
            for child in node["children"].values():
                walk(child, path)
        else:
            paths.extend([path] * len(node["keys"]))

    if record["map"] is not None:
        walk(record["map"], [])
    lookups = [cost(path) for path in paths]
    log_nodes = []

    def log(digest, level):
        log_nodes.append(digest)
        if level:
            for child in files.get(digest, "log")["items"]:
                log(child, level - 1)

    if record["log"][0] is not None:
        log(record["log"][0], record["log"][2])
    listed = cost(log_nodes)
    writes = len({w for w in created.values()})
    per_write = {}
    for hexed, write in created.items():
        per_write[kinds[hexed]] = per_write.get(kinds[hexed], 0) + 1
    separate = sum(n for k, n in per_write.items() if k in ("log", "map"))
    return {"writes": writes,
            "history_files_per_write": {k: round(n / writes, 2)
                                        for k, n in sorted(per_write.items())},
            "log_and_map_files_per_write": {"separate": round(separate / writes, 2),
                                            "one_per_write": 1},
            "lookup_bytes": {"keys": len(lookups),
                             "separate": round(sum(a for a, _ in lookups) / len(lookups)),
                             "one_per_write": round(sum(b for _, b in lookups) / len(lookups))},
            "log_listing_bytes": {"separate": listed[0], "one_per_write": listed[1]}}


def measure(storage: int, checkpoints: list[int]) -> dict:
    from ledgislate.domain.identity import canonical_json, parse_canonical
    from ledgislate.storage import format as formats
    from ledgislate.storage.files import admit_root
    from ledgislate.storage.metadata import usage
    from measure_storage import build, run
    base = Path(tempfile.mkdtemp(prefix="ledgislate metadata ")).resolve()
    state, here = build(base, 1, 0)
    if storage == formats.ENTRIES:
        (state / "format.json").write_bytes(
            canonical_json({"schema": 1, "storage": formats.ENTRIES}))
    created, kinds, sizes = {}, {}, {}
    before = history_files(state)
    rows, done = [], 0
    for checkpoint in sorted(checkpoints):
        while done < checkpoint:
            run(state, "done", *here, "--gate", "review/diff", "--message", f"result {done}",
                "--request-id", f"history-{done}")
            after = history_files(state)
            for hexed in set(after) - set(before):
                created[hexed] = done
                sizes[hexed] = after[hexed]
                kinds[hexed] = parse_canonical(
                    (state / "history" / hexed[:2] / f"{hexed}.json").read_bytes())["kind"]
            before, done = after, done + 1
        reported = usage(admit_root(state))
        counted = direct(state)
        k = reported["kinds"]
        agree = (k["transactions"] == counted["transactions"]
                 and k["manifests"] == counted["generations"]
                 and k["history"] == counted["history"] and k["policies"] == counted["policy"]
                 and {"files": k["current_projections"]["files"]
                      + k["superseded_projections"]["files"],
                      "bytes": k["current_projections"]["bytes"]
                      + k["superseded_projections"]["bytes"]} == counted["projections"])
        row = {"results": checkpoint, "metadata": reported, "direct_count_agrees": agree}
        if storage == formats.ENTRIES and created:
            row["nodes"] = nodes_model(state, created, kinds, sizes)
        rows.append(row)
        print(json.dumps({"format": storage, **row}), file=sys.stderr, flush=True)
    return {"format": storage, "checkpoints": rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--format", type=int, choices=(1, 2), action="append", default=[])
    parser.add_argument("--checkpoint", type=int, action="append", default=[],
                        help="results recorded before a measurement (repeatable)")
    args = parser.parse_args()
    report = {"schema": 1, "environment": {"python": sys.version.split()[0],
                                           "platform": platform.platform()},
              "runs": [measure(storage, args.checkpoint or [10, 100])
                       for storage in args.format or [1, 2]]}
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
