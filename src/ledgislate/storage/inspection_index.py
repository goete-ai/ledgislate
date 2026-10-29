"""Private, disposable indexes for read-only inspection (32.04).

History identities must be remembered to detect repeats and dangling references.
Keep at most 512 small JSON rows in memory, then spill to an automatically
removed SQLite database outside the state root. All indexes of one inspection
share that limit and a 512 KiB SQLite page cache. No source bytes are stored here.
"""

from contextlib import AbstractContextManager
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from ledgislate.domain.errors import StorageFailure


class Indexes(AbstractContextManager):
    LIMIT = 512
    BYTES = 256 << 10

    def __init__(self, root=None):
        self.root = None if root is None else Path(root).resolve()
        self.rows = {}
        self.bytes = self.count = self.serial = 0
        self.database = self.directory = None

    def index(self):
        name = len(self.rows)
        self.rows[name] = {}
        return _Index(self, name)

    def names(self, folder):
        """Directory names in lexical order without an unbounded list."""
        names = self.index()
        with os.scandir(folder) as entries:
            for entry in entries:
                names.add(entry.name)
        return (name for name, _ in names.items(lexical=True))

    def _spill(self):
        if self.root is not None and Path(tempfile.gettempdir()).resolve().is_relative_to(self.root):
            raise StorageFailure("temporary integrity index requires space outside the state "
                                 "root; set TMPDIR to another directory")
        self.directory = tempfile.TemporaryDirectory(prefix="ledgislate-inspect-")
        self.database = sqlite3.connect(self.directory.name + "/index.sqlite")
        self.database.execute("PRAGMA cache_size=-512")
        self.database.execute("PRAGMA mmap_size=0")
        self.database.execute("PRAGMA journal_mode=OFF")
        self.database.execute("PRAGMA synchronous=OFF")
        self.database.execute("CREATE TABLE rows (space INTEGER, key BLOB, value TEXT, "
                              "ordinal INTEGER, PRIMARY KEY(space, key)) WITHOUT ROWID")
        self.database.execute("CREATE INDEX ordering ON rows(space, ordinal)")
        for space, rows in self.rows.items():
            self.database.executemany("INSERT INTO rows VALUES (?, ?, ?, ?)",
                                      ((space, k.encode("utf-8", "surrogatepass"), v, n)
                                       for k, (v, n) in rows.items()))
            rows.clear()
        self.bytes = self.count = 0

    def __exit__(self, *exc):
        try:
            if self.database is not None:
                self.database.close()
        finally:
            if self.directory is not None:
                self.directory.cleanup()
        if exc[0] is not None and issubclass(exc[0], (sqlite3.Error, OSError)):
            raise StorageFailure(f"cannot use temporary integrity index: {exc[1]}") from exc[1]


class _Index:
    def __init__(self, owner, space):
        self.owner, self.space = owner, space
        self.length = 0

    def get(self, key, default=None):
        key = key if isinstance(key, str) else json.dumps(key, separators=(",", ":"))
        owner = self.owner
        if owner.database is None:
            row = owner.rows[self.space].get(key)
        else:
            row = owner.database.execute("SELECT value FROM rows WHERE space=? AND key=?",
                                         (self.space, key.encode("utf-8", "surrogatepass"))).fetchone()
        return default if row is None else json.loads(row[0])

    def __contains__(self, key):
        return self.get(key, self) is not self

    def __getitem__(self, key):
        value = self.get(key, self)
        if value is self:
            raise KeyError(key)
        return value

    def __setitem__(self, key, value):
        key = key if isinstance(key, str) else json.dumps(key, separators=(",", ":"))
        owner = self.owner
        data = json.dumps(value, separators=(",", ":"))
        owner.serial += 1
        if key not in self:
            self.length += 1
        if owner.database is None:
            rows = owner.rows[self.space]
            previous = rows.get(key)
            if previous is None:
                owner.count += 1
                owner.bytes += len(key) + len(data)
            else:
                owner.bytes += len(data) - len(previous[0])
            rows[key] = (data, owner.serial if previous is None else previous[1])
            if owner.count > owner.LIMIT or owner.bytes > owner.BYTES:
                owner._spill()
        else:
            owner.database.execute(
                "INSERT INTO rows VALUES (?, ?, ?, ?) ON CONFLICT(space,key) "
                "DO UPDATE SET value=excluded.value",
                (self.space, key.encode("utf-8", "surrogatepass"), data, owner.serial))

    def add(self, key):
        if key not in self:
            self[key] = True

    def update(self, values):
        for key, value in values.items():
            self[key] = value

    def clear(self):
        owner = self.owner
        if owner.database is None:
            rows = owner.rows[self.space]
            owner.bytes -= sum(len(k) + len(v) for k, (v, _) in rows.items())
            owner.count -= len(rows)
            rows.clear()
        else:
            owner.database.execute("DELETE FROM rows WHERE space=?", (self.space,))
        self.length = 0

    def items(self, *, reverse=False, lexical=False):
        owner = self.owner
        if owner.database is None:
            rows = owner.rows[self.space]
            # A consumer may fill another index and trigger a spill mid-pass.
            # The snapshot is bounded by the shared in-memory row limit.
            snapshot = list(rows.items())
            if lexical:
                snapshot.sort(key=lambda row: row[0])
            for key, (value, _) in reversed(snapshot) if reverse else snapshot:
                yield key, json.loads(value)
        else:
            order = "DESC" if reverse else "ASC"
            column = "key" if lexical else "ordinal"
            for key, value in owner.database.execute(
                    f"SELECT key,value FROM rows WHERE space=? ORDER BY {column} {order}",
                    (self.space,)):
                yield key.decode("utf-8", "surrogatepass"), json.loads(value)

    def __iter__(self):
        return (key for key, _ in self.items())

    def __len__(self):
        return self.length
