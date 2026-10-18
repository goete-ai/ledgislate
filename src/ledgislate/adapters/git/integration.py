"""Branch, integration and artifact candidates, each an explicit kind.

A branch candidate is the tree of one source tip. An integration candidate
names the source tip, destination tip, every merge base, the integration mode
and the proposed result tree, which Git computes with `merge-tree` without
touching any ref, index or working tree. Conflicts leave the result unknown
rather than guessed. An artifact candidate is an immutable manifest of owned
file objects; its relation to any source exists only if a receipt states it.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from ledgislate.domain.candidates import (CapturedCandidate, Inventory, InventoryEntry,
                                          Provenance)
from ledgislate.domain.contracts import Projection
from ledgislate.domain.errors import (Conflict, InvalidRequest, StorageFailure,
                                      UnsupportedCapability)
from ledgislate.domain.identity import TypedID, digest_bytes
from ledgislate.storage.evidence import capture_file
from ledgislate.storage.files import StateRoot
from ledgislate.storage.lifetimes import handle

from .discovery import discover, git_environment, run_git
from .staged import _TYPES

ADAPTER = "git.integration"
VERSION = "4"  # 13.01 labels/options; 13.02 merge config, blobs; 15.03 branch metadata.
MODES = ("merge", "fast-forward", "squash")
# Content-affecting `merge-tree -X` options with no attribute or external input.
STRATEGY_OPTIONS = ("ours", "theirs", "ignore-space-change", "ignore-all-space",
                    "ignore-space-at-eol", "ignore-cr-at-eol", "no-renames", "find-renames")
STRATEGY_VALUES = ("find-renames=", "rename-threshold=", "diff-algorithm=")
DIFF_ALGORITHMS = ("myers", "minimal", "patience", "histogram")
# Every merge-ort setting that changes a result tree is fixed here, so the
# proposed result never depends on ambient system, global or repository config.
# (`merge.conflictStyle` only shapes conflicted blobs, which are never qualified.)
MERGE_CONFIG = (("diff.renames", "true"), ("merge.conflictStyle", "merge"),
                ("merge.directoryRenames", "conflict"), ("merge.renameLimit", "7000"),
                ("merge.renames", "true"), ("merge.renormalize", "false"))


def _merge_git(arguments: tuple[str, ...], cwd: Path, git: str):
    """Git under explicit merge configuration: no system/global config, no fetching."""
    environment = git_environment()
    environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_NO_REPLACE_OBJECTS="1")
    command = [git, *(part for key, value in MERGE_CONFIG for part in ("-c", f"{key}={value}")),
               *arguments]
    try:
        return subprocess.run(command, cwd=cwd, env=environment, capture_output=True,
                              timeout=120, check=False, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise UnsupportedCapability(f"Git executable is unavailable: {git}") from None
    except (OSError, subprocess.TimeoutExpired) as error:
        raise StorageFailure(f"cannot run git {arguments[0]}: {error}") from None


def _retain(cwd: Path, inventory: Inventory, store: StateRoot | None, git: str
            ) -> tuple[tuple[str, str], ...]:
    """Stage every result blob into the ledger, checking its Git identity first.

    A missing local object fails explicitly; nothing is fetched or guessed.
    The mapping lets materialization rebuild the exact tree without the source.
    """
    if store is None or not inventory.complete:
        return ()
    from .invocation import _objects
    from ledgislate.storage.publication import stage_object
    oids = sorted({e.identity.split(":", 1)[1] for e in inventory.entries
                   if e.type in ("file", "symlink")})
    objects = _objects(cwd, git, set(oids))
    if any(kind != "blob" for kind, _ in objects.values()):
        raise UnsupportedCapability("a proposed result entry names a non-blob object")
    algorithm = next((e.identity.split(":", 1)[0] for e in inventory.entries), "sha1")
    owned = {f"{algorithm}:{oid}": str(stage_object(store, body, token="integration"))
             for oid, (_, body) in sorted(objects.items())}
    return (("owned_git_blobs", json.dumps(owned, sort_keys=True, separators=(",", ":"))),)


def strategy_options(values) -> tuple[str, ...]:
    """A closed `-X` grammar; renormalize, subtree and unknown options are refused."""
    if not isinstance(values, tuple) or any(not isinstance(v, str) for v in values):
        raise InvalidRequest("strategy options are a tuple of strings")
    for value in values:
        name, equals, setting = value.partition("=")
        if value in STRATEGY_OPTIONS:
            continue
        if equals and name + "=" in STRATEGY_VALUES and setting:
            if name == "diff-algorithm" and setting in DIFF_ALGORITHMS:
                continue
            if name != "diff-algorithm" and setting.rstrip("%").isdigit():
                continue
        raise UnsupportedCapability(f"unsupported merge strategy option: {value}")
    return values


def _commit(cwd: Path, name: str, git: str) -> str:
    result = run_git(("rev-parse", "--quiet", "--verify", f"{name}^{{commit}}"), cwd, git=git,
                     check=False)
    if result.returncode != 0:
        raise InvalidRequest(f"{name!r} does not name a commit")
    return result.stdout.decode().strip()


def _tree_inventory(cwd: Path, tree: str, algorithm: str, git: str) -> Inventory:
    raw = run_git(("ls-tree", "-r", "-z", "--full-tree", tree), cwd, git=git).stdout
    entries = []
    for row in filter(None, raw.split(b"\0")):
        meta, path = row.split(b"\t", 1)
        mode, _, oid = meta.decode("ascii").split(" ")
        if mode not in _TYPES:
            raise UnsupportedCapability(f"unsupported tree entry mode {mode}")
        entries.append(InventoryEntry(path, _TYPES[mode], mode, f"{algorithm}:{oid}"))
    return Inventory(tuple(entries), True)


def capture_branch(candidate_id: TypedID, path: object, ref: str, *,
                   store: StateRoot | None = None, git: str = "git") -> CapturedCandidate:
    """Capture the tree of one branch tip as a `git.branch` candidate.

    The tip commit and its tree are the identity. The ref name is only the label
    used to find it, kept as provenance: renaming the branch changes nothing,
    and a deleted label leaves the captured subject intact. The tip's parents
    and message identity are context values (15.03), so a gate that declares
    them goes stale when a rewrite changes only metadata or the base.
    """
    context = discover(path, git=git)
    cwd = Path(path)
    algorithm = context.observed.object_format
    tip = _commit(cwd, ref, git)
    tree = run_git(("rev-parse", f"{tip}^{{tree}}"), cwd, git=git).stdout.decode().strip()
    header, _, message = run_git(("cat-file", "commit", tip), cwd, git=git).stdout.partition(b"\n\n")
    parents = " ".join(f"{algorithm}:{line[7:].decode()}" for line in header.split(b"\n")
                       if line.startswith(b"parent "))
    inventory = _tree_inventory(cwd, tree, algorithm, git)
    return CapturedCandidate(
        candidate_id, "git.branch", inventory,
        Provenance(ADAPTER, VERSION, "immutable", (("git_dir", context.observed.git_dir),
                                                   ("source_ref", ref))
                   + _retain(cwd, inventory, store, git)),
        (("source_tip", f"{algorithm}:{tip}"), ("tree", f"{algorithm}:{tree}"),
         ("parents", parents), ("message", str(digest_bytes(message)))), "git.tree")


def capture_integration(candidate_id: TypedID, path: object, source: str, destination: str,
                        mode: str, *, options: tuple[str, ...] = (),
                        merge_base: str | None = None, store: StateRoot | None = None,
                        git: str = "git") -> CapturedCandidate:
    """Capture a proposed integration of `source` into `destination`.

    Identity is the exact tips, every merge base, the mode, the strategy options
    and the proposed result; ref names are provenance labels only.
    """
    if mode not in MODES:
        raise InvalidRequest(f"integration mode is one of {', '.join(MODES)}")
    options = strategy_options(options)
    if mode == "fast-forward" and options:
        raise InvalidRequest("a fast-forward performs no merge; strategy options do not apply")
    context = discover(path, git=git)
    cwd = Path(path)
    algorithm = context.observed.object_format
    source_tip, destination_tip = _commit(cwd, source, git), _commit(cwd, destination, git)
    bases = run_git(("merge-base", "--all", source_tip, destination_tip), cwd, git=git,
                    check=False).stdout.decode().split()
    if not bases:
        raise UnsupportedCapability("source and destination share no history")
    chosen = None
    if merge_base is not None:
        chosen = _commit(cwd, merge_base, git)
        if chosen not in bases:
            raise InvalidRequest(f"{merge_base!r} is not a merge base of the source and destination")
    elif len(bases) > 1 and mode != "fast-forward":
        # Criss-cross history: Git would synthesize a virtual base. Ask for an
        # explicit, inspected choice rather than qualifying an implicit one.
        raise UnsupportedCapability(f"{len(bases)} merge bases; name one explicitly with "
                                    "--merge-base after inspecting them")
    if mode != "fast-forward":
        drivers = _merge_git(("config", "--get-regexp", r"^merge\..+\.driver$"), cwd, git)
        if drivers.stdout.strip():
            raise UnsupportedCapability("custom merge drivers would run external programs; "
                                        "a proposed result is not computed with them")
    facts = [("mode", mode), ("strategy_options", json.dumps(list(options))),
             ("source_tip", f"{algorithm}:{source_tip}"),
             ("destination_tip", f"{algorithm}:{destination_tip}"),
             ("merge_bases", " ".join(f"{algorithm}:{b}" for b in sorted(bases))),
             ("merge_config", json.dumps([list(pair) for pair in MERGE_CONFIG]))]
    if chosen is not None:
        facts.append(("merge_base", f"{algorithm}:{chosen}"))
    if mode == "fast-forward":
        if destination_tip not in bases:
            raise Conflict("the destination is not an ancestor of the source; "
                           "a fast-forward is impossible")
        tree = run_git(("rev-parse", f"{source_tip}^{{tree}}"), cwd, git=git).stdout.decode().strip()
        inventory = _tree_inventory(cwd, tree, algorithm, git)
    else:
        merged = _merge_git(("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z",
                             *(("--merge-base", chosen) if chosen else ()),
                             *(f"-X{o}" for o in options), destination_tip, source_tip),
                            cwd, git)
        if merged.returncode not in (0, 1):
            # Missing objects, an old Git without `merge-tree --write-tree`, or an
            # option this Git cannot apply: fail explicitly, never fetch or guess.
            detail = merged.stderr.decode("utf-8", "backslashreplace").strip()
            raise UnsupportedCapability("git merge-tree could not compute the proposed result: "
                                        + (detail or f"exit {merged.returncode}"))
        parts = merged.stdout.split(b"\0")
        tree = parts[0].decode().strip()
        if merged.returncode == 1:
            names = sorted({p.decode("utf-8", "backslashreplace") for p in parts[1:] if p})
            inventory = Inventory(_tree_inventory(cwd, tree, algorithm, git).entries, False,
                                  ("merge has conflicts; the resolved result is unknown: "
                                   + ", ".join(names),))
        else:
            inventory = _tree_inventory(cwd, tree, algorithm, git)
    facts.append(("result_tree", f"{algorithm}:{tree}"))
    parents = [f"{algorithm}:{destination_tip}"]
    if mode == "merge":
        parents.append(f"{algorithm}:{source_tip}")
    elif mode == "fast-forward":
        parents = [f"{algorithm}:{source_tip}"]
    facts.append(("result_parents", " ".join(parents)))
    return CapturedCandidate(
        candidate_id, "git.integration", inventory,
        Provenance(ADAPTER, VERSION, "immutable", (("git_dir", context.observed.git_dir),
                                                   ("source_ref", source),
                                                   ("destination_ref", destination))
                   + _retain(cwd, inventory, store, git)),
        tuple(facts), "git.tree")


def integration_projection(candidate: CapturedCandidate) -> Projection:
    """Inputs of an integration-bound gate: the result plus its integration context.

    The destination tip, merge bases and mode are inputs, so evidence about the
    source alone, or about an older destination, cannot satisfy such a gate.
    """
    if candidate.kind != "git.integration":
        raise InvalidRequest("integration projections apply to integration candidates")
    context = dict(candidate.context)
    entries = [("result_tree", context["result_tree"]), ("mode", context["mode"]),
               ("strategy_options", context.get("strategy_options", "[]")),
               ("destination_tip", context["destination_tip"]),
               ("merge_bases", context["merge_bases"])]
    return Projection(tuple(entries), candidate.inventory.complete)


def capture_artifact(candidate_id: TypedID, root: StateRoot, files: tuple[tuple[str, str], ...],
                     *, receipt: tuple[tuple[str, str], ...] = ()) -> CapturedCandidate:
    """Capture named artifact files into owned objects as an `artifact` candidate.

    `files` maps each artifact name to an absolute file path; every file must
    exist. `receipt` may state relations such as the source candidate a build
    used; nothing is inferred when it is absent.
    """
    if not isinstance(files, tuple) or not files:
        raise InvalidRequest("an artifact names at least one file")
    entries = []
    for index, pair in enumerate(files):
        if not isinstance(pair, tuple) or len(pair) != 2:
            raise InvalidRequest("artifact files are (name, absolute path) pairs")
        name, location = pair
        # One capture per file, derived from the artifact candidate and position.
        capture = TypedID("capture", hashlib.sha256(
            f"{candidate_id}/{index}".encode()).hexdigest()[:32])
        record = handle(root, capture_file(root, capture, location).id).capture
        entries.append(InventoryEntry(name.encode("utf-8"), "file", "100644",
                                      str(record.object)))
    allowed = {"built_from", "builder", "build_receipt"}
    if any(key not in allowed for key, _ in receipt):
        raise InvalidRequest(f"receipt facts are limited to {', '.join(sorted(allowed))}")
    return CapturedCandidate(candidate_id, "artifact", Inventory(tuple(entries), True),
                             Provenance(ADAPTER, VERSION, "immutable", receipt),
                             materialization="store")


def merge_state(path: object, *, git: str = "git") -> dict:
    """HEAD, its ref, MERGE_HEAD and unmerged paths, read without changing anything."""
    context = discover(path, git=git)
    cwd = Path(context.observed.worktree or path)
    algorithm = context.observed.object_format
    found = run_git(("rev-parse", "--verify", "--quiet", "MERGE_HEAD"), cwd, git=git, check=False)
    unmerged = run_git(("ls-files", "-u", "-z"), cwd, git=git).stdout
    paths = sorted({row.split(b"\t", 1)[1].decode("utf-8", "backslashreplace")
                    for row in unmerged.split(b"\0") if b"\t" in row})
    squash = run_git(("rev-parse", "--git-path", "SQUASH_MSG"), cwd, git=git).stdout.decode().strip()
    return {"head": context.head.commit,  # Discovery already tags the object format.
            "squash": (cwd / squash).exists(),
            "ref": context.head.ref,
            "merge_head": (f"{algorithm}:{found.stdout.decode().strip()}"
                           if found.returncode == 0 else None),
            "unmerged": tuple(paths), "index": context.index, "cwd": str(cwd)}


def index_tree(path: object, *, index_file: object = None, git: str = "git") -> str:
    """The tree a commit of the index would record, from an index copy.

    `index_file` names an explicit index, such as the one Git hands a hook;
    otherwise the worktree's own index is read.
    """
    state = merge_state(path, git=git)
    algorithm = (state["head"] or "sha1:").split(":", 1)[0]
    with tempfile.TemporaryDirectory(prefix="ledgislate-index-") as temporary:
        copy = Path(temporary) / "index"
        shutil.copy2(index_file or state["index"], copy)
        tree = run_git(("write-tree",), Path(state["cwd"]), index_file=str(copy),
                       git=git).stdout.decode().strip()
    return f"{algorithm}:{tree}"


def capture_resolution(candidate_id: TypedID, path: object, previous: CapturedCandidate, *,
                       store: StateRoot | None = None, git: str = "git") -> CapturedCandidate:
    """Capture a stopped merge's staged resolution as the integration's result.

    The merge must still be the captured one: HEAD at the destination tip and
    MERGE_HEAD at the source tip, with no unmerged entries. The resolved tree
    is written from a copy of the index, which is never refreshed or changed.
    Gates whose inputs the resolution edited become stale on refresh.
    """
    mode = dict(previous.context).get("mode")
    if previous.kind != "git.integration" or mode not in ("merge", "squash"):
        raise InvalidRequest("a resolution belongs to a captured merge or squash integration")
    facts = dict(previous.context)
    state = merge_state(path, git=git)
    stopped = (state["merge_head"] == facts["source_tip"] if mode == "merge"
               else state["squash"] and state["merge_head"] is None)
    if not stopped or state["head"] != facts["destination_tip"]:
        raise Conflict(f"the repository is not stopped in the captured {mode} (HEAD at the "
                       "destination tip, with MERGE_HEAD at the source tip for a merge or "
                       "a staged squash)")
    if state["unmerged"]:
        raise InvalidRequest("unresolved conflicts remain: " + ", ".join(state["unmerged"]))
    cwd = Path(state["cwd"])
    algorithm = facts["result_tree"].split(":", 1)[0]
    with tempfile.TemporaryDirectory(prefix="ledgislate-resolution-") as temporary:
        copy = Path(temporary) / "index"
        shutil.copy2(state["index"], copy)
        tree = run_git(("write-tree",), cwd, index_file=str(copy), git=git).stdout.decode().strip()
    inventory = _tree_inventory(cwd, tree, algorithm, git)
    context = tuple((key, f"{algorithm}:{tree}" if key == "result_tree" else value)
                    for key, value in previous.context if key != "resolution")
    recorded = tuple(pair for pair in previous.provenance.facts
                     if pair[0] in ("git_dir", "source_ref", "destination_ref"))
    return CapturedCandidate(
        candidate_id, "git.integration", inventory,
        Provenance(ADAPTER, VERSION, "immutable", recorded + _retain(cwd, inventory, store, git)),
        context + (("resolution", "index"),), "git.tree")
