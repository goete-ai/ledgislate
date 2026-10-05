"""The `artifact.publish` action adapter for a local destination file.

The caller copies the artifact to its destination; this adapter never does.
At preparation it records the artifact's qualified digest (the candidate's own
inventory identity for that path, rechecked against the bytes on disk), its
size, the destination and what the destination held before. Afterwards it
reads the destination without following links and compares digests:

- destination unchanged since preparation: `not_performed`;
- the qualified bytes: `present`;
- other bytes, or not a regular file: `present` with a mismatch;
- destination removed when it existed before: `absent`.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat

from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.observations import Verification


def _digest(path: Path) -> tuple[str, int] | None:
    """('sha256:…', size) of a regular file, None if missing; other types raise."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise IsADirectoryError(path)
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
            size += len(chunk)
    return "sha256:" + digest.hexdigest(), size


def _before(destination: Path) -> str:
    try:
        found = _digest(destination)
    except IsADirectoryError:
        return "other"
    return "absent" if found is None else found[0]


class ArtifactPublication:
    kind = "artifact.publish"

    def _facts(self, candidate, destination: str, artifact: str, root: str):
        if not os.path.isabs(destination):
            raise InvalidRequest("--destination is an absolute path")
        if not artifact or os.path.isabs(artifact) or ".." in Path(artifact).parts:
            raise InvalidRequest("--artifact is a path inside the captured file set")
        entry = next((e for e in candidate.inventory.entries
                      if e.path == artifact.encode("utf-8") and e.type == "file"), None)
        if entry is None:
            raise InvalidRequest(f"the captured candidate has no file {artifact!r}")
        found = _digest(Path(root) / artifact)
        if found is None or found[0] != entry.identity:
            raise Conflict(f"{artifact} changed since the candidate was captured")
        return (("artifact", artifact), ("destination", destination),
                ("destination_before", _before(Path(destination))),
                ("digest", entry.identity), ("size", str(found[1])))

    def expected_state(self, candidate, options):
        for name in ("destination", "artifact", "path"):
            if not options.get(name):
                raise InvalidRequest(f"an artifact publication needs --{name}")
        return self._facts(candidate, options["destination"], options["artifact"],
                           options["path"])

    def current_state(self, intent, candidate, options):
        expected = dict(intent.expected_external_state)
        if not options.get("path"):
            raise InvalidRequest("an artifact publication is checked with --path")
        return self._facts(candidate, expected["destination"], expected["artifact"],
                           options["path"])

    def verify(self, intent, prepared, options, claim, *, explicit):
        expected = dict(intent.expected_external_state)
        destination = Path(expected["destination"])
        if claim is not None and claim != str(destination) and not claim.startswith(
                f"{destination}@"):
            raise InvalidRequest("an artifact outcome is its prepared destination")
        try:
            found = _digest(destination)
        except IsADirectoryError:
            facts = (("destination", str(destination)), ("digest", "none"), ("size", "0"))
            return Verification("present", f"{destination}@other", facts,
                                ("destination_not_regular_file",))
        if found is None:
            if expected["destination_before"] == "absent":
                return Verification("not_performed", reason="destination_absent")
            return Verification("absent", reason="destination_removed")
        digest, size = found
        if digest == expected["destination_before"] and digest != expected["digest"]:
            return Verification("not_performed", reason="destination_unchanged")
        facts = (("destination", str(destination)), ("digest", digest), ("size", str(size)))
        mismatches = ()
        if digest != expected["digest"]:
            mismatches = ("digest_differs",)
        elif str(size) != expected["size"]:
            mismatches = ("size_differs",)
        return Verification("present", f"{destination}@{digest}", facts, mismatches)
