"""A derived per-generation index of cases: context, state and selections (30.08).

Finding a context's current case, or a context's cases, otherwise means
decoding every projection, since each case records the contexts it is selected
in. The index lists, for one generation, every case's projection digest,
context, state, archived flag and selections. It is derived data, not part of
the published format: it lives in `case-indexes/<generation>.json`, never
changes what a generation means, and is rebuilt whenever it is missing,
unreadable or disagrees with the manifest. Only a writer stores it, right after
publishing its generation; readers build what is missing in memory.

Every entry carries the digest of the projection it was read from and is used
only while that digest is the manifest's, so an index built for one generation
is reused for the next by decoding only the projections that changed. A
selection read from the index is confirmed against the selected case's own
verified projection when that case is loaded. A projection that cannot be read
is recorded as unknown rather than failing the whole index; questions that
depend on it are refused, others are answered.
"""

from ledgislate.domain.errors import IntegrityFailure, InvalidRequest, StorageFailure
from ledgislate.domain.identity import canonical_json, parse_canonical

from .files import StateRoot, _OS, read_regular, write_durable

FOLDER = "case-indexes"


class CaseIndex:
    """One generation's case entries, and the names whose projection is unreadable."""

    __slots__ = ("entries", "damaged")

    def __init__(self, entries: dict[str, dict], damaged: dict[str, str]) -> None:
        self.entries, self.damaged = entries, damaged

    def selection(self, context: str) -> str | None:
        """The name of the context's current case, or None; refused if unknowable."""
        for name, entry in self.entries.items():
            if context in entry["selected_in"]:
                return name
        self._require_whole(f"the current case of {context}")
        return None

    def selections(self) -> tuple[tuple[str, str], ...]:
        self._require_whole("every context's current case")
        return tuple(sorted((context, name) for name, entry in self.entries.items()
                            for context in entry["selected_in"]))

    def of_context(self, context: str) -> tuple[str, ...]:
        self._require_whole(f"the cases of {context}")
        return tuple(sorted(name for name, entry in self.entries.items()
                            if entry["context"] == context))

    def summaries(self, context: str | None = None) -> tuple[dict, ...]:
        """A listing row per case (in case-ID order), from the index alone."""
        self._require_whole("the case listing")
        return tuple({"id": name, "context": entry["context"], "state": entry["state"],
                      "archived": entry["archived"], "profile": entry["profile"],
                      "selected_in": tuple(entry["selected_in"])}
                     for name, entry in sorted(self.entries.items())
                     if context is None or entry["context"] == context)

    def _require_whole(self, what: str) -> None:
        if self.damaged:
            name, reason = sorted(self.damaged.items())[0]
            raise IntegrityFailure(f"cannot read cases: corrupt projection {name}: {reason}; "
                                   f"{what} cannot be determined")


def _entry(digest: str, case, contexts) -> dict:
    population = case.qualification.population
    return {"digest": digest, "context": case.context, "state": case.state,
            "archived": case.archived, "selected_in": sorted(contexts),
            "profile": population.profile_id if population else None}


def _read(root: StateRoot, generation: str) -> dict | None:
    path = root.path / FOLDER / f"{generation}.json"
    try:
        value = parse_canonical(read_regular(path))
    except (FileNotFoundError, IntegrityFailure, InvalidRequest, StorageFailure, OSError):
        return None
    if (type(value) is not dict or value.get("schema") != 1
            or value.get("generation") != generation or type(value.get("cases")) is not dict):
        return None
    return value["cases"]


def load_index(root: StateRoot, generation: str, manifest: dict, load, *,
               persist: bool = False) -> CaseIndex:
    """The index of one generation, reusing what earlier indexes already read.

    `load(name, digest)` decodes one verified projection and returns the case
    and the contexts it is selected in. Only a writer that has just published
    the generation passes `persist`: reads never write, so an inspection or a
    refused command leaves the state root exactly as it was.
    """
    projections = manifest["projections"]
    known = _read(root, generation)
    if known is not None and {n: e.get("digest") for n, e in known.items()} == projections:
        return CaseIndex(known, {})
    previous = _read(root, manifest["previous"]) if manifest.get("previous") else None
    entries, damaged = {}, {}
    for name, digest in sorted(projections.items()):
        prior = (previous or {}).get(name)
        if type(prior) is dict and prior.get("digest") == digest:
            entries[name] = prior  # The same projection bytes: the same facts.
            continue
        try:
            case, contexts = load(name, digest)
        except IntegrityFailure as error:
            damaged[name] = error.message
            continue
        entries[name] = _entry(digest, case, contexts)
    if persist and not damaged:
        _write(root, generation, entries)
    return CaseIndex(entries, damaged)


def _write(root: StateRoot, generation: str, entries: dict) -> None:
    """Best effort: the index is a cache, so failing to keep it changes nothing."""
    folder = root.path / FOLDER
    try:
        folder.mkdir(mode=0o700, exist_ok=True)
        write_durable(folder, f"{generation}.json",
                      canonical_json({"schema": 1, "generation": generation,
                                      "cases": entries}), token="caseindex", ops=_OS)
    except Exception:  # Another reader wrote it first, or the root is read-only.
        pass


__all__ = ["CaseIndex", "FOLDER", "load_index"]
