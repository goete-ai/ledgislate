# Evidence ownership, strength and availability

## Capture

The default attachment operation captures bytes now. Message text is UTF-8 payload;
a file is owned captured bytes; a directory is a complete relative-path manifest
and referenced file objects. The original source pathname is provenance, not an
ongoing promise that its contents stay the same. Reference-only evidence is an
explicit weaker mode with availability checked where required.

Capture streams and computes digests outside the writer lock. Validate admitted
entry types and detect observable changes while reading. A directory manifest
accounts for all included entries, modes/types and declared empty-directory
semantics. Symlinks are recorded as links by default; never follow an unexpected
link outside the capture root. Special files and unstable/incomplete input sets
produce explicit failures. Large inputs may spill or be rejected under resource
policy; a truncated capture cannot be called complete evidence.

Attachment identity differs from blob identity. Several results may reference
identical bytes without sharing the same assertion or lifetime. Deduplication
must not merge provenance, epochs or reasons.

## Provenance classes

`manual_assertion` means a caller supplied a claim. `imported_report` means the
ledger captured report material with its original declared run/candidate/epoch.
`captured_execution` means the explicit runner recorded the actual process and
its input/materialization context. `derived` means a transformation produced new
material from existing evidence. These classes are not interchangeable trust ranks;
a gate specifies which kinds and completeness properties are admissible.

Importing a signed or otherwise independently verifiable receipt may add a verifier
result, but never converts it to local directly observed execution. A digest binds
bytes, not truthfulness, coverage, human review independence or environment
isolation. Actor names supplied by an agent are assertions unless separately
verified by an explicit integration.

The initial file format permits message/file/directory evidence because those are
required product capabilities. Example test policies can demand richer reports;
Ledgislate is not required to prove arbitrary prose acceptance criteria itself.

## Executions and reports

Execution receipts include argv/cwd, start/end, exit/signal, ticket, original
candidate, materialization manifest and declared environment. Output streams are
separate attachments, preserving incomplete/truncated flags. Exit zero satisfies
only a policy that explicitly treats that observation as sufficient.

Completeness-sensitive gates use structured expected/discovered/executed case
identities and actual outcomes. A report with zero or missing required cases,
wrong candidate, stale epoch or unreported skip does not pass that gate. The same
report may remain useful historical evidence even when not qualifying.

## Availability and later decisions

Report `owned_original`, `losslessly_represented`, `derivative_only`,
`external_available`, `external_missing`, `deleted_by_policy`, `corrupt` and
`withdrawn` distinctly. Evidence strength and availability are separate from a
historical recorded result. Withdrawal appends reason and impacts active consumers;
historical action uses receive a later annotation, not rewritten receipts.

### Explicit withdrawal (23.01)

`ledgislate evidence withdraw` and `Ledger.withdraw` state that one recorded
capture must no longer count. This is the explicit "old evidence is invalid"
statement; gate-level invalidation remains [reset](reset.md). A preview reads
every case whose results cite the capture and reports:

- each result that cites it and each current selection that loses support;
- the gates that are ready now and would not be, and the cases that would stop
  being ready, computed by the shared readiness evaluation (a result whose
  evidence includes a withdrawn capture reports `withdrawn`, which satisfies
  nothing);
- for a finalized or closed case, `treatment: historical` and the action uses
  that relied on the evidence; for an imported case, `treatment: imported`.

Applying requires the preview's `fingerprint` or the exact
`{qualification: revision}` of every case it changes. Both are checked under
the writer lock, so work published after the review is never included or
omitted silently: a mismatch is a `conflict` that writes nothing. The apply
appends the existing withdrawal record (with the reason and request ID) and
publishes one ordinary request. Open cases record the affected results as
withdrawn and advance their revision. A finalized case is never rewritten: its
receipts, action uses and projection stay byte-identical, and the receipt lists
it as an affected historical qualification.

Nothing is deleted and nothing is undone in place. The bytes, the capture
record and every result stay; `evidence` shows the capture as `withdrawn` with
its reason, and `history` lists an `evidence_withdrawal` event (capture,
result, gate and reason) for each result that cites it, including in finalized
cases. A second withdrawal of the same capture is a conflict. A withdrawn
capture cannot be attached to a new result: batch previews and applies (Python
or `ledgislate apply`) refuse it as `invalid_request`.

The request ID binds the capture and the reason. Repeating it returns the
original receipt as `replayed`; reusing it with another capture or reason is a
`conflict`. If a withdrawal stopped after writing its record but before
publishing, only the same request ID can complete it. Reason text is stored
exactly and escaped like all other text on output.

Lossy summaries retain original identity and transformation provenance, but cannot
substitute for original bytes where those are required. Ordinary retention deletes
payload representations only after reference/hold checks. Large messages must not
remain in permanent event/request copies after purported deletion.

## Privacy and operating limits

Capture no entire environment by default. Use explicit nonsecret whitelists and
private filesystem permissions. Redaction is a transformation with a retained
statement of loss, not a claim that the raw original never existed. Keep any
original only under an explicit policy. Hashing secrets does not ensure secrecy.
No built-in adversarial isolation, encryption, credential service or compliance
certification is promised.

Task 04.01 implements [message, stream and file capture](evidence-capture.md);
task 04.05 implements [provenance classes and admission](provenance.md).

See [retention](retention.md), [execution](execution.md),
[security](security.md) and [storage/recovery](storage-and-recovery.md).

## Structured report imports

[Structured test reports](execution-reports.md) retain their exact owned bytes,
original run/ticket/candidate claims, and validation assessment separately from a
result. Unsupported formats remain ordinary attachable evidence. A completeness
gate requires a valid ticket-bound report proof, not a filename, a successful
process exit or an import's unverified declaration of success. The shared
publication references unselected validations' original objects for retention.
