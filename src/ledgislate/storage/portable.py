"""Portable export and explicit import of qualification records (17.03).

An export is an uncompressed tar archive whose `MANIFEST.json` declares its
format, its source (the state root's first generation, the exported
generation and sequence), its scope (the selected cases and whether payloads
are included) and an integrity inventory: the SHA-256 and size of every
other member. Members are regular files only, under fixed names:

    cases/QUALIFICATION.json       the case projection, exactly as published
    captures/CAPTURE.json          retained capture records
    tombstones/CAPTURE.json        policy deletions of those captures
    derivations/CAPTURE.json       derivation records (with their originals)
    objects/sha256/HEX             payload bytes (full exports only)
    policies/HEX.json              retained policy revisions

A metadata-only export states every payload it leaves out, as does a full
export for payloads that are deleted by policy or unavailable.

Import never trusts an archive. Everything is validated in memory before
anything is written:

- member names, types, duplicates and the inventory;
- schemas and digests;
- case decoding through the shared domain types;
- completeness;
- conflicts with local records.

A case already present with identical facts is reported, not duplicated. A
case or capture whose local facts differ is a conflicting history and is
refused. Imported cases keep their identities, results, reset epochs and
action history, and are published through the ordinary publisher with an
import receipt naming their source. They are never selected for, or matched
to, a local repository. Attaching one to a local worktree is an explicit
`--attach`, which rebinds only its context. Imported cases are read-only:
no local command can change, extend or act on them (see
`cases.imported_cases`).
"""

from __future__ import annotations

import io
import os
import re
import tarfile

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest, LedgislateError
from ledgislate.domain.identity import (canonical_json, digest_bytes, parse_canonical,
                                        parse_digest, parse_id)

from .files import FileOps, StateRoot, _OS, read_regular, sync_directory, write_durable
from .publication import _exists, _manifest, read_root

FORMAT = "ledgislate.portable.v1"
MANIFEST = "MANIFEST.json"
IMPORT_WORKFLOW = "records.import"
MAX_MEMBERS = 100_000
_NAMES = re.compile(r"(?:cases/qual_[0-9a-f]{32}|captures/cap_[0-9a-f]{32}"
                    r"|tombstones/cap_[0-9a-f]{32}|derivations/cap_[0-9a-f]{32}"
                    r"|policies/[0-9a-f]{64})\.json|objects/sha256/[0-9a-f]{64}")


# --- export ---------------------------------------------------------------------

class _Streamed:
    """An exported object, verified when planned and streamed into the archive (27.04)."""

    __slots__ = ("digest", "size")

    def __init__(self, digest, size: int):
        self.digest, self.size = digest, size


class _Reader:
    """A file-like reader over verified object chunks, for `tarfile.addfile`."""

    def __init__(self, chunks):
        self.chunks, self.current, self.position = chunks, b"", 0

    def read(self, size: int = -1) -> bytes:
        parts = []
        while size != 0:
            if self.position >= len(self.current):
                self.current, self.position = next(self.chunks, None), 0
                if self.current is None:
                    self.current = b""
                    break
            available = len(self.current) - self.position
            take = available if size < 0 else min(size, available)
            parts.append(self.current[self.position:self.position + take])
            self.position += take
            if size > 0:
                size -= take
        return b"".join(parts)

    @property
    def drained(self) -> bool:
        return self.position >= len(self.current)


def export_records(root: StateRoot, cases=None, *, metadata_only: bool = False,
                   ops: FileOps = _OS) -> tuple[bytes, dict]:
    """The archive bytes and its manifest for the named (or every) case."""
    buffer = io.BytesIO()
    manifest = _export(root, cases, metadata_only, buffer, ops)
    return buffer.getvalue(), manifest


def export_to(root: StateRoot, output, cases=None, *, metadata_only: bool = False,
              ops: FileOps = _OS) -> tuple[int, dict]:
    """Write the archive to a new file, streaming payloads (27.04); its size and manifest.

    The file is created exclusively, never overwritten, and removed again if
    the export fails, so a partial archive is never left behind.
    """
    try:
        descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                             | os.O_CLOEXEC, 0o600)
    except FileExistsError:
        raise InvalidRequest(f"{output} already exists; exports never overwrite") from None
    except OSError as error:
        from ledgislate.domain.errors import StorageFailure
        raise StorageFailure(f"cannot create {output}: {error.strerror}") from None
    try:
        with os.fdopen(descriptor, "wb") as sink:
            manifest = _export(root, cases, metadata_only, sink, ops)
            sink.flush()
            os.fsync(sink.fileno())
            size = sink.tell()
    except BaseException:
        try:
            os.unlink(output)
        except OSError:
            pass
        raise
    return size, manifest


def _export(root: StateRoot, cases, metadata_only: bool, sink, ops: FileOps) -> dict:
    from ledgislate.domain.cases import CaseBook
    from ledgislate.domain.holds import case_references
    from .cases import load_cases
    from .evidence import directory_manifest, parse_capture_record
    from .snapshots import snapshot, transactions
    if not isinstance(root, StateRoot):
        raise InvalidRequest("export needs an admitted state root")
    head = read_root(root, ops=ops)
    if head is None:
        raise InvalidRequest("an empty store has nothing to export")
    from .losses import audit_receipts
    history = transactions(root, ops=ops)
    acknowledgements = audit_receipts(history)
    book = load_cases(root)
    known = {str(c.id): c for c in book.cases}
    names = sorted(known) if cases is None else sorted(dict.fromkeys(cases))
    unknown = [n for n in names if n not in known]
    if unknown or (not names and not (cases is None and acknowledgements)):
        raise InvalidRequest("export names at least one recorded case"
                             + (f"; unknown: {', '.join(unknown)}" if unknown else ""))
    view = snapshot(root, history=False, verify_objects=False, ops=ops)
    projections = {p.qualification: p for p in view.projections}
    members, absent = {}, {}
    for name in names:
        projection = projections[name]
        if projection.data is None:
            raise IntegrityFailure(f"case {name} has no intact projection; run 'ledgislate "
                                   "diagnose'")
        # The case's schema-1 value, whatever the root stores (31.07): a schema-2
        # record is exported as the whole case it stands for, so an archive does
        # not depend on the source's storage format.
        members[f"cases/{name}.json"] = projection.full or projection.data
    work = sorted({c for n in names
                   for c in case_references(CaseBook((known[n],), ()))})
    captures = set()
    while work:
        capture = work.pop()
        if capture in captures:
            continue
        captures.add(capture)
        for folder in ("tombstones", "derivations"):
            path = root.path / folder / f"{capture}.json"
            if _exists(path, ops):
                data = read_regular(path, ops=ops)
                members[f"{folder}/{capture}.json"] = data
                if folder == "derivations":
                    original = parse_canonical(data).get("original")
                    if isinstance(original, str):
                        work.append(original)
    from .cases import _execution_references
    # Objects the cases' own records reference (candidate Git blobs, execution
    # output and report payloads); a publication requires them to be present.
    record_objects = sorted({r.digest for n in names
                             for r in _execution_references(known[n], None)}, key=str)
    for digest in record_objects:
        _payload(root, digest, members, absent, metadata_only, False, ops)
    for capture in sorted(captures):
        path = root.path / "staging" / f"{capture}.json"
        if not _exists(path, ops):
            raise IntegrityFailure(f"capture record {capture} is missing; run 'ledgislate "
                                   "diagnose' before exporting")
        data = read_regular(path, ops=ops)
        record = parse_capture_record(data, parse_id(capture, "capture"))
        members[f"captures/{capture}.json"] = data
        objects = [record.object]
        deleted = f"tombstones/{capture}.json" in members
        if record.kind == "directory" and not deleted:
            try:
                manifest = directory_manifest(root, record, ops=ops)
                objects += [parse_digest(e[3]) for e in manifest["entries"] if e[1] == "file"]
            except LedgislateError:
                pass  # The manifest itself is reported absent below.
        for digest in objects:
            _payload(root, digest, members, absent, metadata_only, deleted, ops)
    for text in _manifest(root, head, ops)["policies"]:
        digest = parse_digest(text)
        path = root.path / "policy" / f"{digest.hex}.json"
        if _exists(path, ops):
            members[f"policies/{digest.hex}.json"] = read_regular(path, ops=ops)
    first = history[0]
    manifest = {
        "schema": 1, "format": FORMAT,
        "source": {"store": str(first.generation), "generation": str(head.generation),
                   "sequence": head.sequence},
        "scope": {"cases": names, "payloads": "metadata_only" if metadata_only else "full"},
        "cases": {n: {"projection": str(digest_bytes(members[f"cases/{n}.json"])), "context": known[n].context,
                      "state": known[n].state} for n in names},
        "captures": sorted(captures), "absent_payloads": dict(sorted(absent.items())),
        "source_loss_acknowledgements": acknowledgements,
        "inventory": {name: ({"sha256": data.digest.hex, "size": data.size}
                             if isinstance(data, _Streamed)
                             else {"sha256": digest_bytes(data).hex, "size": len(data)})
                      for name, data in sorted(members.items())},
        "note": "imported records stay imported: they never clear local gates or enforce "
                "local actions, and missing payloads are not evidence"}
    _tar(root, {MANIFEST: canonical_json(manifest), **members}, sink, ops)
    return manifest


def _payload(root, digest, members, absent, metadata_only, deleted, ops) -> None:
    key = f"objects/sha256/{digest.hex}"
    if key in members or str(digest) in absent:
        return
    if metadata_only:
        absent[str(digest)] = "not_exported"
        return
    if deleted:
        absent[str(digest)] = "deleted_by_policy"
        return
    from .representations import verify_object
    try:
        size = verify_object(root, digest, ops=ops)  # Streamed now, and again when written.
    except LedgislateError:
        size = None
    if size is None:
        absent[str(digest)] = "unavailable"
    else:
        members[key] = _Streamed(digest, size)


def _tar(root: StateRoot, members: dict, sink, ops: FileOps) -> None:
    """A deterministic tar of regular files: fixed order, owner, mode and time.

    Object payloads stream from the store in chunks and are verified again as
    they are written; a payload that changed meanwhile aborts the export.
    """
    from .representations import iter_object
    with tarfile.open(fileobj=sink, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for name in [MANIFEST] + sorted(n for n in members if n != MANIFEST):
            data = members[name]
            info = tarfile.TarInfo(name)
            info.mode, info.mtime = 0o644, 0
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            if isinstance(data, _Streamed):
                info.size = data.size
                chunks = iter_object(root, data.digest, ops=ops)
                reader = _Reader(chunks)
                archive.addfile(info, reader)
                # Finish the iteration, so its digest check runs; nothing may be left.
                if not reader.drained or next(chunks, None) is not None:
                    raise IntegrityFailure(f"object {data.digest} grew while exporting")
            else:
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))


# --- import ---------------------------------------------------------------------

def read_archive(data: bytes) -> tuple[dict, dict[str, bytes]]:
    """Validate an archive completely in memory; returns its manifest and members."""
    if not isinstance(data, bytes):
        raise InvalidRequest("an archive is bytes")
    try:
        archive = tarfile.open(fileobj=io.BytesIO(data), mode="r:")
    except (tarfile.TarError, EOFError) as error:
        raise InvalidRequest(f"not an uncompressed portable archive: {error}") from None
    members: dict[str, bytes] = {}
    with archive:
        try:
            infos = archive.getmembers()
        except (tarfile.TarError, EOFError) as error:
            raise InvalidRequest(f"the archive is truncated or malformed: {error}") from None
        if len(infos) > MAX_MEMBERS:
            raise InvalidRequest("the archive has too many members")
        for info in infos:
            name = info.name
            if name.startswith("/") or "\\" in name or any(
                    part in ("", ".", "..") for part in name.split("/")):
                raise InvalidRequest(f"refused archive member path {name!r}")
            if not info.isreg():
                raise InvalidRequest(f"refused archive member {name!r}: only regular files "
                                     "are allowed (no links, directories or devices)")
            if name != MANIFEST and not _NAMES.fullmatch(name):
                raise InvalidRequest(f"refused unexpected archive member {name!r}")
            if name in members:
                raise InvalidRequest(f"refused duplicate archive member {name!r}")
            handle = archive.extractfile(info)
            members[name] = handle.read() if handle is not None else b""
    if MANIFEST not in members:
        raise InvalidRequest("the archive has no MANIFEST.json")
    try:
        manifest = parse_canonical(members.pop(MANIFEST))
    except LedgislateError as error:
        raise InvalidRequest(f"MANIFEST.json is malformed: {error.message}") from None
    if type(manifest) is not dict or manifest.get("format") != FORMAT or manifest.get(
            "schema") != 1:
        raise InvalidRequest("unknown portable archive format or schema; it is not interpreted")
    for key in ("source", "scope", "cases", "captures", "absent_payloads", "inventory"):
        if key not in manifest:
            raise InvalidRequest(f"MANIFEST.json lacks {key}")
    from .losses import validate
    for receipt in manifest.get("source_loss_acknowledgements", []):
        validate(receipt)
    inventory = manifest["inventory"]
    if type(inventory) is not dict or set(inventory) != set(members):
        raise InvalidRequest("the archive members differ from its integrity inventory")
    for name, entry in inventory.items():
        data = members[name]
        if (type(entry) is not dict or entry.get("size") != len(data)
                or entry.get("sha256") != digest_bytes(data).hex):
            raise IntegrityFailure(f"archive member {name} differs from its inventory")
        if name.startswith("objects/sha256/") and digest_bytes(data).hex != name.rsplit("/", 1)[1]:
            raise IntegrityFailure(f"object {name} differs from its digest")
        if name.startswith("policies/") and digest_bytes(data).hex != name[9:-5]:
            raise IntegrityFailure(f"policy {name} differs from its digest")
    return manifest, members


def _decoded_cases(manifest, members):
    from .cases import _decode_cases
    cases = {}
    for name, data in members.items():
        if not name.startswith("cases/"):
            continue
        qualification = name[6:-5]
        try:
            value = parse_canonical(data)
        except LedgislateError as error:
            raise InvalidRequest(f"case {qualification}: {error.message}") from None
        if type(value) is not dict or value.get("schema") != 1:
            raise InvalidRequest(f"case {qualification} has an unknown schema; it is not "
                                 "interpreted")
        try:
            case = _decode_cases(((qualification, value),)).cases[0]
        except (LedgislateError, KeyError, TypeError, ValueError, RecursionError) as error:
            raise InvalidRequest(f"case {qualification} does not decode: "
                                 f"{getattr(error, 'message', error)}") from None
        cases[qualification] = (case, digest_bytes(data))
    declared = manifest["scope"].get("cases") if type(manifest["scope"]) is dict else None
    if declared != sorted(cases) or set(manifest["cases"]) != set(cases):
        raise InvalidRequest("the archive's declared cases differ from its case members")
    for qualification, (case, digest) in cases.items():
        if manifest["cases"][qualification].get("projection") != str(digest):
            raise IntegrityFailure(f"case {qualification} differs from its declared projection")
    return cases


def plan_import(root: StateRoot, data: bytes, *, attach: dict | None = None,
                ops: FileOps = _OS) -> dict:
    """Validate an archive against local state; raises on any refusal."""
    from dataclasses import replace
    from ledgislate.domain.cases import CaseBook
    from ledgislate.domain.holds import case_references
    from .cases import load_cases
    from .evidence import parse_capture_record
    manifest, members = read_archive(data)
    cases = _decoded_cases(manifest, members)
    attach = dict(attach or {})
    stray = sorted(set(attach) - set(cases))
    if stray:
        raise InvalidRequest(f"--attach names a case the archive does not contain: "
                             f"{', '.join(stray)}")
    captures = {}
    for name, data_ in members.items():
        if name.startswith("captures/"):
            capture = name[9:-5]
            captures[capture] = parse_capture_record(data_, parse_id(capture, "capture"))
    for name, data_ in members.items():
        if name.startswith(("tombstones/", "derivations/")):
            value = parse_canonical(data_)
            if type(value) is not dict or value.get("schema") != 1:
                raise InvalidRequest(f"{name} has an unknown schema; it is not interpreted")
            if name.split("/")[1][:-5] not in captures:
                raise InvalidRequest(f"{name} names a capture the archive does not contain")
    needed = {c for _, (case, _) in cases.items()
              for c in case_references(CaseBook((case,), ()))}
    missing = sorted(needed - set(captures))
    if missing:
        raise InvalidRequest(f"the archive lacks capture records its cases name: "
                             f"{', '.join(missing[:3])}")
    absent = manifest["absent_payloads"]
    from .cases import _execution_references
    for qualification, (case, _) in cases.items():
        for reference in _execution_references(case, None):
            if (f"objects/sha256/{reference.digest.hex}" not in members
                    and reference.id not in absent):
                raise InvalidRequest(f"the archive neither contains nor declares absent the "
                                     f"object {reference.id} that case {qualification} "
                                     "references")
    for capture, record in captures.items():
        key = f"objects/sha256/{record.object.hex}"
        if key not in members and str(record.object) not in absent:
            raise InvalidRequest(f"the archive neither contains nor declares absent the "
                                 f"payload of {capture}")
    book = load_cases(root)
    local = {str(c.id): c for c in book.cases}
    new, present = {}, []
    for qualification, (case, digest) in sorted(cases.items()):
        if qualification in local:
            if local[qualification] != case:
                raise Conflict(f"case {qualification} has a conflicting local history; "
                               "nothing was imported")
            present.append(qualification)
            continue
        if qualification in attach:
            case = replace(case, context=attach[qualification])
        new[qualification] = (case, digest)
    for name, data_ in members.items():
        if name.startswith(("captures/", "tombstones/", "derivations/")):
            folder = {"captures": "staging"}.get(name.split("/")[0], name.split("/")[0])
            path = root.path / folder / name.split("/")[1]
            if _exists(path, ops) and read_regular(path, ops=ops) != data_:
                raise Conflict(f"{name} conflicts with the local record; nothing was imported")
    return {"manifest": manifest, "members": members, "new": new, "present": present,
            "archive": str(digest_bytes(canonical_json(manifest)))}


def stage_import(root: StateRoot, plan: dict, *, ops: FileOps = _OS) -> None:
    """Write captures, annotations, objects and import markers before publication."""
    from .representations import object_present
    for name, data in sorted(plan["members"].items()):
        top, leaf = name.split("/", 1)
        if top == "objects":
            digest = parse_digest("sha256:" + leaf.split("/")[1])
            if object_present(root, digest, ops=ops):
                continue
            folder, leaf = root.path / "objects" / "sha256", digest.hex
        elif top in ("captures", "tombstones", "derivations"):
            folder = root.path / ("staging" if top == "captures" else top)
        else:
            continue
        _ensure(folder, ops)
        if not _exists(folder / leaf, ops):
            write_durable(folder, leaf, data, token="import", ops=ops)
    _ensure(root.path / "imports", ops)
    for qualification, (case, digest) in plan["new"].items():
        write_durable(root.path / "imports", f"{qualification}.json", canonical_json({
            "schema": 1, "archive": plan["archive"],
            "source": plan["manifest"]["source"], "source_projection": str(digest)}),
            replace=True, token="import", ops=ops)


def _ensure(folder, ops) -> None:
    try:
        os.makedirs(folder, 0o700, exist_ok=True)
    except OSError as error:
        from ledgislate.domain.errors import StorageFailure
        raise StorageFailure(f"cannot create {folder}: {error.strerror}") from None
    sync_directory(folder.parent, ops=ops)


def import_receipt(plan: dict) -> dict:
    manifest = plan["manifest"]
    return {"workflow": IMPORT_WORKFLOW, "archive": plan["archive"],
            "source": manifest["source"], "scope": manifest["scope"],
            "imported": {q: {"source_projection": str(d),
                             "source_context": manifest["cases"][q]["context"],
                             "context": case.context}
                         for q, (case, d) in sorted(plan["new"].items())},
            "already_present": plan["present"],
            "absent_payloads": manifest["absent_payloads"],
            "source_loss_acknowledgements": manifest.get("source_loss_acknowledgements", [])}


def import_provenance(envelopes, *, absent=None) -> dict:
    """Imported cases and declared-absent payloads from recorded import receipts."""
    cases, absent = {}, {} if absent is None else absent
    for envelope in envelopes:
        for record in envelope.records:
            if record.kind == "batch_receipt" and isinstance(record.fields, dict) and (
                    record.fields.get("workflow") == IMPORT_WORKFLOW):
                for name, row in record.fields.get("imported", {}).items():
                    cases[name] = {**row, "archive": record.fields.get("archive"),
                                   "source": record.fields.get("source")}
                absent.update(record.fields.get("absent_payloads", {}))
    return {"cases": cases, "absent_payloads": absent}


__all__ = ["export_records", "import_provenance", "import_receipt", "plan_import",
           "read_archive", "stage_import"]
