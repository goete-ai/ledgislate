# Performance without weaker correctness

## Work model

Normal status should read a coherent current projection and the exact inputs needed
for live applicability, not reconstruct every historical message. Large history
and evidence inventories use explicit pages with full counts. Readiness always
uses the complete gate population, irrespective of output pagination.

Input projections cache only immutable captured inventories, selector contracts and
context values. Reuse common named input sets across gates. Index changed paths
and reverse consumes edges; propagate affected validity rather than scanning every
possible history combination. For any optimization retain a simple independent
full-enumeration oracle in tests.

Per-case projections hold current state and references, not duplicated history.
Transaction records append structural decisions; evidence is content-addressed and
streamed. Avoid rewriting all prior results on each completion/reset and avoid
hydrating all payloads for a one-gate lookup. A small root manifest is acceptable
initially if measured; compatible sharded indexes may follow without semantic
changes.

## Concurrency

Capture files, run scripts, launch editors and invoke Git outside short publication
locks. Validate proposed changes before lock acquisition and revalidate relevant
identities under lock. Granular expected-gate revisions can permit independent
result submissions, but exact all-population or policy revisions still conflict
where necessary. Simplicity and correctness take precedence over optimistic
admission that cannot be explained.

## No semantic caps

There is no arbitrary limit on the number of checks, paths, graph depth, reset
targets or evidence directory entries that silently discards work. Use iterative
graph walks, streaming and spill paths. Explicit resource budgets may refuse work,
but must report incomplete/unknown/nonready results and never claim full evidence.
No “first N matches only” optimization is permitted in applicability.

## Measurement

Measure operation counts, bytes read/written, peak retained memory, lock hold time
and end-to-end process costs separately. Use exact identical workloads and recorded
environments; do not claim a helper speedup is a whole-CLI speedup. Ordinary tests
use deterministic work-count and semantic assertions, not brittle wall-clock
thresholds. Include deep chains, wide diamonds, broad globs, many cases, mostly
unchanged candidates, large bulk resets and shared evidence collection.

The independent reference model in this scaffold is intentionally simple. Passing
its fixtures demonstrates the specified decision examples, not production scaling
or Git capture performance. See [testing](testing.md) and
[implementation strategy](implementation-strategy.md).
