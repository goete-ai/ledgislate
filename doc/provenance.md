# Evidence provenance

Task 04.05 adds `domain.provenance`, recording where evidence came from
independently of the bytes it names. A digest proves byte identity only.

## Origins

| Origin | Meaning |
| --- | --- |
| `manual_assertion` | a caller's claim, such as a success message |
| `imported_report` | captured report material with the run, candidate and epoch it declares |
| `captured_execution` | a process the explicit runner observed |
| `derived` | material produced from named source attachments |

These are not trust ranks. An `Origin` also holds an asserted actor, the
claimed run, candidate and epoch, when it was attached (never treated as when
it ran), and facts from an explicit trusted receipt verifier.

`captured_execution` requires an `ExecutionReceipt`, and the receipt's run,
candidate and epoch must equal the origin's claims. Receipts are issued only by
`issue_execution_receipt`, reserved for the execution service (sequence 10);
constructing one directly, replacing its issuer or passing a dictionary is
refused. This is API discipline over trusted in-process code, not a sandbox.

## Caller input

`origin_from_request` accepts only `manual_assertion` and `imported_report`.
Asking for `captured_execution` is refused with advice to attach the material
as an imported report. `import_report(report_claims, declared)` preserves the
run, candidate and epoch the report states about itself and refuses a caller
value that contradicts them. `with_verification` adds verifier facts once and
never changes the origin class.

## Admission

`admissible(policy, evidence_kind, origin, candidate_id=..., epoch=...)` uses
the gate's `evidence.accept` list. `execution` is satisfied only by a captured
execution; message, file and directory evidence satisfies only a gate that
accepts that kind, so a manual success message cannot satisfy an execution-only
gate by choosing a provenance field. Imports and executions must identify the
candidate and epoch being qualified: an old report attached today, or one with
no candidate, does not satisfy the current gate. Manual assertions are allowed
wherever the policy accepts their kind.
