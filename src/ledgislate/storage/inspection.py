"""Evidence lookup, read-only verification, withdrawal, tombstones and derivations.

Inspection never repairs or fetches. It reports one availability for a piece of
evidence, keeping apart corruption, absence, deletion by retention policy,
withdrawal, missing external data and the case where only a derivative remains.
Withdrawals, tombstones and derivation relations are append-only records; a
derivative is always reported as a derivative of its original, never as it.
"""

from dataclasses import dataclass

from ledgislate.domain.errors import Conflict, InvalidRequest, StorageFailure
from ledgislate.domain.identity import TypedID, canonical_json, parse_canonical, parse_id

from .evidence import ObjectChecks, directory_manifest, read_capture
from .files import FileOps, StateRoot, _OS, read_regular, write_durable
from .publication import _exists
from .references import status

WITHDRAWN, DELETED, DERIVATIVE_ONLY = "withdrawn", "deleted_by_policy", "derivative_only"


@dataclass(frozen=True, slots=True)
class Inspection:
    capture: str
    ownership: str
    availability: str
    detail: str = ""
    derived_from: str | None = None
    derivatives: tuple[str, ...] = ()
    withdrawal: str | None = None


def _record(root: StateRoot, folder: str, capture: TypedID, value: dict, ops: FileOps) -> None:
    if not isinstance(capture, TypedID) or capture.kind != "capture":
        raise InvalidRequest("evidence is identified by a capture ID")
    try:
        ops.mkdir(root.path / folder, 0o700)
    except FileExistsError:
        pass
    except OSError as error:
        raise StorageFailure(f"cannot create {folder}: {error.strerror}") from None
    if _exists(root.path / folder / f"{capture}.json", ops):
        raise Conflict(f"{folder[:-1]} for {capture} is already recorded")
    write_durable(root.path / folder, f"{capture}.json", canonical_json({"schema": 1, **value}),
                  token=folder, ops=ops)


def _read(root: StateRoot, folder: str, capture: TypedID, ops: FileOps) -> dict | None:
    path = root.path / folder / f"{capture}.json"
    return parse_canonical(read_regular(path, ops=ops)) if _exists(path, ops) else None


def _reason(reason: object) -> str:
    if not isinstance(reason, str) or not reason.strip():
        raise InvalidRequest("a reason is required")
    return reason


def withdraw(root: StateRoot, capture: TypedID, reason: str, *, request: str | None = None,
             ops: FileOps = _OS) -> bool:
    """Record that evidence must no longer qualify anything; it cannot be undone.

    `request` (23.01) names the request that withdrew it. Repeating that same
    request with the same reason finds its own record and returns False, so a
    publication interrupted after the record was written can be completed by
    an exact retry; any other second withdrawal conflicts.
    """
    status(root, capture, ops=ops)  # The evidence must exist.
    reason = _reason(reason)
    existing = _read(root, "withdrawals", capture, ops)
    if (existing is not None and request is not None
            and existing.get("request") == request and existing["reason"] == reason):
        return False
    _record(root, "withdrawals", capture,
            {"reason": reason, **({"request": request} if request is not None else {})}, ops)
    return True


def load_withdrawals(root: StateRoot, *, ops: FileOps = _OS) -> dict[str, dict]:
    """Every recorded withdrawal by capture: its reason and, when recorded, its request."""
    folder = root.path / "withdrawals"
    if not folder.is_dir():
        return {}
    found = {}
    for name in sorted(folder.iterdir()):
        if name.name.startswith(".tmp-") or name.suffix != ".json":
            continue
        value = parse_canonical(read_regular(name, ops=ops))
        found[name.stem] = {"reason": value["reason"], "request": value.get("request")}
    return found


def record_policy_deletion(root: StateRoot, capture: TypedID, policy: str, *,
                           ops: FileOps = _OS) -> None:
    """Leave a tombstone when retention deletes a payload (used by sequence 16)."""
    _record(root, "tombstones", capture, {"policy": _reason(policy)}, ops)


def record_derivation(root: StateRoot, derivative: TypedID, original: TypedID, *,
                      transformation: str, lossy: bool, details: dict | None = None,
                      ops: FileOps = _OS) -> None:
    """Relate a derivative to its original immutably; both must exist now.

    `details` (16.04) keeps the transformation config, the source object and
    the completeness annotation beside the relation.
    """
    if type(lossy) is not bool:
        raise InvalidRequest("lossy must be a boolean")
    if derivative == original:
        raise InvalidRequest("evidence cannot derive from itself")
    if details is not None and type(details) is not dict:
        raise InvalidRequest("derivation details are a JSON object")
    read_capture(root, derivative, ops=ops)
    status(root, original, ops=ops)
    _record(root, "derivations", derivative, {
        "original": str(original), "transformation": _reason(transformation), "lossy": lossy,
        **({"details": details} if details is not None else {})}, ops)


class Inspector:
    """One coherent inspection of any number of captures (30.05).

    Each object is read and hashed at most once (`ObjectChecks`), and the
    derivation records are read once into an original -> derivatives index,
    rather than once per inspected capture. Make one per operation: it does
    not see damage or derivations recorded after it read them.
    """

    __slots__ = ("root", "ops", "checks", "_derived")

    def __init__(self, root: StateRoot, *, ops: FileOps = _OS) -> None:
        self.root, self.ops, self.checks, self._derived = root, ops, ObjectChecks(), None

    def derivatives(self, original: TypedID) -> tuple[str, ...]:
        if self._derived is None:
            self._derived = {}
            folder = self.root.path / "derivations"
            if folder.exists():
                for name in sorted(folder.iterdir()):
                    if name.name.startswith(".tmp-"):
                        continue
                    value = parse_canonical(read_regular(name, ops=self.ops))
                    self._derived.setdefault(value["original"], []).append(name.stem)
        return tuple(self._derived.get(str(original), ()))

    def inspect(self, capture: TypedID) -> "Inspection":
        return inspect(self.root, capture, ops=self.ops, inspector=self)


def inspect(root: StateRoot, capture: TypedID, *, ops: FileOps = _OS,
            inspector: Inspector | None = None) -> Inspection:
    """Look up and verify one piece of evidence, read-only.

    An `inspector` shares verification and the derivation index across the
    captures of one operation (30.05); without one, this inspection alone
    still reads and hashes each object once.
    """
    if not isinstance(root, StateRoot):
        raise InvalidRequest("inspection needs an admitted state root")
    inspector = Inspector(root, ops=ops) if inspector is None else inspector
    checks = inspector.checks
    derivation = _read(root, "derivations", capture, ops)
    derived_from = None if derivation is None else derivation["original"]
    derivatives = inspector.derivatives(capture)
    withdrawal = _read(root, "withdrawals", capture, ops)
    tombstone = _read(root, "tombstones", capture, ops)
    if tombstone is not None and not _exists(root.path / "references" / f"{capture}.json", ops):
        # The availability transition is published before bytes are reclaimed
        # (16.05): from the tombstone on, the evidence is deleted, never usable.
        try:
            read_capture(root, capture, ops=ops, checks=checks)
            pending = True
        except Exception:  # The payload is gone, as the tombstone says.
            pending = False
        detail = f"deleted under {tombstone['policy']}" + (
            "; bytes awaiting reclamation" if pending else "")
        return Inspection(str(capture), "owned", DERIVATIVE_ONLY if derivatives else DELETED,
                          detail, derived_from, derivatives,
                          None if withdrawal is None else withdrawal["reason"])
    current = status(root, capture, ops=ops, checks=checks)
    availability, detail = current.availability, current.detail
    if availability == "owned_original":
        # Already verified by `status`; this reads the record, not the bytes.
        record = read_capture(root, capture, ops=ops, checks=checks)
        if record.kind == "directory":
            try:
                directory_manifest(root, record, ops=ops, checks=checks)
            except Exception as error:  # A file object of the manifest is damaged.
                availability, detail = "corrupt", str(error)
    if withdrawal is not None:
        availability, detail = WITHDRAWN, withdrawal["reason"]
    return Inspection(str(capture), current.ownership, availability, detail, derived_from,
                      derivatives, None if withdrawal is None else withdrawal["reason"])


def evidence_ref(root: StateRoot, capture: TypedID, *, ops: FileOps = _OS,
                 inspector: Inspector | None = None):
    """Describe a stored capture or reference for recording with a result."""
    from ledgislate.domain.results import EvidenceRef

    found = inspect(root, capture, ops=ops, inspector=inspector)
    if found.ownership == "external":
        kind = "file"
    else:
        value = _read(root, "staging", capture, ops)
        kind = {"message": "message", "stdin": "message", "file": "file",
                "directory": "directory"}[value["kind"]] if value else "file"
    return EvidenceRef(str(capture), kind, found.availability)
