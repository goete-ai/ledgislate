"""Capture supported commit invocations without writing to the source repository.

Git itself selects the tree in a disposable, hook-free repository. Only the
necessary existing objects and index are copied; the source object store is
never an alternate (Git may freshen objects in alternates). Worktree files are
read by native noninteractive commit preparation, never checked out or staged
in the real index. This is capture, not the user's external commit action.
"""

from dataclasses import dataclass, replace
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zlib

from ledgislate.domain.candidates import CapturedCandidate, Inventory, InventoryEntry, Provenance
from ledgislate.domain.errors import Conflict, InvalidRequest, StorageFailure, UnsupportedCapability
from ledgislate.domain.identity import TypedID, digest_bytes
from ledgislate.storage.files import StateRoot
from ledgislate.storage.publication import stage_object

from .discovery import _LOCATION_OVERRIDES, discover, run_git
from .staged import _INTENT_TO_ADD, _TYPES, _index_entries, _tree

ADAPTER = "git.invocation"
VERSION = "1"
# These are content-selection capabilities, not a wrapper/finalization claim.
MODES = ("staged", "all", "paths", "only", "include")
_CONFIG = ("core.filemode", "core.symlinks", "core.ignorecase", "core.precomposeunicode",
           "core.ignorestat", "core.trustctime", "core.checkstat")
_ATTRIBUTES = ("filter", "text", "eol", "working-tree-encoding", "ident")


@dataclass(frozen=True, slots=True)
class Invocation:
    """Exact argv after ``git commit``, and its checked content-selection mode."""

    argv: tuple[str, ...]
    mode: str
    selection: tuple[str, ...]
    messages: tuple[str, ...] = ()  # Each -m/--message value, in order.
    amend: bool = False     # Replace HEAD: its parents, not HEAD, become the parents.
    no_edit: bool = False   # With --amend and no -m: reuse HEAD's message unedited.


def cleanup(text: bytes) -> bytes:
    """Git's `whitespace` cleanup (`git stripspace` without comment removal)."""
    lines, blank = [], False
    for line in text.split(b"\n"):
        line = line.rstrip(b" \t\n\v\f\r")
        if not line:
            blank = bool(lines)
            continue
        if blank:
            lines.append(b"")
        blank = False
        lines.append(line)
    return b"".join(line + b"\n" for line in lines)


def final_message(messages: tuple[str, ...]) -> bytes:
    """The commit message Git builds from -m values under its default cleanup.

    Each value is a paragraph. Without an editor Git's default cleanup mode is
    `whitespace`: trailing whitespace is removed, runs of blank lines collapse
    and leading/trailing blank lines are dropped (`git stripspace`). A message
    edited by a hook or other cleanup configuration is compared after the
    commit exists; this is the qualified expectation, not a final observation.
    """
    text = b""
    for value in messages:
        if text:
            text += b"\n"
        text += os.fsencode(value)
        if text and not text.endswith(b"\n"):
            text += b"\n"
    return cleanup(text)


def message_identity(message: bytes) -> str:
    """The comparable identity of a commit message's exact bytes."""
    return str(digest_bytes(message))


def parse_invocation(argv: object) -> Invocation:
    """A deliberately closed grammar; unknown options never become staged mode.

    Message strings and presentation flags are retained as invocation facts, not
    certified final metadata. `--amend` (12.04) replaces HEAD; interactive
    selection, external message files, signing and pathspec files belong to
    separate capabilities.
    """
    if (not isinstance(argv, tuple) or any(not isinstance(a, str) or "\0" in a for a in argv)):
        raise InvalidRequest("commit argv must be an immutable tuple of NUL-free strings")
    modes, paths, messages = set(), [], []
    at, terminated = 0, False
    long_modes = {"--all": "all", "--only": "only", "--include": "include"}
    flags = {"--quiet", "--verbose", "--allow-empty", "--allow-empty-message",
             "--no-verify", "--no-gpg-sign"}
    amend = "--amend" in argv[:argv.index("--")] if "--" in argv else "--amend" in argv
    no_edit = "--no-edit" in argv[:argv.index("--")] if "--" in argv else "--no-edit" in argv
    while at < len(argv):
        arg = argv[at]
        at += 1
        if terminated:
            paths.append(arg)
        elif arg == "--":
            terminated = True
        elif arg in long_modes:
            modes.add(long_modes[arg])
        elif arg in flags or arg in ("--amend", "--no-edit"):
            continue
        elif arg.startswith("--message="):
            messages.append(arg.split("=", 1)[1])
        elif arg == "--message":
            if at == len(argv):
                raise InvalidRequest("--message requires a value")
            messages.append(argv[at])
            at += 1
        elif arg.startswith("--"):
            raise UnsupportedCapability(f"unsupported commit option: {arg}")
        elif arg.startswith("-") and arg != "-":
            # Git's common -am/-qam forms, including attached message values.
            for offset, flag in enumerate(arg[1:], 1):
                if flag in "aoi":
                    modes.add({"a": "all", "o": "only", "i": "include"}[flag])
                elif flag in "qvn":
                    continue
                elif flag == "m":
                    if offset == len(arg) - 1:
                        if at == len(argv):
                            raise InvalidRequest("-m requires a value")
                        messages.append(argv[at])
                        at += 1
                    else:
                        messages.append(arg[offset + 1:])
                    break
                else:
                    raise UnsupportedCapability(f"unsupported commit option: -{flag} (in {arg})")
        else:
            paths.append(arg)
    for path in paths:
        if path.startswith(":(") and "attr:" in path.split(")", 1)[0]:
            raise UnsupportedCapability("attribute-based commit pathspecs are not supported")
    if len(modes) > 1:
        raise InvalidRequest("conflicting commit content options: --all, --only and --include")
    mode = next(iter(modes), "paths" if paths else "staged")
    if mode == "all" and paths:
        raise InvalidRequest("--all cannot be combined with commit pathspecs")
    # Git permits --amend --only without paths: rewrite HEAD from its own tree.
    if mode == "include" and not paths or mode == "only" and not paths and not amend:
        raise InvalidRequest(f"--{mode} requires pathspecs")
    if no_edit and not amend:
        raise UnsupportedCapability("--no-edit is supported only with --amend")
    selection = (() if mode in ("staged", "paths") else ("--" + mode,))
    if amend:
        selection = ("--amend",) + selection
    if paths:
        selection += ("--", *paths)
    return Invocation(argv, mode, selection, tuple(messages), amend, no_edit)


MATRIX = (
    ("staged, all, paths, only and include selection", "supported"),
    ("explicit alternate index", "supported"),
    ("first commit on an unborn branch", "supported: explicit empty parent vector"),
    ("detached HEAD", "supported: verified through HEAD"),
    ("--amend with -m or --no-edit", "supported: rewrite mapping recorded"),
    ("message from an editor", "message identity unknown; a message-bound gate refuses before Git"),
    ("author, committer or signature obligations", "not qualified"),
    ("unsupported option, merge/rebase/cherry-pick/revert in progress, sparse or split "
     "index, skip-worktree, fsmonitor, conversion attributes", "refused before Git"),
    ("case not ready, or profile action other than git.commit", "refused before Git"),
    ("reset, policy change, moved ref or index/source drift before launch",
     "refused before Git (not_launched)"),
    ("reset while Git runs, or before the outcome is observed",
     "observed-unqualified; the reset stands"),
    ("reset after a verified observation", "finalized from frozen facts; the reset stands"),
    ("hook or other writer changes tree, parents or bound message",
     "observed-unqualified; no reset, amend or revert"),
    ("competing commit makes Git fail", "unresolved; the other commit is not attributed"),
    ("same request run concurrently", "Git runs at most once; the other call reports pending"),
    ("native git commit naming a prepared action, with the owned hooks installed",
     "checked by pre-commit and the reference transaction, observed and finalized by "
     "post-commit"),
    ("native git commit --no-verify naming a prepared action, with the owned hooks",
     "pre-commit skipped; the reference transaction and post-commit still check and account"),
    ("native git commit without a named action, with hooks disabled, or in another clone",
     "unmatched or not observed; never attributed to a case"),
    ("merge made on a hosting service", "not enforced locally; 'action observe "
     "--imported-from' records it as imported"),
)


def capabilities() -> dict:
    """Detached capability information; performs no discovery or execution."""
    return {"adapter": ADAPTER, "version": VERSION, "modes": list(MODES),
            "alternate_index": "explicit absolute path", "pathspecs": "native argv grammar (except attribute magic)",
            "metadata": "final -m message identity bound as context 'message'; "
                        "author/committer/signature not qualified",
            "amend": "--amend with -m or --no-edit; parents are HEAD's parents",
            "unsupported": ["interactive/patch", "pathspec files", "message files",
                            "signing/author options", "sparse/split indexes",
                            "active merge/rebase/cherry-pick/revert",
                            "worktree conversion attributes or autocrlf",
                            "worktree selection with submodules", "attribute-based pathspecs", "fsmonitor",
                            "ambient Git location/pathspec overrides"],
            "coverage": ("'ledgislate git commit', explicit 'action observe'/'action "
                         "reconcile', and installed hooks for a native commit that names a "
                         "prepared action account for a commit (19.03). Any other native "
                         "commit is never inferred or qualified; installed hooks record it "
                         "only as unmatched. Merges on a hosted service are not enforced "
                         "locally; they can only be observed as imported."),
            # Each row: situation, and what happens. "before Git" refusals run nothing.
            "matrix": [list(row) for row in MATRIX]}


def _read(cwd: Path, git: str, *args: str, stdin: bytes | None = None,
          check: bool = True) -> subprocess.CompletedProcess:
    return run_git(("-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", *args),
                   cwd, git=git, stdin=stdin, check=check)


def _configuration(cwd: Path, git: str) -> dict[str, str]:
    """Every effective configuration value, read once (30.07).

    Reading configuration does not load an index or invoke fsmonitor. Do not
    override the very values being inspected with _read's safety switches.
    `--list -z` gives section and key names in lower case, and the last value
    of a key wins exactly as `config --get` reports it; a key without a value
    reads as "", also as `--get` reports it.
    """
    result = run_git(("config", "--list", "-z"), cwd, git=git, check=False, exact_config=True)
    if result.returncode:
        raise InvalidRequest("cannot read Git configuration: "
                             + result.stderr.decode(errors="replace"))
    values = {}
    for item in filter(None, result.stdout.split(b"\0")):
        name, _, value = item.partition(b"\n")
        values[name.decode("utf-8")] = value.decode("utf-8")
    return values


def _config(values: dict[str, str], name: str) -> str | None:
    return values.get(name)


def _guard(cwd: Path, git: str, invocation: Invocation, context) -> tuple[tuple[str, str], ...]:
    for name in ("GIT_LITERAL_PATHSPECS", "GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS",
                 "GIT_ICASE_PATHSPECS"):
        if name in os.environ:
            raise UnsupportedCapability(f"ambient {name} is unsupported; use explicit pathspec magic")
    values = _configuration(cwd, git)
    for name in ("core.fsmonitor", "core.sparsecheckout"):
        value = _config(values, name)
        if value is not None and value.lower() not in ("false", "no", "off", "0"):
            raise UnsupportedCapability(f"commit invocation capture does not support {name}={value}")
    git_dir = Path(context.observed.git_dir)
    if _read(cwd, git, "for-each-ref", "--format=%(refname)", "refs/replace/").stdout.strip() or (Path(context.observed.common_dir) / "info" / "grafts").exists():
        raise UnsupportedCapability("commit invocation capture does not support replacement objects or grafts")
    for name in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"):
        if (git_dir / name).exists():
            raise UnsupportedCapability(f"commit invocation capture does not support active {name}")
    config = tuple((name, value) for name in _CONFIG
                   if (value := _config(values, name)) is not None)
    if invocation.mode != "staged":
        autocrlf = _config(values, "core.autocrlf")
        if autocrlf is not None and autocrlf.lower() not in ("false", "no", "off", "0"):
            raise UnsupportedCapability("worktree commit selection with core.autocrlf is unsupported")
        # Inspect both attribute sources. check-attr parses but never runs a filter.
        # Include untracked attribute inputs too. No shell quoting.
        paths = run_git(("-c", "core.fsmonitor=false", "ls-files", "--cached", "--others",
                         "--full-name", "-z"), cwd, index_file=context.index, git=git).stdout
        for cached in ((), ("--cached",)):
            raw = run_git(("-c", "core.fsmonitor=false", "check-attr", "-z", *cached,
                           "--stdin", *_ATTRIBUTES), cwd, index_file=context.index,
                          git=git, stdin=paths).stdout
            fields = raw.split(b"\0")
            if fields[-1] != b"" or (len(fields) - 1) % 3:
                raise UnsupportedCapability("Git returned an invalid attribute inventory")
            for at in range(0, len(fields) - 1, 3):
                path, name, value = fields[at:at + 3]
                if value not in (b"unspecified", b"unset"):
                    raise UnsupportedCapability(
                        "worktree commit selection with conversion attributes is unsupported: "
                        f"{os.fsdecode(path)} {name.decode()}={os.fsdecode(value)}")
    return config


def _objects(cwd: Path, git: str, oids: set[str]) -> dict[str, tuple[str, bytes]]:
    """Read and verify exact local objects, without replacement objects or fetching."""
    names = sorted(oids)
    if not names:
        return {}
    raw = _read(cwd, git, "--no-replace-objects", "cat-file", "--batch",
                stdin=b"".join(name.encode() + b"\n" for name in names)).stdout
    return _decode_objects(raw, names)


def _decode_objects(raw: bytes, names: list[str]) -> dict[str, tuple[str, bytes]]:
    found, position = {}, 0
    for expected in names:
        stop = raw.find(b"\n", position)
        if stop < 0:
            raise UnsupportedCapability("Git returned a truncated object inventory")
        header = raw[position:stop].split()
        if header[-1:] == [b"missing"]:
            raise UnsupportedCapability(f"object {expected} is unavailable locally")
        if len(header) != 3 or header[0].decode() != expected:
            raise UnsupportedCapability("Git returned an unexpected object identity")
        kind, size = header[1].decode(), int(header[2])
        body = raw[stop + 1:stop + 1 + size]
        if len(body) != size or raw[stop + 1 + size:stop + 2 + size] != b"\n":
            raise UnsupportedCapability("Git returned truncated object bytes")
        algorithm = "sha1" if len(expected) == 40 else "sha256"
        if hashlib.new(algorithm, f"{kind} {size}\0".encode() + body).hexdigest() != expected:
            raise UnsupportedCapability(f"object {expected} failed identity verification")
        found[expected] = (kind, body)
        position = stop + 2 + size
    return found


def _index_snapshot(path: str) -> tuple[bytes | None, int | None]:
    try:
        with Path(path).open("rb") as reader:
            modified = os.fstat(reader.fileno()).st_mtime_ns
            return reader.read(), modified
    except FileNotFoundError:
        return None, None
    except OSError as error:
        raise StorageFailure(f"cannot read effective index {path}: {error}") from None


def _check_index_format(raw: bytes | None, algorithm: str) -> None:
    """Reject split/sparse indexes from bytes, before Git can freshen them.

    Locate extensions using the documented v2/v3 entry padding or v4 compressed
    pathname framing. This only checks supported framing/capabilities; native
    Git remains the authority for the entries and their eventual commit tree.
    https://git-scm.com/docs/index-format
    """
    if raw is None:
        return
    hash_size = {"sha1": 20, "sha256": 32}.get(algorithm)
    if hash_size is None:
        raise UnsupportedCapability(f"unsupported index object format {algorithm}")
    end = len(raw) - hash_size
    if end < 12 or raw[:4] != b"DIRC":
        raise InvalidRequest("the effective index has an invalid header")
    version = int.from_bytes(raw[4:8], "big")
    if version not in (2, 3, 4):
        raise UnsupportedCapability(f"unsupported index format version {version}")
    count = int.from_bytes(raw[8:12], "big")
    at = 12
    for _ in range(count):
        start = at
        at += 40 + hash_size
        if at + 2 > end:
            raise InvalidRequest("the effective index has a truncated entry")
        flags = int.from_bytes(raw[at:at + 2], "big")
        at += 2
        if flags & 0x4000:
            if version == 2 or at + 2 > end:
                raise InvalidRequest("the effective index has invalid extended flags")
            extended = int.from_bytes(raw[at:at + 2], "big")
            if extended & 0x4000:
                raise UnsupportedCapability("commit invocation capture does not support skip-worktree entries")
            at += 2
        if version == 4:
            # Only framing is needed; Git reconstructs the compressed names.
            while at < end and raw[at] & 0x80:
                at += 1
            at += 1
        nul = raw.find(b"\0", at, end)
        if nul < 0:
            raise InvalidRequest("the effective index has a truncated pathname")
        at = nul + 1
        if version != 4:
            at = start + ((at - start + 7) // 8) * 8
        if at > end:
            raise InvalidRequest("the effective index has truncated entry padding")
    while at < end:
        if at + 8 > end:
            raise InvalidRequest("the effective index has a truncated extension")
        signature = raw[at:at + 4]
        size = int.from_bytes(raw[at + 4:at + 8], "big")
        at += 8 + size
        if at > end:
            raise InvalidRequest("the effective index has a truncated extension body")
        if signature in (b"link", b"sdir"):
            kind = "split" if signature == b"link" else "sparse"
            raise UnsupportedCapability(f"commit invocation capture does not support {kind} indexes")
        if not 65 <= signature[0] <= 90:
            raise UnsupportedCapability(f"unsupported mandatory index extension {signature!r}")


def _copy_index(path: Path, snapshot: tuple[bytes | None, int | None]) -> None:
    raw, modified = snapshot
    if raw is not None:
        path.write_bytes(raw)
        # Git's racy-clean decisions depend on the index's timestamp. A freshly
        # timestamped copy can incorrectly trust same-size/same-mtime work files.
        os.utime(path, ns=(modified, modified))


def _inspect_index(cwd: Path, git: str, invocation: Invocation, context,
                   snapshot: tuple[bytes | None, int | None]):
    """All index-loading inspection uses a frozen private copy, not the real index.

    In particular, even a rejected split index must not have its shared-index
    timestamp refreshed. A concurrent replacement of the source index cannot
    change the already copied index read by check-attr or ls-files.
    """
    _check_index_format(snapshot[0], context.observed.object_format)
    with tempfile.TemporaryDirectory(prefix="ledgislate-index-") as temporary:
        index = Path(temporary) / "index"
        _copy_index(index, snapshot)
        observed = replace(context, index=str(index))
        config = _guard(cwd, git, invocation, observed)
        entries = _index_entries(observed, cwd, git)
        return config, entries


def _native_selection(worktree: Path, cwd: Path, git: str, executable: str, algorithm: str,
                      invocation: Invocation, context, config, entries, original_index):
    """Let native Git select the commit in a disposable, hook-free repository.

    Returns the tree, the parents, the inventory, the blob bytes, and the
    objects read (HEAD's body is needed for `--amend --no-edit`).
    """
    oids = {oid for _, mode, oid, _, _ in entries if mode != "160000"}
    if context.head.commit:
        head = context.head.commit.split(":", 1)[1]
        oids.add(head)
        listed = _read(worktree, git, "--no-replace-objects", "ls-tree", "-r", "-t", "-z", head).stdout
        # HEAD's root tree does not appear in ls-tree's recursive output.
        root_tree = _read(worktree, git, "--no-replace-objects", "rev-parse", head + "^{tree}").stdout.strip().decode()
        oids.add(root_tree)
        for row in filter(None, listed.split(b"\0")):
            meta, _ = row.split(b"\t", 1)
            mode, _, oid = meta.split()
            if mode != b"160000":
                oids.add(oid.decode())
        if invocation.amend:
            # Git reads the replaced commit's parents (and their root trees)
            # to reuse them as the new commit's parents.
            body = _objects(worktree, git, {head})[head][1].split(b"\n\n", 1)[0]
            parents = {line[7:].decode() for line in body.split(b"\n")
                       if line.startswith(b"parent ")}
            for parent, (_, data) in _objects(worktree, git, parents).items():
                oids.add(parent)
                oids.add(data.split(b"\n", 1)[0][5:].decode())  # Its first line: "tree <oid>".
                # Git compares the amended tree with the parent's to refuse an empty
                # amend, which reads the parent's nested trees too (19.03).
                nested = _read(worktree, git, "--no-replace-objects", "ls-tree", "-r", "-t",
                               "-d", "-z", parent).stdout
                oids.update(row.split(b"\t", 1)[0].split()[2].decode()
                            for row in filter(None, nested.split(b"\0")))
    objects = _objects(worktree, git, oids)
    with tempfile.TemporaryDirectory(prefix="ledgislate-commit-") as temporary:
        private = Path(temporary)
        git_dir = private / "git"
        environment = {"PATH": os.defpath, "HOME": str(private), "LC_ALL": "C",
                       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                       "GIT_ATTR_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
                       "GIT_NO_LAZY_FETCH": "1", "GIT_NO_REPLACE_OBJECTS": "1",
                       "GIT_OPTIONAL_LOCKS": "0", "GIT_DIR": str(git_dir),
                       "GIT_WORK_TREE": str(worktree), "GIT_INDEX_FILE": str(git_dir / "index"),
                       "GIT_AUTHOR_NAME": "capture", "GIT_AUTHOR_EMAIL": "capture@invalid",
                       "GIT_COMMITTER_NAME": "capture", "GIT_COMMITTER_EMAIL": "capture@invalid"}

        def native(*arguments: str, data: bytes = b"") -> bytes:
            command = [executable, "-c", "core.hooksPath=" + str(private / "no-hooks"),
                       "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
                       "-c", "commit.gpgSign=false", "-c", "gc.auto=0",
                       "-c", "maintenance.auto=false", "-c", "core.attributesFile=" + os.devnull]
            for key, value in config:
                command.extend(("-c", key + "=" + value))
            try:
                result = subprocess.run([*command, *arguments], cwd=cwd, env=environment,
                                        input=data, capture_output=True, timeout=30, check=False)
            except (OSError, subprocess.TimeoutExpired) as error:
                raise StorageFailure(f"native commit selection could not run: {error}") from None
            if result.returncode:
                raise InvalidRequest("native commit selection refused: " +
                                     result.stderr.decode("utf-8", "backslashreplace").strip())
            return result.stdout

        native("init", "--quiet", "--template=", "--object-format=" + algorithm)
        _copy_index(git_dir / "index", original_index)
        if context.head.commit:
            (git_dir / "HEAD").write_text(head + "\n", encoding="ascii")
        for oid, (kind, body) in objects.items():
            destination = git_dir / "objects" / oid[:2] / oid[2:]
            destination.parent.mkdir(exist_ok=True)
            destination.write_bytes(zlib.compress(f"{kind} {len(body)}\0".encode() + body))
        # No source hooks/config, editor, signing, filters or external action.
        # --allow-empty makes content capture independent of no-change policy.
        native("commit", "--quiet", "--allow-empty", "--no-gpg-sign", "-m",
               "ledgislate private content capture", *invocation.selection)
        tree = native("rev-parse", "HEAD^{tree}").strip().decode()
        # The native private commit is the parent oracle too: HEAD for an
        # ordinary commit, HEAD's own parents for --amend, none for a first one.
        produced = native("cat-file", "commit", "HEAD").split(b"\n\n", 1)[0]
        parents = " ".join(f"{algorithm}:{line[7:].decode()}" for line in produced.split(b"\n")
                           if line.startswith(b"parent "))
        listed = native("ls-tree", "-r", "-z", "--full-tree", "HEAD")
        inventory_entries = []
        for row in filter(None, listed.split(b"\0")):
            meta, name = row.split(b"\t", 1)
            mode, _, oid = meta.decode("ascii").split()
            if mode not in _TYPES:
                raise UnsupportedCapability(f"unsupported effective commit mode {mode}")
            inventory_entries.append(InventoryEntry(name, _TYPES[mode], mode, f"{algorithm}:{oid}"))
        inventory = Inventory(tuple(inventory_entries), True)
        blob_ids = sorted({e.identity.split(":", 1)[1] for e in inventory.entries
                           if e.type != "gitlink"})
        captured_objects = _decode_objects(native("cat-file", "--batch",
            data=b"".join(oid.encode() + b"\n" for oid in blob_ids)), blob_ids) if blob_ids else {}
        if any(kind != "blob" for kind, _ in captured_objects.values()):
            raise UnsupportedCapability("effective commit inventory names a non-blob file")
        blobs = {algorithm + ":" + oid: body for oid, (_, body) in captured_objects.items()}

    return tree, parents, inventory, blobs, objects


def _staged_only(invocation: Invocation) -> bool:
    """Whether Git would commit the index unchanged on top of HEAD (30.07).

    True without a pathspec, `-a`/`-o`/`-i` or `--amend`; messages and the
    other accepted flags do not change the tree or the parents.
    """
    return invocation.mode == "staged" and not invocation.amend


def _staged_selection(worktree: Path, git: str, algorithm: str, context, entries
                      ) -> tuple[str, str, Inventory]:
    """The ordinary staged commit, computed without rebuilding Git's objects (30.07).

    With no pathspec, no `-a`/`-o`/`-i` and no `--amend`, `git commit` records
    exactly the frozen index's entries (intent-to-add excluded) on top of
    HEAD. The tree is hashed from those entries as the staged adapter does,
    the objects they name are checked present without reading their bytes,
    and the parent is the observed HEAD; the same refusals as the native path
    apply first. Nothing is copied or recompressed.
    """
    committed = []
    for path, mode, oid, _, flags in entries:
        if mode not in _TYPES:
            raise UnsupportedCapability(f"unsupported effective commit mode {mode}")
        if flags & _INTENT_TO_ADD:
            continue  # Git commits without intent-to-add entries.
        committed.append((path, mode, oid))
    names = sorted({oid for _, mode, oid in committed if mode != "160000"})
    if names:
        listed = _read(worktree, git, "--no-replace-objects", "cat-file",
                       "--batch-check=%(objectname) %(objecttype)",
                       stdin=b"".join(name.encode() + b"\n" for name in names)).stdout
        rows = listed.decode("ascii", "replace").splitlines()
        if len(rows) != len(names):
            raise UnsupportedCapability("Git returned a truncated object inventory")
        for expected, row in zip(names, rows):
            if row.endswith(" missing"):
                raise UnsupportedCapability(f"object {expected} is unavailable locally")
            if row.split() != [expected, "blob"]:
                raise UnsupportedCapability("effective commit inventory names a non-blob file")
    tree = _tree([(path, mode, bytes.fromhex(oid)) for path, mode, oid in committed], algorithm)
    inventory = Inventory(tuple(InventoryEntry(path, _TYPES[mode], mode, f"{algorithm}:{oid}")
                                for path, mode, oid in committed), True)
    return tree, context.head.commit or "", inventory


def capture_invocation(candidate_id: TypedID, path: object, argv: tuple[str, ...], *,
                       index_file: object = None, store: StateRoot | None = None,
                       git: str = "git") -> CapturedCandidate:
    """Capture native commit selection. Only ``store`` (when supplied) is retained.

    ``path`` is the absolute invocation directory, including its relative-path
    prefix. An alternate index must be explicit; ambient Git locations are not
    an invocation. Without a store this is read-only inventory inspection; new
    blobs are not promised to remain materializable after the call.
    """
    invocation = parse_invocation(argv)
    for name in sorted(_LOCATION_OVERRIDES):
        # An explicit index is the captured invocation, not the caller's shell.
        if name == "GIT_INDEX_FILE" and index_file is not None:
            continue
        if name in os.environ:
            raise UnsupportedCapability(
                f"ambient {name} is unsupported for commit capture; name the repository and index explicitly")
    context = discover(path, index_file=index_file, git=git)
    if context.bare:
        raise UnsupportedCapability("a bare repository has no commit index")
    cwd = Path(path).resolve()
    worktree = Path(context.observed.worktree)
    if not cwd.is_relative_to(worktree):
        raise InvalidRequest("commit invocation directory must be inside its worktree")
    original_index = _index_snapshot(context.index)
    config, entries = _inspect_index(worktree, git, invocation, context, original_index)
    if any(stage for _, _, _, stage, _ in entries):
        raise Conflict("the index has unmerged entries; resolve them before capture")
    if any(flags & 0x40000000 for _, _, _, _, flags in entries):
        raise UnsupportedCapability("commit invocation capture does not support skip-worktree entries")
    if invocation.mode != "staged" and any(mode == "160000" for _, mode, _, _, _ in entries):
        raise UnsupportedCapability("worktree commit selection with submodules is unsupported")
    if invocation.amend and not context.head.commit:
        raise InvalidRequest("--amend needs an existing HEAD commit; an initial commit has none")
    executable = shutil.which(git)
    if executable is None:
        raise UnsupportedCapability(f"Git executable is unavailable: {git}")
    executable = os.path.realpath(executable)
    version = _read(worktree, executable, "--version").stdout.strip().decode()
    algorithm = context.observed.object_format
    objects, blobs = {}, None
    if _staged_only(invocation):
        # The ordinary staged commit, including the pre-commit hook's empty
        # argv: no private repository (30.07). Bytes are read only to retain.
        tree, parents, inventory = _staged_selection(worktree, git, algorithm, context,
                                                     entries)
    else:
        tree, parents, inventory, blobs, objects = _native_selection(
            worktree, cwd, git, executable, algorithm, invocation, context, config, entries,
            original_index)

    # Mutable inputs are checked again outside any ledger publication lock. A
    # staged-only selection reads nothing but the index snapshot, and its guard
    # never loads the index, so its configuration is rechecked directly (30.07).
    if (discover(path, index_file=index_file, git=git) != context
            or _index_snapshot(context.index) != original_index
            or (_guard(worktree, git, invocation, context) if _staged_only(invocation)
                else _inspect_index(worktree, git, invocation, context, original_index)[0])
            != config):
        raise Conflict("commit invocation context/index/config changed during capture; capture again")
    facts = [("git_dir", context.observed.git_dir), ("worktree", str(worktree)),
             ("index", context.index), ("head", context.head.state), ("cwd", str(cwd)),
             ("git", executable), ("git_version", version), ("mode", invocation.mode),
             ("argv", json.dumps(argv, ensure_ascii=True, separators=(",", ":"))),
             ("metadata", "message identity from -m when given; author/committer/signature "
                          "not qualified")]
    if context.head.ref:
        facts.append(("ref", context.head.ref))
    if store is not None:
        if not isinstance(store, StateRoot):
            raise InvalidRequest("commit blob retention needs an admitted state root")
        if store.path == worktree:
            raise UnsupportedCapability("effective commit source overlaps local ledger state")
        if store.path.is_relative_to(worktree):
            prefix = os.fsencode(str(store.path.relative_to(worktree)))
            if any(e.path == prefix or e.path.startswith(prefix + b"/") for e in inventory.entries):
                raise UnsupportedCapability("effective commit includes local ledger state; nothing was published")
        if blobs is None:
            names = sorted({e.identity.split(":", 1)[1] for e in inventory.entries
                            if e.type != "gitlink"})
            blobs = {algorithm + ":" + oid: body
                     for oid, (_, body) in _objects(worktree, git, set(names)).items()}
        retained = {identity: str(stage_object(store, body, token="commitcapture")) for identity, body in sorted(blobs.items())}
        facts.append(("owned_git_blobs", json.dumps(retained, sort_keys=True, separators=(",", ":"))))
    if not invocation.amend and parents != (context.head.commit or ""):
        raise Conflict("native commit parents differ from the observed HEAD; capture again")
    message = None
    if invocation.messages:
        message = final_message(invocation.messages)
    elif invocation.amend and invocation.no_edit:
        head = context.head.commit.split(":", 1)[1]  # An amend always has a HEAD commit.
        message = cleanup(objects[head][1].split(b"\n\n", 1)[1]
                          if b"\n\n" in objects[head][1] else b"")
    return CapturedCandidate(candidate_id, "git.commit", inventory,
                             Provenance(ADAPTER, VERSION, "immutable", tuple(facts)),
                             (("tree", algorithm + ":" + tree), ("parents", parents),
                              ("invocation", json.dumps(argv, ensure_ascii=True, separators=(",", ":"))),
                              ("invocation_cwd", str(cwd)), ("invocation_index", context.index))
                             + ((("message", message_identity(message)),)
                                if message is not None else ())
                             + ((("amends", context.head.commit),) if invocation.amend else ()),
                             "git.invocation")


class CommitInvocationAdapter:
    """Explicit registry adapter; never imports plugins or executes a user action."""

    contract = 1
    name = ADAPTER
    version = VERSION
    kinds = ("git.commit",)
    capabilities = ("capture",)

    def capture(self, candidate_id: TypedID, kind: str, request: tuple) -> CapturedCandidate:
        if kind != "git.commit":
            raise UnsupportedCapability(f"{ADAPTER} captures only git.commit")
        options = dict(request)
        if set(options) - {"path", "index", "argv"} or not {"path", "argv"} <= set(options):
            raise InvalidRequest("a commit invocation request needs path and JSON argv, optionally index")
        try:
            argv = json.loads(options["argv"])
        except (ValueError, TypeError):
            raise InvalidRequest("commit argv must be a JSON string array") from None
        if not isinstance(argv, list):
            raise InvalidRequest("commit argv must be a JSON string array")
        return capture_invocation(candidate_id, options["path"], tuple(argv),
                                  index_file=options.get("index"))
