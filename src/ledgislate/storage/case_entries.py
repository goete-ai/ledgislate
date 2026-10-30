"""Case history as immutable entries with a compact current record (31.01).

A schema-1 projection holds a case's whole history and is written whole on
every change. At storage format `ENTRIES` a case is published instead as:

- **entries**: every row of every case collection (tickets, attempts,
  evidence, results, executions, ...) and of the qualification's own lists
  (results, reset and policy events, withdrawn and unavailable results), as
  `[collection, epoch, position, row, previous]`. A row replaced in place gets
  a new entry at the same position whose `previous` names the exact location
  of the version it replaces;
- **batches**: the entries one write appends to one case, one immutable file
  under `history/`;
- **shared values**: candidates and the frozen policy, stored once by digest
  and named from entries and records;
- **the log**: an append-only 64-ary tree of a case's batch digests, in order;
- **the row map**: a persistent radix trie from `collection:identity` to the
  location of that identity's newest entry, for lookups by ID;
- **the current record**: the projection the manifest names (schema 2): the
  case header, the qualification without its lists, the policy digest, each
  collection's epoch and row count, and the log and map roots.

Every file is canonical JSON named by its digest under
`history/<first two hex digits>/`, written once and verified when read. A write
encodes only its new entries, the log's right edge, the changed map paths and
the current record. `rebuild` walks the log and returns exactly the schema-1
projection value, so a schema-2 case decodes to the same `Case` as schema 1;
that equality is the oracle every test keeps. A change that is not a set of
in-place replacements and appends (a removal or a reordering) rewrites that
collection under a new epoch; entries of earlier epochs are then history only.
"""

import hashlib

from ledgislate.domain.errors import IntegrityFailure, InvalidRequest, StorageFailure
from ledgislate.domain.identity import (canonical_json, digest_bytes, parse_canonical,
                                       parse_digest, parse_recorded)

from .files import StateRoot, _OS, read_regular, sync_directory

SCHEMA = 2
FOLDER = "history"
LOG_FANOUT = 64
MAP_LEAF = 16

# Case collections in schema-1 order; the optional ones are omitted when empty.
CASE_COLLECTIONS = ("candidates", "tickets", "attempts", "evidence", "decisions", "revocations",
                    "predicates", "action_uses", "reset_requests", "preparations", "actions",
                    "executions", "reports", "evaluations", "result_choices", "links",
                    "handoffs", "adoptions", "rules")
OPTIONAL = frozenset({"links", "handoffs", "adoptions", "rules"})
# The qualification's lists, stored as collections named `qualification.<field>`.
QUALIFICATION_COLLECTIONS = ("results", "reset_events", "policy_events", "withdrawn",
                             "unavailable")
COLLECTIONS = CASE_COLLECTIONS + tuple(f"qualification.{n}" for n in QUALIFICATION_COLLECTIONS)
HEADER = ("id", "context", "state", "archived", "origin", "closing", "selected_in")
# Rows stored once by digest and named from their entries.
SHARED = frozenset({"candidates"})
# Collections whose rows a page counts in items (31.03): each row's running item
# total is kept with its position, so a replaced row rewrites the collection.
CUMULATIVE = frozenset({"evidence"})
# Where a row's identity is, for lookups by ID; other collections have none.
IDENTITY = {"candidates": ("id",), "tickets": ("id",), "evidence": ("result_id",),
            "decisions": ("id",), "preparations": ("action_id",), "executions": ("ticket", "id"),
            "links": ("result",), "handoffs": ("action",), "adoptions": ("result",),
            "qualification.results": ("id",)}


def identity(collection: str, row: object) -> str | None:
    """The row's identity in its collection, as text, or None."""
    path = IDENTITY.get(collection)
    value = row
    for field in path or ():
        if type(value) is not dict or field not in value:
            return None
        value = value[field]
    if path is None:
        return None
    if type(value) is dict and value.keys() == {"$id"}:
        value = value["$id"]
    return value if type(value) is str else None


def path_of(root: StateRoot, digest: str):
    hexed = parse_digest(digest).hex
    return root.path / FOLDER / hexed[:2] / f"{hexed}.json"


class Files:
    """History files of one state root, plus those a pending write adds.

    Reads verify each file against its digest; a file decoded once is kept
    for the life of this object, since history files are immutable. With a
    `budget` (31.05), decoded files are kept up to that many bytes, least
    recently used first out, so a walk over a whole root's history holds a
    bounded amount of it.
    """

    def __init__(self, root: StateRoot, *, ops=_OS, budget: int | None = None,
                 indexes=None) -> None:
        self.root, self.ops = root, ops
        self.added: dict[str, bytes] = {}
        if budget is None:
            self._read: dict[str, object] = {}
        else:
            from .cases import DecodeCache
            self._read = DecodeCache(budget)
        self.reads = 0  # Files read from disk, for work counts.
        self.distinct = set() if indexes is None else indexes.index()
        self.checked_batches = None if indexes is None else indexes.index()
        self.checked_locations = None if indexes is None else indexes.index()
        self.parse = parse_canonical if indexes is None else parse_recorded

    def _keep(self, digest: str, value, size: int) -> None:
        if isinstance(self._read, dict):
            self._read[digest] = value
        else:
            self._read.put(digest, digest, value, size)

    def put(self, value: dict) -> str:
        data = canonical_json(value)
        digest = str(digest_bytes(data))
        if self._read.get(digest) is None:
            self.added.setdefault(digest, data)
            self._keep(digest, value, len(data))
        return digest

    def get(self, digest: str, kind: str) -> dict:
        value = self._read.get(digest)
        if value is None:
            path = path_of(self.root, digest)
            try:
                data = read_regular(path, ops=self.ops)
            except FileNotFoundError:
                raise IntegrityFailure(f"cannot read cases: missing history file {digest}") from None
            if str(digest_bytes(data)) != digest:
                raise IntegrityFailure(f"cannot read cases: corrupt history file {digest}")
            value = self.parse(data)
            self.reads += 1
            self.distinct.add(digest)
            self._keep(digest, value, len(data))
        if type(value) is not dict or value.get("schema") != 1 or value.get("kind") != kind:
            raise IntegrityFailure(f"cannot read cases: history file {digest} is not a {kind}")
        return value

    def probe(self, digest: str, kind: str) -> tuple[dict | None, tuple[str, str] | None]:
        """`get` for integrity checks: the value, or a problem kind and detail."""
        from ledgislate.domain.errors import LedgislateError
        try:
            parse_digest(digest)
            path = path_of(self.root, digest)
        except (LedgislateError, TypeError, AttributeError):
            return None, ("corrupt", f"{digest!r} is not a history file digest")
        value = self._read.get(digest)
        if value is None:
            try:
                data = read_regular(path, ops=self.ops)
            except FileNotFoundError:
                return None, ("missing", f"history file {digest} does not exist")
            except LedgislateError as error:
                return None, ("unreadable", f"history file {digest}: {error.message}")
            if str(digest_bytes(data)) != digest:
                return None, ("corrupt", f"history file {digest} differs from its digest")
            try:
                value = self.parse(data)
            except LedgislateError as error:
                return None, ("corrupt", f"history file {digest}: {error.message}")
            self.reads += 1
            self.distinct.add(digest)
            self._keep(digest, value, len(data))
        if type(value) is not dict or type(value.get("schema")) is not int:
            return None, ("corrupt", f"history file {digest} is not a history record")
        if value["schema"] != 1:
            return None, ("unknown_schema", f"history file {digest} has schema "
                                            f"{value['schema']}; it is not interpreted")
        if value.get("kind") != kind:
            return None, ("corrupt", f"history file {digest} is not a {kind}")
        return value, None


# --- the log -------------------------------------------------------------------------


def _log_node(files: Files, height: int, items: list) -> str:
    return files.put({"schema": 1, "kind": "log", "height": height, "items": items})


def log_append(files: Files, log: list, item: str) -> list:
    """`[root, length, height]` after appending `item`; writes only the right edge."""
    root, length, height = log
    if root is None:
        return [_log_node(files, 0, [item]), 1, 0]
    if length == LOG_FANOUT ** (height + 1):
        root, height = _log_node(files, height + 1, [root]), height + 1
    return [_log_append(files, root, height, length, item), length + 1, height]


def _log_append(files: Files, digest: str, height: int, length: int, item: str) -> str:
    items = list(files.get(digest, "log")["items"])
    if height == 0:
        items.append(item)
    else:
        capacity = LOG_FANOUT ** height
        if length % capacity == 0:
            child = item
            for level in range(height):
                child = _log_node(files, level, [child])
            items.append(child)
        else:
            items[-1] = _log_append(files, items[-1], height - 1, length % capacity, item)
    return _log_node(files, height, items)


def log_items(files: Files, log: list) -> list[str]:
    """Every batch digest of a log, in order."""
    return list(iter_log_items(files, log))


def iter_log_items(files: Files, log: list):
    """Batch digests in order without retaining the log (32.04)."""
    root, length, height = log
    if root is None:
        return
    count = 0

    def walk(digest: str, level: int) -> None:
        node = files.get(digest, "log")
        if node["height"] != level:
            raise IntegrityFailure(f"cannot read cases: log node {digest} is at the wrong height")
        for child in node["items"]:
            if level == 0:
                yield child
            else:
                yield from walk(child, level - 1)

    for digest in walk(root, height):
        count += 1
        yield digest
    if count != length:
        raise IntegrityFailure("cannot read cases: a case log holds the wrong number of batches")


# --- the row map ---------------------------------------------------------------------


def _hashed(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def map_update(files: Files, root: str | None, updates: dict[str, list]) -> str | None:
    """The map with `updates` (key -> location) set; writes only the changed paths."""
    if not updates:
        return root
    return _map_update(files, root, 0, [(_hashed(k), k, v) for k, v in sorted(updates.items())])


def _map_update(files: Files, digest: str | None, depth: int, items: list) -> str:
    node = {"keys": {}} if digest is None else files.get(digest, "map")
    if "children" in node:
        children = dict(node["children"])
        groups: dict[str, list] = {}
        for item in items:
            groups.setdefault(item[0][depth], []).append(item)
        for char, group in groups.items():
            children[char] = _map_update(files, children.get(char), depth + 1, group)
        return files.put({"schema": 1, "kind": "map", "children": children})
    keys = dict(node["keys"])
    keys.update({key: value for _, key, value in items})
    if len(keys) <= MAP_LEAF or depth >= 63:
        return files.put({"schema": 1, "kind": "map", "keys": keys})
    groups = {}
    for key, value in keys.items():
        hashed = _hashed(key)
        groups.setdefault(hashed[depth], []).append((hashed, key, value))
    return files.put({"schema": 1, "kind": "map", "children": {
        char: _map_update(files, None, depth + 1, group) for char, group in sorted(groups.items())}})


def map_get(files: Files, root: str | None, key: str) -> list | None:
    """The location the map holds for `key`, reading one path."""
    hashed, depth, digest = _hashed(key), 0, root
    while digest is not None:
        node = files.get(digest, "map")
        if "children" not in node:
            return node["keys"].get(key)
        digest, depth = node["children"].get(hashed[depth]), depth + 1
    return None


# --- encoding a case -----------------------------------------------------------------


def _collections(value: dict) -> dict[str, list]:
    rows = {name: value.get(name, []) for name in CASE_COLLECTIONS}
    rows.update({f"qualification.{n}": value["qualification"].get(n, [])
                 for n in QUALIFICATION_COLLECTIONS})
    return rows


def _omitted(value: dict) -> list[str]:
    """Collections a schema-1 value leaves out, as projections written before
    they existed do; rebuilding leaves them out again, so it is byte-exact."""
    return ([n for n in CASE_COLLECTIONS if n not in OPTIONAL and n not in value]
            + [f"qualification.{n}" for n in QUALIFICATION_COLLECTIONS
               if n not in value["qualification"]])


def _entry(files: Files, location: list) -> list:
    """The entry at `location` ([batch digest, index])."""
    entries = files.get(location[0], "batch")["entries"]
    if type(location[1]) is not int or not 0 <= location[1] < len(entries):
        raise IntegrityFailure("cannot read cases: a history location is out of range")
    return entries[location[1]]


def encode(files: Files, value: dict, prior_value: dict | None, prior: dict | None,
           located: dict[str, tuple[int, ...]] | None = None,
           derived: dict | None = None) -> bytes:
    """The schema-2 record of schema-1 `value`, adding its new files to `files`.

    `prior_value` is the schema-1 value of the case before the change and
    `prior` its schema-2 record, if it had one; without one, every row is
    written as new. `located` names, per collection, the positions of the rows
    the case's current state reads (31.08); the record keeps their locations.
    `derived` is what `status` derives from the whole case (31.09), kept as is.
    """
    if prior is not None and prior_value is None:
        raise InvalidRequest("a schema-2 record is extended from its previous value")
    new_rows = _collections(value)
    old_rows = _collections(prior_value) if prior is not None else {}
    shape = dict(prior["collections"]) if prior is not None else {}
    map_root = prior["map"] if prior is not None else None
    entries, keyed = [], []
    for name in COLLECTIONS:
        new = new_rows[name]
        old = old_rows.get(name, [])
        epoch, count = shape.get(name, [0, 0])
        if count != len(old):
            raise IntegrityFailure(f"cannot extend case history: {name} holds {count} rows, "
                                   f"its value {len(old)}")
        rewrite = len(new) < len(old)
        replaced = []
        for position in range(min(len(old), len(new))):
            if old[position] == new[position]:
                continue
            key = identity(name, new[position])
            found = (None if rewrite or key is None or name in CUMULATIVE
                     or identity(name, old[position]) != key
                     else map_get(files, map_root, f"{name}:{key}"))
            entry = None if found is None else _entry(files, found)
            if entry is None or entry[:3] != [name, epoch, position]:
                rewrite = True
                break
            replaced.append((position, found))
        if rewrite:
            epoch, start, replaced = epoch + 1, 0, []
        else:
            start = len(old)
        for position, found in replaced:
            entries.append([name, epoch, position, new[position], found])
        for position in range(start, len(new)):
            entries.append([name, epoch, position, new[position], None])
        shape[name] = [epoch, len(new)]
    stored = []
    for entry in entries:
        name, row = entry[0], entry[3]
        if name in SHARED:
            row = {"$shared": files.put({"schema": 1, "kind": "shared", "value": row})}
        stored.append([entry[0], entry[1], entry[2], row, entry[4]])
        keyed.append(identity(name, entry[3]))
    log = list(prior["log"]) if prior is not None else [None, 0, 0]
    positions = dict(prior["positions"]) if prior is not None and "positions" in prior else None
    pages = dict(prior["pages"]) if positions is not None else {"evidence_items": 0}
    updates: dict[str, list] = {}
    if stored:
        batch = files.put({"schema": 1, "kind": "batch", "case": value["id"], "entries": stored})
        log = log_append(files, log, batch)
        updates.update({f"{entry[0]}:{key}": [batch, index]
                        for index, (entry, key) in enumerate(zip(stored, keyed))
                        if key is not None})
    cited: dict[str, list] = {}

    links = _links(new_rows)

    def item(name, epoch, position, location):
        """A position tree item. An evidence row also carries the items before it
        and its result's gate; a result, the position of its evidence row."""
        if name == "qualification.results":
            return [*location, links["evidence_of"].get(new_rows[name][position]["id"])]
        if name != "evidence":
            return list(location)
        row = new_rows["evidence"][position]
        before = pages["evidence_items"]
        pages["evidence_items"] += len(row["evidence"])
        for cited_item in row["evidence"]:
            cited.setdefault(cited_item["capture"], []).append([epoch, position])
        return [*location, before, links["gate_of"].get(row["result_id"])]

    if positions is None:
        # A record from before 31.03 (or a new case): index every current row once.
        walked = _walk(files, log)
        positions = {name: tree_build(files, [
            item(name, shape[name][0], position, walked[(name, shape[name][0], position)])
            for position in range(shape[name][1])]) for name in COLLECTIONS}
    else:
        added = {}
        for index, entry in enumerate(stored):
            added.setdefault(entry[0], []).append((entry[2], [batch, index]))
        for name in COLLECTIONS:
            epoch = shape[name][0]
            if epoch != prior["collections"][name][0]:
                if name == "evidence":
                    pages["evidence_items"] = 0  # Rewritten: counted again.
                positions[name] = tree_build(files, [item(name, epoch, position, location)
                                                     for position, location in added[name]]
                                             if name in added else [])
                continue
            for position, location in added.get(name, ()):
                if position < positions[name][1]:  # A row replaced in place.
                    positions[name] = tree_set(files, positions[name], position,
                                               item(name, epoch, position, location))
                else:
                    positions[name] = tree_append(files, positions[name],
                                                  item(name, epoch, position, location))
        # A result whose evidence row was appended now names it (31.03).
        results = "qualification.results"
        if shape[results][0] == prior["collections"][results][0]:
            moved = {position for position, _ in added.get(results, ())}
            for position, _ in added.get("evidence", ()):
                result = links["result_at"].get(new_rows["evidence"][position]["result_id"])
                if result is not None and result not in moved and result < positions[results][1]:
                    old = tree_items(files, positions[results], result, result + 1)[0]
                    positions[results] = tree_set(files, positions[results], result,
                                                  [*old[:2], position])
    for capture, places in cited.items():
        key = f"capture:{capture}"
        earlier = updates.get(key) or map_get(files, map_root, key) or []
        updates[key] = [list(p) for p in sorted({tuple(p) for p in earlier + places})]
    map_root = map_update(files, map_root, updates)
    qualification = {k: v for k, v in value["qualification"].items()
                     if k not in QUALIFICATION_COLLECTIONS and k != "policy"}
    policy = value["qualification"].get("policy")
    record = {"schema": SCHEMA, **{k: value[k] for k in HEADER},
              "qualification": qualification,
              "policy": None if policy is None else files.put(
                  {"schema": 1, "kind": "shared", "value": policy}),
              "collections": {name: shape[name] for name in COLLECTIONS},
              "log": log, "map": map_root, "positions": positions, "pages": pages}
    if _omitted(value):  # Only an old projection omits a collection (31.02).
        record["omitted"] = _omitted(value)
    if located is not None:
        written = {}
        if stored:
            written = {(entry[0], entry[1], entry[2]): [batch, index]
                       for index, entry in enumerate(stored)}
        record["current"] = _locations(files, record, located, written, prior, new_rows,
                                       old_rows)
    if derived is not None:
        record["derived"] = derived
    return canonical_json(record)


def _links(rows: dict) -> dict:
    """Each result's gate and position, and its (last) evidence row's position."""
    results = rows["qualification.results"]
    return {"gate_of": {r["id"]: r["gate_id"] for r in results},
            "result_at": {r["id"]: i for i, r in enumerate(results)},
            "evidence_of": {row["result_id"]: i for i, row in enumerate(rows["evidence"])}}


def _walk(files: Files, log: list) -> dict[tuple, list]:
    """The newest location of every (collection, epoch, position) in a log."""
    found = {}
    for digest in log_items(files, log):
        for index, entry in enumerate(files.get(digest, "batch")["entries"]):
            found[(entry[0], entry[1], entry[2])] = [digest, index]
    return found


# --- position trees (31.03) ------------------------------------------------------
#
# One append-only 16-ary tree per collection lists the location of each row's
# newest version by position, so consecutive rows share a leaf and a page reads
# one or two leaves. Interior items are `[child, before]`, where `before` is the
# evidence item count before the child's first row (None outside evidence).


TREE_FANOUT = 16  # Small leaves: a write rewrites one per collection it appends to.


def _node(files: Files, height: int, items: list) -> str:
    return files.put({"schema": 1, "kind": "positions", "height": height, "items": items})


def _before(item: list):
    return item[2] if len(item) > 2 else None


def tree_build(files: Files, items: list) -> list:
    """`[root, length, height]` of a tree holding `items` in order."""
    if not items:
        return [None, 0, 0]
    level, height = [(_node(files, 0, items[i:i + TREE_FANOUT]), _before(items[i]))
                     for i in range(0, len(items), TREE_FANOUT)], 0
    while len(level) > 1:
        height += 1
        level = [(_node(files, height, [list(p) for p in level[i:i + TREE_FANOUT]]),
                  level[i][1]) for i in range(0, len(level), TREE_FANOUT)]
    return [level[0][0], len(items), height]


def tree_append(files: Files, tree: list, item: list) -> list:
    root, length, height = tree
    if root is None:
        return [_node(files, 0, [item]), 1, 0]
    if length == TREE_FANOUT ** (height + 1):
        first = files.get(root, "positions")["items"][0]
        root = _node(files, height + 1, [[root, first[1] if height else _before(first)]])
        height += 1
    return [_tree_append(files, root, height, length, item), length + 1, height]


def _tree_append(files: Files, digest: str, height: int, length: int, item: list) -> str:
    items = list(files.get(digest, "positions")["items"])
    if height == 0:
        items.append(item)
    else:
        capacity = TREE_FANOUT ** height
        if length % capacity == 0:
            child = _node(files, 0, [item])
            for level in range(1, height):
                child = _node(files, level, [[child, _before(item)]])
            items.append([child, _before(item)])
        else:
            last = items[-1]
            items[-1] = [_tree_append(files, last[0], height - 1, length % capacity, item),
                         last[1]]
    return _node(files, height, items)


def tree_set(files: Files, tree: list, position: int, item: list) -> list:
    """The tree with the item at `position` replaced (its `before` must not change)."""
    root, length, height = tree

    def walk(digest, level, offset):
        items = list(files.get(digest, "positions")["items"])
        if level == 0:
            items[offset] = item
        else:
            capacity = TREE_FANOUT ** level
            child = items[offset // capacity]
            items[offset // capacity] = [walk(child[0], level - 1, offset % capacity),
                                         child[1]]
        return _node(files, level, items)

    return [walk(root, height, position), length, height]


def tree_items(files: Files, tree: list, start: int = 0, stop: int | None = None) -> list:
    """Items `start..stop-1` (all by default), reading only the nodes that hold them."""
    root, length, height = tree
    stop = length if stop is None else min(stop, length)
    found: list = []

    def walk(digest, level, offset):  # `offset` is the position of the node's first item.
        node = files.get(digest, "positions")
        if node.get("height") != level:
            raise IntegrityFailure(f"cannot read cases: position node {digest} is misplaced")
        capacity = TREE_FANOUT ** level
        for index, child in enumerate(node["items"]):
            first = offset + index * capacity
            if first + capacity <= start or first >= stop:
                continue
            if level == 0:
                found.append(child)
            else:
                walk(child[0], level - 1, first)

    if root is not None and start < stop:
        walk(root, height, 0)
    return found


def tree_seek(files: Files, tree: list, offset: int) -> int:
    """The position of the last evidence row whose items start at or before `offset`."""
    root, length, height = tree
    digest, position = root, 0
    for level in range(height, 0, -1):
        items = files.get(digest, "positions")["items"]
        index = max(i for i, child in enumerate(items) if i == 0 or child[1] <= offset)
        digest, position = items[index][0], position + index * TREE_FANOUT ** level
    items = files.get(digest, "positions")["items"]
    return position + max(i for i, it in enumerate(items) if i == 0 or it[2] <= offset)


def _locations(files: Files, record: dict, located: dict, written: dict, prior: dict | None,
               new_rows: dict, old_rows: dict) -> dict:
    """`[position, batch, index]` of each located row's current version.

    From this write's entries, the previous record's locations of unchanged
    rows, or the row map; only a row found none of those ways (an older row
    newly needed, with no identity) costs a walk of the log.
    """
    shape = record["collections"]
    earlier = {}
    if prior is not None:
        for name, rows in (prior.get("current") or {}).items():
            epoch = prior["collections"][name][0]
            for position, batch, index in rows:
                earlier[(name, epoch, position)] = [batch, index]
    walked = None
    found = {}
    for name in sorted(located):
        epoch, count = shape[name]
        rows = []
        for position in sorted(set(located[name])):
            if not 0 <= position < count:
                raise InvalidRequest(f"a located {name} row is outside the collection")
            here = written.get((name, epoch, position))
            unchanged = (old_rows.get(name, [])[position:position + 1]
                         == new_rows[name][position:position + 1])
            if here is None and unchanged:
                here = earlier.get((name, epoch, position))
            key = identity(name, new_rows[name][position])
            if here is None and key is not None:
                at = map_get(files, record["map"], f"{name}:{key}")
                if at is not None and _entry(files, at)[:3] == [name, epoch, position]:
                    here = at
            if here is None:
                if walked is None:
                    walked = {}
                    for digest in log_items(files, record["log"]):
                        for index, entry in enumerate(files.get(digest, "batch")["entries"]):
                            walked[(entry[0], entry[1], entry[2])] = [digest, index]
                here = walked[(name, epoch, position)]
            rows.append([position, *here])
        found[name] = rows
    return found


# --- reading a case ------------------------------------------------------------------


def _admit(record: object) -> dict:
    if (type(record) is not dict or record.get("schema") != SCHEMA
            or set(record) - {"current", "derived", "omitted", "positions", "pages"} != set(HEADER) | {
                "schema", "qualification", "policy", "collections", "log", "map"}
            or type(record["collections"]) is not dict
            or set(record["collections"]) != set(COLLECTIONS)):
        raise IntegrityFailure("cannot read cases: malformed schema-2 case record")
    return record


def rebuild(files: Files, record: dict) -> dict:
    """The schema-1 projection value a schema-2 record stands for."""
    record = _admit(record)
    rows: dict[str, dict[int, object]] = {name: {} for name in COLLECTIONS}
    shape = record["collections"]
    for digest in iter_log_items(files, record["log"]):
        batch = files.get(digest, "batch")
        if batch.get("case") != record["id"]:
            raise IntegrityFailure(f"cannot read cases: batch {digest} belongs to another case")
        for entry in batch["entries"]:
            if type(entry) is not list or len(entry) != 5 or entry[0] not in shape:
                raise IntegrityFailure(f"cannot read cases: malformed entry in batch {digest}")
            name, epoch, position, row, _ = entry
            if epoch == shape[name][0]:
                rows[name][position] = row
    value: dict = {"schema": 1, **{k: record[k] for k in HEADER}}
    lists = {}
    for name in COLLECTIONS:
        count = shape[name][1]
        found = rows[name]
        if sorted(found) != list(range(count)):
            raise IntegrityFailure(f"cannot read cases: case history of {name} is incomplete")
        items = [found[position] for position in range(count)]
        if name in SHARED:
            items = [files.get(item["$shared"], "shared")["value"] for item in items]
        lists[name] = items
    omitted = set(record.get("omitted", ()))
    for name in CASE_COLLECTIONS:
        if (name not in OPTIONAL or lists[name]) and name not in omitted:
            value[name] = lists[name]
    qualification = dict(record["qualification"])
    qualification.update({n: lists[f"qualification.{n}"] for n in QUALIFICATION_COLLECTIONS
                          if f"qualification.{n}" not in omitted})
    if record["policy"] is not None:
        qualification["policy"] = files.get(record["policy"], "shared")["value"]
    else:
        qualification["policy"] = None
    value["qualification"] = qualification
    return value


def current_value(files: Files, record: dict) -> dict | None:
    """The schema-1 value of only the rows the current state reads (31.08).

    Every other collection is empty, so the value decodes to a partial case
    that assesses exactly as the whole one. None for a record without them.
    """
    record = _admit(record)
    located = record.get("current")
    if located is None:
        return None
    lists = {name: [] for name in COLLECTIONS}
    for name, rows in located.items():
        if name not in lists:
            raise IntegrityFailure("cannot read cases: a located row names no collection")
        epoch = record["collections"][name][0]
        for position, batch, index in rows:
            entry = _entry(files, [batch, index])
            if entry[:3] != [name, epoch, position]:
                raise IntegrityFailure(f"cannot read cases: a located {name} row moved")
            row = entry[3]
            if name in SHARED:
                row = files.get(row["$shared"], "shared")["value"]
            lists[name].append(row)
    value: dict = {"schema": 1, **{k: record[k] for k in HEADER}}
    omitted = set(record.get("omitted", ()))
    for name in CASE_COLLECTIONS:
        if (name not in OPTIONAL or lists[name]) and name not in omitted:
            value[name] = lists[name]
    qualification = dict(record["qualification"])
    qualification.update({n: lists[f"qualification.{n}"] for n in QUALIFICATION_COLLECTIONS
                          if f"qualification.{n}" not in omitted})
    qualification["policy"] = (None if record["policy"] is None
                               else files.get(record["policy"], "shared")["value"])
    value["qualification"] = qualification
    return value


def check(files: Files, record: object) -> tuple[dict | None, list[tuple[str, str]]]:
    """Verify everything a schema-2 record reaches (31.07): its value, or problems.

    Each problem is a kind (`missing`, `corrupt`, `unreadable`, `unknown_schema`)
    and a detail naming the file. Checked: every file's digest and schema; the
    log's heights and length; each batch's case and entries; that a replacing
    entry's `previous` names an earlier version of the same row; complete,
    contiguous rows of each collection's current epoch; that the row map holds
    exactly each identity's newest entry; and that the located rows are the
    newest versions of rows of their collection's current epoch.
    """
    problems: list[tuple[str, str]] = []
    try:
        record = _admit(record)
    except IntegrityFailure as error:
        return None, [("corrupt", error.message)]
    shape = record["collections"]
    if any(type(v) is not list or len(v) != 2 or any(type(n) is not int or n < 0 for n in v)
           for v in shape.values()):
        return None, [("corrupt", "a collection's epoch or count is malformed")]

    def get(digest, kind):
        value, problem = files.probe(digest, kind)
        if problem is not None:
            problems.append(problem)
        return value

    log = record["log"]
    if type(log) is not list or len(log) != 3:
        return None, [("corrupt", "the record's log is malformed")]
    batches = [] if files.checked_batches is None else files.checked_batches
    if files.checked_batches is not None:
        batches.clear()

    def walk(digest, level):
        node = get(digest, "log")
        if node is None:
            return False
        if node.get("height") != level or type(node.get("items")) is not list or not (
                0 < len(node["items"]) <= LOG_FANOUT):
            problems.append(("corrupt", f"log node {digest} is malformed"))
            return False
        for item in node["items"]:
            if level == 0:
                if files.checked_batches is None:
                    batches.append(item)
                else:
                    batches[str(len(batches))] = item
            elif not walk(item, level - 1):
                return False
        return True

    if log[0] is not None and not walk(log[0], log[2]):
        return None, problems
    if len(batches) != log[1]:
        return None, problems + [("corrupt", f"the log lists {len(batches)} batches, "
                                             f"its record {log[1]}")]
    seen = {} if files.checked_locations is None else files.checked_locations
    if files.checked_locations is not None:
        seen.clear()
    newest: dict[str, list] = {}  # map key -> newest location
    rows: dict[str, dict[int, object]] = {name: {} for name in COLLECTIONS}
    ordered = batches if files.checked_batches is None else (v for _, v in batches.items())
    for digest in ordered:
        batch = get(digest, "batch")
        if batch is None:
            continue
        if batch.get("case") != record["id"] or type(batch.get("entries")) is not list:
            problems.append(("corrupt", f"batch {digest} belongs to another case or is malformed"))
            continue
        for index, entry in enumerate(batch["entries"]):
            if (type(entry) is not list or len(entry) != 5 or entry[0] not in shape
                    or type(entry[1]) is not int or type(entry[2]) is not int):
                problems.append(("corrupt", f"batch {digest} entry {index} is malformed"))
                continue
            name, epoch, position, row, previous = entry
            here = (name, epoch, position)
            if previous is not None and seen.get(here) != previous:
                problems.append(("corrupt", f"batch {digest} entry {index} names a previous "
                                            "version that is not this row's latest"))
            seen[here] = [digest, index]
            if name in SHARED:
                if type(row) is not dict or set(row) != {"$shared"}:
                    problems.append(("corrupt", f"batch {digest} entry {index} is malformed"))
                    continue
                shared = get(row["$shared"], "shared")
                row = None if shared is None else shared["value"]
            key = identity(name, row) if row is not None else None
            if key is not None:
                newest[f"{name}:{key}"] = [digest, index]
            if epoch == shape[name][0]:
                rows[name][position] = row
    for name in COLLECTIONS:
        if sorted(rows[name]) != list(range(shape[name][1])):
            problems.append(("corrupt", f"case history of {name} is incomplete"))
    omitted = record.get("omitted", [])
    if type(omitted) is not list or any(n not in shape or shape[n][1] for n in omitted):
        problems.append(("corrupt", "the record omits a collection that is not empty"))
    mapped: dict[str, list] = {}

    def walk_map(digest, depth):
        node = get(digest, "map")
        if node is None:
            return
        if "children" in node:
            if type(node["children"]) is not dict:
                problems.append(("corrupt", f"map node {digest} is malformed"))
                return
            for char, child in sorted(node["children"].items()):
                walk_map(child, depth + 1)
        elif type(node.get("keys")) is dict:
            mapped.update(node["keys"])
        else:
            problems.append(("corrupt", f"map node {digest} is malformed"))

    if record["map"] is not None:
        walk_map(record["map"], 0)
    identities = {k: v for k, v in mapped.items() if not k.startswith(("#", "capture:"))}
    if not problems and identities != newest:
        problems.append(("corrupt", "the row map does not name each row's newest version"))
    if not problems and "positions" in record:
        problems += _check_pages(files, record, mapped, seen, rows)
    for name, located in (record.get("current") or {}).items():
        if name not in shape or type(located) is not list:
            problems.append(("corrupt", "the record locates rows of no collection"))
            continue
        for row in located:
            if (type(row) is not list or len(row) != 3
                    or seen.get((name, shape[name][0], row[0])) != row[1:]):
                problems.append(("corrupt", f"a located {name} row is not its newest version"))
                break
    if record["policy"] is not None:
        get(record["policy"], "shared")
    if problems:
        return None, problems
    return rebuild(files, record), []


def reachable(files: Files, record: dict, known=frozenset()) -> set[str]:
    """Digests of every history file a schema-2 record reaches (31.07), for copies.

    Reading them verifies each; a missing or altered one raises. A node in
    `known` was copied already with everything below it (31.05): it and its
    subtree are not read again or returned.
    """
    record = _admit(record)
    found: set[str] = set()

    def log(digest, level):
        if digest in known:
            return
        found.add(digest)
        for item in files.get(digest, "log")["items"]:
            if level == 0:
                if item in known:
                    continue
                found.add(item)
                for entry in files.get(item, "batch")["entries"]:
                    if entry[0] in SHARED and entry[3]["$shared"] not in known:
                        found.add(entry[3]["$shared"])
                        files.get(entry[3]["$shared"], "shared")
            else:
                log(item, level - 1)

    def rows(digest):
        if digest in known:
            return
        found.add(digest)
        node = files.get(digest, "map")
        for child in (node.get("children") or {}).values():
            rows(child)

    if record["log"][0] is not None:
        log(record["log"][0], record["log"][2])
    if record["map"] is not None:
        rows(record["map"])
    if record["policy"] is not None and record["policy"] not in known:
        files.get(record["policy"], "shared")
        found.add(record["policy"])

    def positions(digest, level):
        if digest in known:
            return
        found.add(digest)
        if level:
            for child in files.get(digest, "positions")["items"]:
                positions(child[0], level - 1)

    for root, _, height in (record.get("positions") or {}).values():
        if root is not None:
            positions(root, height)
    return found


def _check_pages(files: Files, record: dict, mapped: dict, seen: dict, rows: dict) -> list:
    """Position trees and capture keys of a paged record (31.03) against its history."""
    shape, items, cited = record["collections"], 0, {}
    links = _links({name: [rows[name][p] for p in range(shape[name][1])]
                    for name in ("evidence", "qualification.results")})
    for name in COLLECTIONS:
        epoch, count = shape[name]
        tree = record["positions"].get(name)
        try:
            listed = tree_items(files, tree) if type(tree) is list and len(tree) == 3 else None
        except StorageFailure as error:
            return [("unreadable", f"the position tree of {name} does not read: {error}")]
        except (IntegrityFailure, InvalidRequest, KeyError, TypeError) as error:
            return [("corrupt", f"the position tree of {name} does not read: {error}")]
        if listed is None or tree[1] != count or len(listed) != count:
            return [("corrupt", f"the position tree of {name} holds the wrong rows")]
        for position, value in enumerate(listed):
            if type(value) is not list or value[:2] != seen.get((name, epoch, position)):
                return [("corrupt", f"the position tree does not locate {name} row {position}")]
            if name == "qualification.results":
                if value[2:] != [links["evidence_of"].get(rows[name][position]["id"])]:
                    return [("corrupt", f"result {position} names the wrong evidence row")]
            if name == "evidence":
                gate = links["gate_of"].get(rows[name][position]["result_id"])
                if value[2:] != [items, gate]:
                    return [("corrupt", f"evidence row {position} counts the wrong items")]
                items += len(rows[name][position]["evidence"])
                for item in rows[name][position]["evidence"]:
                    cited.setdefault(item["capture"], set()).add((epoch, position))
    if record["pages"] != {"evidence_items": items}:
        return [("corrupt", "the record counts the wrong evidence items")]
    for capture, places in cited.items():
        listed = {tuple(p) for p in mapped.get(f"capture:{capture}") or []}
        if not places <= listed:
            return [("corrupt", f"the row map does not list every row citing {capture}")]
    return []


def rows_at(files: Files, record: dict, collection: str, start: int, stop: int,
            *, items: bool = False) -> list:
    """The current rows at positions start..stop-1 of a paged record (31.03),
    with their position-tree items when asked.

    Reads the position-tree nodes that hold them and each row's batch.
    """
    record = _admit(record)
    epoch, count = record["collections"][collection]
    found = []
    for offset, location in enumerate(tree_items(files, record["positions"][collection],
                                                 start, stop)):
        entry = _entry(files, location[:2])
        if entry[:3] != [collection, epoch, start + offset]:
            raise IntegrityFailure(f"cannot read cases: {collection} row {start + offset} moved")
        row = entry[3]
        if collection in SHARED:
            row = files.get(row["$shared"], "shared")["value"]
        found.append((row, location) if items else row)
    return found


def row_at(files: Files, record: dict, collection: str, position: int) -> object:
    """The current row at one position of a paged record (31.03)."""
    if not 0 <= position < _admit(record)["collections"][collection][1]:
        raise InvalidRequest(f"{collection} has no row {position}")
    return rows_at(files, record, collection, position, position + 1)[0]


def evidence_window(files: Files, record: dict, offset: int, limit: int) -> list:
    """`(position, row, item index, gate)` for evidence items offset..offset+limit-1, in
    order, descending the position tree's item counts to the first one."""
    record = _admit(record)
    epoch, count = record["collections"]["evidence"]
    if offset >= record["pages"]["evidence_items"] or count == 0:
        return []
    tree = record["positions"]["evidence"]
    position = tree_seek(files, tree, offset)
    skip = offset - tree_items(files, tree, position, position + 1)[0][2]
    found = []
    while len(found) < limit and position < count:
        chunk = rows_at(files, record, "evidence", position,
                        min(count, position + max(1, limit - len(found))), items=True)
        for row, location in chunk:
            for index in range(skip, len(row["evidence"])):
                if len(found) == limit:
                    break
                found.append((position, row, index, location[3]))
            position, skip = position + 1, 0
            if len(found) == limit:
                break
    return found


def citing(files: Files, record: dict, capture: str) -> list[int]:
    """Positions of the current evidence rows that cite a capture (31.03)."""
    record = _admit(record)
    epoch = record["collections"]["evidence"][0]
    places = map_get(files, record["map"], f"capture:{capture}") or []
    return sorted({p for e, p in places if e == epoch})


def find(files: Files, record: dict, collection: str, key: str) -> object | None:
    """The current row with this identity, reading one map path and one batch."""
    record = _admit(record)
    if collection not in IDENTITY:
        raise InvalidRequest(f"{collection} rows have no identity to look up")
    location = map_get(files, record["map"], f"{collection}:{key}")
    if location is None:
        return None
    name, epoch, position, row, _ = _entry(files, location)
    shape = record["collections"][collection]
    if name != collection or epoch != shape[0] or position >= shape[1]:
        return None  # An identity of an earlier epoch, or of a removed row.
    if collection in SHARED:
        row = files.get(row["$shared"], "shared")["value"]
    return row


def write(root: StateRoot, files: dict[str, bytes], *, put, ops=_OS) -> None:
    """Place new history files: `put(directory, name, data)` writes one."""
    for digest, data in sorted(files.items()):
        path = path_of(root, digest)
        for folder in (path.parent.parent, path.parent):
            try:
                ops.mkdir(folder, 0o700)
            except FileExistsError:
                continue
            sync_directory(folder.parent, ops=ops)
        put(path.parent, path.name, data)


__all__ = ["COLLECTIONS", "FOLDER", "Files", "SCHEMA", "check", "citing", "current_value", "encode", "evidence_window", "find", "reachable",
           "row_at", "rows_at", "tree_build", "tree_items", "identity",
           "log_append", "log_items", "map_get", "map_update", "path_of", "rebuild", "write"]
