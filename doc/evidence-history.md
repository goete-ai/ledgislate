# Where verification evidence lives

Ledgislate's own task evidence is kept in a Ledgislate state root outside the
checkout, by default `~/.local/state/ledgislate/self` (override with
`LEDGISLATE_EVIDENCE_ROOT`). See [development tooling](../tools/README.md#self-hosted-evidence)
for recording, inspecting, verifying and backing it up.

Until task 21.01 the evidence was committed under `verification/`. Task 21.01
imported every entry of that directory into the store as owned evidence
labelled `imported_report`, one record per entry keyed by task ID, and checked
every tracked file's digest against the imported manifests. Task 21.02 then
removed `verification/` from the tree and rewrote the repository history so no
commit contains it; the old-to-new commit mapping is kept in the store.

Completion messages in TASKS.md, DONE.md and task-state.json still cite paths
such as `verification/05.03/attempt-001/report.json`. Those records are
history and are not rewritten. Resolve such a path through the store:

```sh
python3 -B tools/evidence_store.py show 05.03
```

The record for `05.03` names its capture; the directory manifest maps each
relative path (here `attempt-001/report.json`) to the owned object holding its
bytes. Top-level files of the former directory, such as the scaffold reports,
are recorded under their file stem (for example `scaffold-tests`), and the
final version of the former `verification/README.md` is recorded under
`README`.
