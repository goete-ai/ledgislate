"""The storage format marker and its admission; reads never upgrade."""

from ledgislate.domain.errors import InvalidRequest, UnsupportedCapability
from ledgislate.domain.identity import parse_canonical

from .files import FileOps, StateRoot, _OS, read_regular

FORMAT_NAME = "format.json"
OLDEST_SUPPORTED = 1
# Case history as entries with a compact current record (31.01). A root reaches
# it only through an explicit upgrade, then `migrate-cases` (31.02); a root
# without `format.json` is format 1 and keeps writing schema-1 projections.
ENTRIES = 2
CURRENT = ENTRIES


class UnsupportedVersion(UnsupportedCapability):
    """The state root uses a storage format this code cannot read or write."""


def storage_version(root: StateRoot, *, ops: FileOps = _OS) -> int:
    """Read the declared format without admitting it."""
    if not isinstance(root, StateRoot):
        raise InvalidRequest("version inspection requires an admitted state root")
    path = root.path / FORMAT_NAME
    try:
        ops.lstat(path)
    except FileNotFoundError:
        return 1
    except OSError as error:
        raise InvalidRequest(f"cannot inspect format.json: {error.strerror}") from None
    value = parse_canonical(read_regular(path, ops=ops))
    if (type(value) is not dict or value.keys() != {"schema", "storage"} or value["schema"] != 1
            or type(value["storage"]) is not int or value["storage"] < 1):
        raise InvalidRequest("format.json is malformed")
    return value["storage"]


def admit_version(root: StateRoot, *, current: int | None = None, ops: FileOps = _OS) -> int:
    """Refuse a format newer or older than this code supports; never upgrade."""
    current = CURRENT if current is None else current
    version = storage_version(root, ops=ops)
    if version > current:
        raise UnsupportedVersion(
            f"state root uses storage format {version}; this version supports up to {current}. "
            "Use a newer Ledgislate; nothing was changed")
    if version < OLDEST_SUPPORTED:
        raise UnsupportedVersion(f"storage format {version} is older than the oldest supported")
    return version
