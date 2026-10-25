"""Reversible lossless representations: packs of compressed objects (16.03).

A packed object keeps its identity: the SHA-256 of its original bytes, its
size and every capture record and provenance fact that names it are
unchanged. Only its representation moves from a loose file
(`objects/sha256/HEX`) to a member of a pack (`packs/PACK.pack`, zlib per
member) found through a locator (`objects/packed/HEX.json`).

Every read goes through `read_object`, which returns the exact original
bytes or raises `IntegrityFailure`; a pack whose member does not decompress
to bytes with the recorded digest and size is never reported as available
original evidence. A loose copy, when present, is always preferred.

Packing is crash-safe and resumable. The pack is written and fully verified
outside the writer lock; an intent file records each phase (`written`,
`located`, `removing`). Locators are published, and loose copies removed, only
under the writer lock after the loose bytes are verified again. `recover_packs`
finishes a pack whose locators all verify and otherwise removes its locators
and pack while every loose original is still present. A failure therefore
leaves original evidence intact.
"""

from __future__ import annotations

import os
import zlib

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest, StorageFailure
from ledgislate.domain.identity import (ObjectID, canonical_json, digest_bytes,
                                        parse_canonical, parse_digest)

from .files import (FileOps, StateRoot, _OS, acquire_writer_lock, read_regular, sync_directory,
                    write_durable, entries)
from .publication import _exists, _object_path, pending_intents

CODEC = "zlib"
PHASES = ("written", "located", "removing")


def _locator_path(root: StateRoot, digest: ObjectID):
    return root.path / "objects" / "packed" / f"{digest.hex}.json"


def _pack_path(root: StateRoot, pack: str):
    return root.path / "packs" / f"{pack}.pack"


def _intent_path(root: StateRoot, pack: str):
    return root.path / "packs" / f"{pack}.intent.json"


def _pack_name(pack: object) -> str:
    if not isinstance(pack, str) or not pack.isalnum() or len(pack) > 64:
        raise InvalidRequest("a pack is named by up to 64 alphanumeric characters")
    return pack


def object_present(root: StateRoot, digest: ObjectID, *, ops: FileOps = _OS) -> bool:
    """Whether some representation of the object exists (it may still be corrupt)."""
    return _exists(_object_path(root, digest), ops) or _exists(_locator_path(root, digest), ops)


def representation(root: StateRoot, digest: ObjectID, *, ops: FileOps = _OS) -> str | None:
    if _exists(_object_path(root, digest), ops):
        return "loose"
    return "packed" if _exists(_locator_path(root, digest), ops) else None


def read_object(root: StateRoot, digest: ObjectID, *, ops: FileOps = _OS) -> bytes | None:
    """The exact original bytes of an object, or None when no representation exists.

    A loose copy must match its digest; a packed member must decompress to
    bytes with the recorded size and digest. Anything else is corrupt.
    """
    loose = _object_path(root, digest)
    if _exists(loose, ops):
        data = read_regular(loose, ops=ops)
        if digest_bytes(data, digest.algorithm) != digest:
            raise IntegrityFailure(f"object {digest} is altered")
        return data
    locator = _locator_path(root, digest)
    if not _exists(locator, ops):
        return None
    return _read_member(root, digest, _locator(root, digest, ops), ops)


def storage_sizes(root: StateRoot, digests, *, ops: FileOps = _OS) -> dict[str, dict]:
    """Each object's representation and bytes on disk, from metadata alone (27.02).

    A loose object's size is its file's size and a packed object's is its
    member's length in the locator; no payload is read or compressed. An
    absent object has no representation. A packed object also reports its
    `packed` size, which is what it stores.
    """
    facts = {}
    for digest in digests:
        digest = digest if isinstance(digest, ObjectID) else parse_digest(digest)
        loose = _object_path(root, digest)
        try:
            size = ops.lstat(loose).st_size
        except FileNotFoundError:
            size = None
        except OSError as error:
            raise StorageFailure(f"cannot inspect {digest}: {error.strerror}") from None
        if size is not None:
            facts[str(digest)] = {"representation": "loose", "stored": size}
        elif _exists(_locator_path(root, digest), ops):
            length = _locator(root, digest, ops)["length"]
            facts[str(digest)] = {"representation": "packed", "stored": length,
                                  "packed": length}
        else:
            facts[str(digest)] = {"representation": None, "stored": 0, "packed": 0}
    return facts


def packed_size(root: StateRoot, digest, *, ops: FileOps = _OS) -> int:
    """The exact size a pack would store a loose object in (zlib level 9 of its bytes).

    Reading and compressing the payload is reserved for a reclamation plan
    that needs the estimate; a budget check never calls it (27.02).
    """
    digest = digest if isinstance(digest, ObjectID) else parse_digest(digest)
    data = read_object(root, digest, ops=ops)
    if data is None:
        raise IntegrityFailure(f"object {digest} has no representation")
    return len(zlib.compress(data, 9))


def _locator(root, digest, ops) -> dict:
    try:
        value = parse_canonical(read_regular(_locator_path(root, digest), ops=ops))
    except InvalidRequest:
        raise IntegrityFailure(f"packed locator for {digest} is altered") from None
    if (type(value) is not dict or value.get("schema") != 1
            or set(value) != {"schema", "object", "pack", "offset", "length", "size", "codec"}
            or value["object"] != str(digest) or value["codec"] != CODEC
            or not all(type(value[k]) is int and value[k] >= 0
                       for k in ("offset", "length", "size"))):
        raise IntegrityFailure(f"packed locator for {digest} is altered")
    return value


def _read_member(root, digest, locator, ops) -> bytes:
    pack = _pack_path(root, locator["pack"])
    if not _exists(pack, ops):
        raise IntegrityFailure(f"pack {locator['pack']} holding {digest} is missing")
    data = read_regular(pack, ops=ops)
    member = data[locator["offset"]:locator["offset"] + locator["length"]]
    try:
        original = zlib.decompress(member) if len(member) == locator["length"] else None
    except zlib.error:
        original = None
    if (original is None or len(original) != locator["size"]
            or digest_bytes(original, digest.algorithm) != digest):
        raise IntegrityFailure(f"packed representation of {digest} is altered")
    return original


def pack_objects(root: StateRoot, digests, *, pack: str, ops: FileOps = _OS,
                 checkpoint=None, wait: float = 0.0) -> dict:
    """Pack loose objects losslessly; verified before any locator changes.

    Already packed objects and duplicates are skipped. Returns the members
    packed, with their original and stored sizes. `checkpoint(name)` is called
    at `after:pack`, `after:locators` and `after:unlink` for failure injection.
    """
    if not isinstance(root, StateRoot):
        raise InvalidRequest("packing needs an admitted state root")
    pack = _pack_name(pack)
    hit = checkpoint or (lambda name: None)
    wanted = []
    for digest in digests:
        if not isinstance(digest, ObjectID):
            raise InvalidRequest("pack object digests")
        if digest not in wanted and representation(root, digest, ops=ops) == "loose":
            wanted.append(digest)
    if not wanted:
        return {"pack": pack, "members": [], "skipped": [str(d) for d in digests]}
    if _exists(_pack_path(root, pack), ops) or _exists(_intent_path(root, pack), ops):
        raise Conflict(f"pack {pack} already exists or is being recovered")
    # Outside the writer lock: compress, write and verify the whole pack.
    body, members = bytearray(), {}
    for digest in wanted:
        original = read_object(root, digest, ops=ops)
        compressed = zlib.compress(original, 9)
        members[str(digest)] = {"offset": len(body), "length": len(compressed),
                                "size": len(original)}
        body += compressed
    _ensure(root.path / "packs", ops)
    write_durable(root.path / "packs", f"{pack}.intent.json", canonical_json(
        {"schema": 1, "pack": pack, "phase": "written", "members": members}),
        replace=True, token="packintent", ops=ops)
    write_durable(root.path / "packs", f"{pack}.pack", bytes(body), token="pack", ops=ops)
    for name, member in members.items():
        _read_member(root, parse_digest(name), {"pack": pack, **member, "codec": CODEC}, ops)
    hit("after:pack")
    with acquire_writer_lock(root, ops=ops, wait=wait):
        if pending_intents(root):
            raise Conflict("a pending publication requires recovery before packing")
        _ensure(root.path / "objects" / "packed", ops)
        for name, member in members.items():
            digest = parse_digest(name)
            read_object(root, digest, ops=ops)  # The loose original is still intact.
            write_durable(root.path / "objects" / "packed", f"{digest.hex}.json", canonical_json(
                {"schema": 1, "object": name, "pack": pack, "codec": CODEC, **member}),
                replace=True, token="locator", ops=ops)
        _phase(root, pack, "located", members, ops)
        hit("after:locators")
        _phase(root, pack, "removing", members, ops)
        for name in members:
            _remove_loose(root, parse_digest(name), ops)
            hit("after:unlink")
        sync_directory(root.path / "objects" / "sha256", ops=ops)
        ops.unlink(_intent_path(root, pack))
        sync_directory(root.path / "packs", ops=ops)
    return {"pack": pack, "members": [{"object": name, "size": m["size"], "stored": m["length"]}
                                      for name, m in members.items()],
            "skipped": [str(d) for d in digests if d not in wanted]}


def recover_packs(root: StateRoot, *, ops: FileOps = _OS, wait: float = 0.0) -> dict:
    """Finish or roll back every interrupted pack; never loses an original."""
    folder = root.path / "packs"
    if not folder.is_dir():
        return {"finished": [], "rolled_back": []}
    finished, rolled_back = [], []
    with acquire_writer_lock(root, ops=ops, wait=wait):
        for name in entries(folder):
            if not name.endswith(".intent.json"):
                continue
            intent = parse_canonical(read_regular(folder / name, ops=ops))
            pack, members = intent["pack"], intent["members"]
            sound = _exists(_pack_path(root, pack), ops)
            for member_name, member in members.items():
                if not sound:
                    break
                try:
                    _read_member(root, parse_digest(member_name),
                                 {"pack": pack, **member, "codec": CODEC}, ops)
                except IntegrityFailure:
                    sound = False
            located = intent["phase"] in ("located", "removing")
            if sound and located:
                # Locators were published and verify: finish removing loose copies.
                for member_name, member in members.items():
                    digest = parse_digest(member_name)
                    if not _exists(_locator_path(root, digest), ops):
                        write_durable(root.path / "objects" / "packed", f"{digest.hex}.json",
                                      canonical_json({"schema": 1, "object": member_name,
                                                      "pack": pack, "codec": CODEC, **member}),
                                      replace=True, token="locator", ops=ops)
                    _remove_loose(root, digest, ops)
                finished.append(pack)
            else:
                # Not (soundly) published: keep loose originals, drop the pack.
                missing = [m for m in members
                           if not _exists(_object_path(root, parse_digest(m)), ops)]
                if missing:
                    # Rolling back would drop the only copy: refuse, in every phase (19.04).
                    raise IntegrityFailure(f"pack {pack} cannot be rolled back: loose copies "
                                           f"are missing for {', '.join(missing)}")
                for member_name in members:
                    locator = _locator_path(root, parse_digest(member_name))
                    if _exists(locator, ops) and _locator(root, parse_digest(member_name),
                                                          ops)["pack"] == pack:
                        ops.unlink(locator)
                if _exists(_pack_path(root, pack), ops):
                    ops.unlink(_pack_path(root, pack))
                rolled_back.append(pack)
            ops.unlink(folder / name)
        sync_directory(folder, ops=ops)
    return {"finished": finished, "rolled_back": rolled_back}


def _phase(root, pack, phase, members, ops) -> None:
    write_durable(root.path / "packs", f"{pack}.intent.json", canonical_json(
        {"schema": 1, "pack": pack, "phase": phase, "members": members}),
        replace=True, token="packintent", ops=ops)


def _remove_loose(root, digest, ops) -> None:
    try:
        ops.unlink(_object_path(root, digest))
    except FileNotFoundError:
        pass
    except OSError as error:
        raise StorageFailure(f"cannot remove loose {digest}: {error.strerror}") from None


def _ensure(directory, ops) -> None:
    try:
        ops.mkdir(directory, 0o700)
    except FileExistsError:
        pass
    except OSError as error:
        raise StorageFailure(f"cannot create {directory}: {error.strerror}") from None


__all__ = ["object_present", "pack_objects", "packed_size", "read_object", "recover_packs",
           "representation", "storage_sizes"]


def drop_packed(root: StateRoot, digests, *, ops: FileOps = _OS,
                wait: float = 0.0) -> list[str]:
    """Remove packed members' bytes by rewriting their packs without them (16.05).

    Each affected pack's remaining members are written to a new pack and
    verified, their locators switched under the writer lock, the dropped
    members' locators removed, and only then the old pack unlinked; so no
    copy of a dropped member survives in any pack. Returns the dropped digests.
    """
    targets = {d for d in digests if _exists(_locator_path(root, d), ops)}
    if not targets:
        return []
    packs: dict[str, dict[str, dict]] = {}
    folder = root.path / "objects" / "packed"
    for name in entries(folder):
        if not name.endswith(".json"):
            continue
        digest = parse_digest("sha256:" + name[:-5])
        locator = _locator(root, digest, ops)
        packs.setdefault(locator["pack"], {})[str(digest)] = locator
    dropped = []
    for pack, members in sorted(packs.items()):
        doomed = [m for m in members if parse_digest(m) in targets]
        if not doomed:
            continue
        keep = {m: loc for m, loc in members.items() if m not in doomed}
        replacement = None
        if keep:
            body, located = bytearray(), {}
            for name, locator in keep.items():
                original = _read_member(root, parse_digest(name), locator, ops)
                compressed = zlib.compress(original, 9)
                located[name] = {"offset": len(body), "length": len(compressed),
                                 "size": len(original)}
                body += compressed
            replacement = digest_bytes(bytes(body)).hex[:32]
            if replacement == pack:
                replacement = replacement[:31] + "r"
            write_durable(root.path / "packs", f"{replacement}.pack", bytes(body),
                          replace=True, token="repack", ops=ops)
            for name, member in located.items():
                _read_member(root, parse_digest(name),
                             {"pack": replacement, **member, "codec": CODEC}, ops)
        with acquire_writer_lock(root, ops=ops, wait=wait):
            if replacement is not None:
                for name, member in located.items():
                    write_durable(folder, f"{parse_digest(name).hex}.json", canonical_json(
                        {"schema": 1, "object": name, "pack": replacement, "codec": CODEC,
                         **member}), replace=True, token="locator", ops=ops)
            for name in doomed:
                ops.unlink(_locator_path(root, parse_digest(name)))
                dropped.append(name)
            sync_directory(folder, ops=ops)
            if _exists(_pack_path(root, pack), ops):
                ops.unlink(_pack_path(root, pack))
            sync_directory(root.path / "packs", ops=ops)
    return dropped


def sweep_orphan_packs(root: StateRoot, *, ops: FileOps = _OS,
                       wait: float = 0.0) -> list[str]:
    """Unlink packs no locator names (left by an interrupted rewrite); intents stay."""
    folder = root.path / "packs"
    if not folder.is_dir():
        return []
    named = set()
    located = root.path / "objects" / "packed"
    if located.is_dir():
        for name in entries(located):
            if name.endswith(".json"):
                named.add(_locator(root, parse_digest("sha256:" + name[:-5]), ops)["pack"])
    intents = {n[:-len(".intent.json")] for n in entries(folder) if n.endswith(".intent.json")}
    removed = []
    with acquire_writer_lock(root, ops=ops, wait=wait):
        for name in entries(folder):
            if name.endswith(".pack") and name[:-5] not in named and name[:-5] not in intents:
                ops.unlink(folder / name)
                removed.append(name[:-5])
        if removed:
            sync_directory(folder, ops=ops)
    return removed
