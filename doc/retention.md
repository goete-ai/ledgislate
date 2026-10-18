# Multi-stage evidence retention

## Independent from validity

Retention controls stored representations and payload availability. Gate validity
controls whether a result's inputs, epoch, policy and evidence requirements still
hold. A brand-new result can be stale after an edit. A losslessly compressed old
result can remain fully inspectable. A derivative-only result may retain historical
accounting but fail future reuse policies requiring the original bytes.

The default planning example is illustrative, not a mandatory product lifetime:
original representation for seven days after closure; lossless packing after seven
days; selected structured reports/explicit derivatives after thirty days; payload
deletion after 180 days. Configuration may define additional ordered stages and
different passing, failing, benchmark or release classes.

## Age, holds and policy

Age is based on recorded UTC lifecycle/use times under an injected clock. Open
cases, current required selections, staged requests, prepared/unresolved actions
and explicit pins hold the necessary evidence. Shared objects are retained until
every live reference permits collection. A new use establishes its own reference
and age/hold policy; changing one old attachment's age cannot override it.

When clocks move backward or imported time provenance is uncertain, do not infer
that destructive eligibility advanced. Display the uncertainty and preserve data
until explicit policy can decide. Threshold comparisons and class precedence must
be deterministic and tested. Retention policy revisions are captured in maintenance
receipts; an ordinary read does not apply them.

## Stage types

**Lossless representation:** compress or pack bytes, verify the original digest on
round-trip, then update representation locators through the publication protocol.
Original evidence identity and provenance remain unchanged. Removing duplicate
original storage after a verified lossless representation does not mean evidence
was summarized.

**Lossy derivative:** produce a new object with source identities, transformation
version/configuration and explicit loss/completeness annotations. Examples include
extracting a structured summary report or retaining selected failure excerpts.
A model-written summary is optional explicit external code, never required or
automatically called. It cannot invent missing coverage facts or be mislabeled as
the original log.

**Payload deletion:** publish deletion/availability records, then reclaim eligible
unreferenced bytes. Keep minimal identity, digest, origin, result/action-use and
policy-stage receipts. An original digest does not recreate its bytes. Historical
lookup states that the original proof is unavailable.

**Structural metadata compaction:** checkpoints or indexes may reduce read cost,
but ordinary evidence retention preserves action accounting, reset barriers,
necessary request receipts and lineage. Full metadata purge is a separate explicit
operation and must describe loss of history/idempotency/recovery ability.

## Crash-safe maintenance

`maintenance plan` captures a complete proposed affected object set and reasons.
`maintenance apply` revalidates current references/holds and policy before destructive
publication. A preview is not a lock or reservation. New pins, captures and action
preparations must either appear in the revalidation or conflict; GC must not delete
their objects using an earlier reachability snapshot.

Stage transformations and compression run outside the writer lock. Publish new
verified representations before removing old ones. Retain progress/intent so
process death before/after representation switches or unlink can be diagnosed and
safely resumed. A failed transformation leaves original qualifying evidence intact.
Read-only commands and Git hooks never compact or delete data. An opt-in explicit
maintenance invocation policy can run due stages; no resident scheduler is needed.

## Policy classes, stages and clocks (16.01)

`ledgislate.domain.retention` implements the policy model. It is pure: callers
supply the policy snapshot, the reference facts and the clock.

```toml
[retention]
clock = "utc"              # the only clock
age_origin = "closed-use"  # latest closure or use of every reference
skew_seconds = 0           # optional tolerance, at most 86400
[[retention.stages]]       # the "default" class
after_days = 7
operation = "lossless-pack"
[retention.classes.failing]
stages = [{after_days = 30, operation = "lossless-pack"},
          {after_days = 365, operation = "delete-payloads"}]
```

- **Snapshots.** `parse_retention` admits `[retention]` strictly, and
  `ledgislate.toml` loading validates it, so an invalid policy is an invalid
  configuration. A `RetentionPolicy` is an explicit snapshot with a `digest`
  that every evaluation reports.
- **Stage kinds are fixed.**
  - `lossless-pack` is `lossless`.
  - `retain-declared-derivatives` is `lossy-derivative`.
  - `delete-payloads` is `payload-deletion`.

  A configuration cannot set a kind, invent an operation, repeat a threshold
  or place a less lossy stage after a more lossy one.
- **Age.** Age is UTC seconds from the latest closure or use across every
  reference to an object, so a successor case's use keeps it young.
  Thresholds compare `age >= after_days × 86400` exactly.
- **Conservative cases.**
  - An open or reopened case, a pin, or any supplied hold (a current
    selection, a staged request, a prepared or unresolved action) blocks
    lossy and deleting stages. A due lossless stage may still apply.
  - A recorded time later than the injected clock beyond `skew_seconds` makes
    age uncertain, and then no stage becomes eligible.
  - A class the policy does not define keeps originals.
  - When references have different classes, the least lossy due stage wins,
    and the conflict is reported.
- **Validity is separate.** Evaluation reports storage stages only and states
  that validity is unaffected.
- **Proposals only.** `evaluate` reports what is due relative to the object's
  current representation. It never proposes going back, and a revised longer
  policy reports that nothing is restored. Applying a stage is explicit
  maintenance (16.03–16.06). Ordinary reads never apply retention, even under
  a policy that deletes payloads at age zero.

## Required acceptance cases

Advance an injected clock through at least two different compaction stages and
payload deletion. Include a shared blob with a younger reference, an unresolved
commit action, a new concurrent pin, a withdrawn result, derivative-only reuse
refusal, transformed messages containing secret canaries, partial pack failures and
crashes before/after deletion. Verify that deleted payload text is absent from
all ordinary persistent copies, not merely its original pathname.

See [evidence](evidence.md), [operations](operations.md) and
[storage/recovery](storage-and-recovery.md).
