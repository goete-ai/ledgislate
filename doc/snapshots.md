# Read-only snapshots, verification and rebuild

Task 02.05 implements `storage.snapshots` over [publication](publication.md)
and [recovery](recovery.md).

## Inspection

`snapshot(root)` reads `root.json` once and then only immutable files that root
names. It returns a frozen `Snapshot`: the root pointer, the head transaction,
each qualification's current projection, the retained policy snapshots, the
receipts of every generation back to the first, the names of pending intents and
a list of problems. It takes no lock and creates, repairs and deletes nothing,
so it works on a root the caller can read but not write, and a writer publishing
concurrently cannot make it mix two generations.

Returned data is detached: values are frozen tuples and bytes, and
`Projection.value()` parses a fresh copy on every call. Later publications or
file damage do not change a snapshot already taken.

A malformed root or head manifest raises, because no generation can be
identified. Anything below that is diagnosed rather than hidden: each `Problem`
names a kind (`missing`, `unreadable`, `corrupt`), a subject (`projection`,
`policy`, `object`, `transaction`, `manifest`) and the file. A projection with a
problem has no data and is never treated as empty state. `history=False` limits
the walk to the head; `verify_objects=False` skips evidence payload checks.
`transactions(root)` returns the verified history oldest first and raises if it
is not intact.

## Rebuild

Projections are derived state; the transaction history is the authority.
`rebuild(root, operation, generation, derive)` recomputes every projection from
the verified history with the caller's `derive` function and publishes the
result as an ordinary new generation through the same publisher, under the
writer lock. A projection file proven corrupt is replaced. A damaged history, a
pending publication or an empty store refuses. The operation ID makes a retry
return the original receipt without deriving again. Inspection never calls it.

## Views

`write_view` renders `views/<qualification>/LEDGER.md` with a first line naming
the generation and projection digest it was produced from. `view_status` reports
`missing`, `current` or `stale` from that label alone. No reader takes state
from a view: an edited or outdated `LEDGER.md` changes nothing about what a
snapshot returns, whatever its checkboxes say.

## Limits

The history walk is linear in the number of generations and evidence
verification reads each referenced payload; indexes and sampling belong to
sequence 18. Deriving projections from records is the consumer's function until
qualification services (05.x) define it.
