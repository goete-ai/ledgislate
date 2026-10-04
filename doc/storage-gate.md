# Storage sequence gate

G02.1 accepts the integration of tasks 02.01–02.06: identities and envelopes,
state files, generation publication, recovery, snapshots and format admission.
Member evidence covers each behaviour, including a fault at every publication
checkpoint and SIGKILL at every publication and upgrade checkpoint. The gate
adds `tests/test_storage_gate.py`, one scenario on a real filesystem with real
processes:

- five writer processes submit distinct requests at once to one state root,
  losers of the writer lock are retried, and the result is one gap-free verified
  history with every request published exactly once;
- exact retries from new processes return the original receipts and leave the
  directory tree byte-for-byte unchanged;
- a writer is killed after staging but before the root moves: readers still see
  the complete previous generation, another request cannot publish over or
  finish that attempt, a separate process recovers it explicitly, and the
  killed request's retry reports the original receipt;
- with every directory read-only, inspection returns the same generation and
  writes nothing, while a write attempt fails as a storage failure;
- a backup reproduces the generation, and a current projection overwritten with
  a claim of success is diagnosed as corrupt, has no usable value and makes a
  further backup fail.

This gate covers local storage on the executed platform and filesystem. It does
not exercise power loss, other filesystems, stored qualification semantics or
the CLI; those belong to later sequences and the release matrix.
