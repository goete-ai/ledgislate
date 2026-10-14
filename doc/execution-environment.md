# Execution environment and non-file inputs (task 10.03)

This is the implementation companion to [execution](execution.md), the
[candidate runner](execution-runner.md), and [input contracts](invalidation.md).
The internal composition boundary is `FileLedger.run_candidate`; public run and
report-selection commands remain task 10.05. Environment capture never selects a
result or treats a zero exit status as gate clearance.

## Explicit declarations

```python
from ledgislate.domain.environments import EnvironmentDeclarations
from ledgislate.domain.executions import Command

declarations = EnvironmentDeclarations(
    toolchain=(("python", "3.13.5"),),
    platform=(("target", "linux-x86_64"),),
    runner_flags=(("suite", "integration"),),
    services=(("database", "deployment-42"),),
    data=(("fixture", "sha256:example-declared-digest"),),
)
command = Command(("/usr/bin/python3", "-B", "check.py"),
                  environment=(("MODE", "strict"),))
# root, case_id and ticket_id have already been admitted/issued.
run = ledger.run_candidate(root, case_id, ticket_id, command,
                           destination="/absolute/new-private-execution",
                           environment=declarations)
```

The immutable declarations and command are validated and normalized before the
request or run is published. Names are sorted and unique. The command's explicit
base environment plus overlay is its whitelist; the overlay wins. No variable is
inherited from the caller. An absent PATH uses the recorded operating-system
search default, not the caller's PATH. Empty supplied variables are known empty
values and are not equivalent to absent values.

Names containing secret/password/token/credential/key indicators are redacted
conservatively. Known credential-agent names are also excluded. Add opaque names
explicitly with `Command(redacted_environment=("OPAQUE",))` or
`EnvironmentDeclarations(redacted=("service:opaque",))`. Such values are removed
before request serialization or hashing, and command variables are **not passed
to the child**. Receipts retain only the named dimension with a `redacted`
limitation. This interface is not a secret-injection mechanism. It does not
recognize credentials hidden under innocent names or in argv, output, paths or
free-form prose; callers must supply nonsecret values there. New ticket issuance
refuses secret-named legacy ticket facts rather than persisting them. Old stored
receipts are not rewritten or retroactively claimed to have been sanitized.

## Declarations are not observations

Every `EnvironmentFact` records its fully qualified dimension, value or explicit
unknown limitation, and capture method. A declared dimension uses
`environment:declared:<category>:<name>` and `declaration_v1`. The matching
`environment:observed:...` dimension is a different identity. Hashing a claim
binds its exact name, method and value; it does not verify that claim. Redacted
and missing facts have no equality digest. `EnvironmentSnapshot.content_id`
identifies the retained manifest, not a claim that every material input is known.

The runner itself observes its platform system/release/machine, its own Python
version and implementation, runner version and mode, immutable-source flag,
argv/cwd, capture/supervision limits, effective launch-variable whitelist and
values, executable-search path, and resolved executable path. Each observation
has a named method and a limited scope. Launch-environment observation describes
what is supplied to subprocess creation, not later child state. The observed
`toolchain:runner_python` is the interpreter running Ledgislate, **not** the
child's Python or compiler. Executable resolution does not identify executable
bytes, versions, transitive libraries or remote services. The runner performs
no implicit version commands, service requests, hostname lookup or ambient
environment dump. Unknown material dimensions remain unknown.

The runner accepts only `EnvironmentDeclarations`, not caller-built observed
snapshots. Trusted domain callers can construct typed `EnvironmentSnapshot`
values for projections; that is an in-process trust boundary, not signed remote
attestation. Legacy `Ticket.environment` values remain separately named
`environment:declared:ticket:...` declarations and never fill missing tool or
service observations.

## Bind gates through the existing projection and publication path

A gate opts into the exact dimensions relevant to its input contract:

```python
from ledgislate.domain.catalogue import InputContract

inputs = InputContract(mode="candidate", context=(
    "environment:declared:variable:MODE",
    "environment:declared:toolchain:python",
    "environment:declared:service:database",
))
snapshot = declarations.snapshot(variables=command.effective_environment,
                                 redacted_variables=command.redacted_environment)
# Supply environment=snapshot to project(), ProjectionCache.get(),
# project_indexed(), gate_projections(), or refresh_with_policy().
```

Use `environment=snapshot` rather than raw `environment:` entries in `context`;
untyped reserved entries are refused. Ordinary non-environment context remains
unchanged. Projection construction merges known fact digests, then selects only
the gate's declared dimensions through the existing context/artifact contract.
Candidate, declared-file and artifact modes all enforce missing dimensions.
The full and indexed paths and projection caches use the same identities.

A changed required variable, toolchain, target platform, runner flag, service or
data declaration changes the gate projection even when all source bytes agree.
Unrelated dimensions do not invalidate a source-only gate. Missing/redacted
required dimensions make projections incomplete and readiness unknown. A future
capture of the same source under new declarations is a new candidate capture;
`refresh_with_policy` applies these projections through the existing domain
refresh and case transaction. It does not mutate an old candidate's identity or
rewrite prior tickets and results. Reinstating exact known inputs allows the
ordinary evaluator to establish applicability again.

Ticket issuance saves the names of required environment dimensions from the
frozen gate revision, including dimensions absent at issuance. Each run compares
its captured facts with that original ticket projection, never newer case
policy. `run.environment_binding` lists matched, changed and unknown dimensions.
Its status is `unknown` when any required dimension is unknown, otherwise
`changed`, `matched`, or `not_declared`; changed rows remain visible alongside
unknown rows. A value missing from the original ticket cannot be filled in by a
later successful process.

## Durable evidence, retries and workspace drift

The manifest is captured before the durable running claim, outside storage locks,
and is stored with both the start and terminal observation through the existing
publication protocol. Terminal receipts include `environment_manifest` and
`environment_binding`; decoding rejects disagreement with the stored run.

An exact retry returns the original stored observation without resampling the
present platform or environment or starting another child. A changed declaration
is a conflicting invocation. Historical version-1/2 requests can still be retried
exactly without adding fields or observations that were not captured. An
unresolved historical start remains unresolved. Historical runs have
`environment_snapshot=None`, not fabricated current-machine facts.

`run.source_binding` separately classifies before/after source observations as
matched, changed or unknown. In explicit workspace mode, even matching complete
inventories retain `consistency="observation"`; an edit followed by restoration
may be invisible. A source change does not imply an environment change, and
source equality does not prove unchanged external services or tools. Private
materialization is not an operating-system sandbox. Environment declarations
and process exit status do not elevate workspace assurance or clear a gate.

## Verification

`tests/test_execution_environment.py` covers canonical claim identities,
declaration/observation separation, unknown and redacted dimensions, effective
variable whitelists, full/indexed/cache equivalence, shared published refresh,
real durable runs, process retries, receipt consistency, executable/runner facts,
service/toolchain changes, and persistent/transient/unreadable workspace drift.
Privacy fixtures use synthetic sentinels, never credentials.

```sh
python3 -B -m unittest discover -s tests -p 'test_execution_environment.py' -v
python3 -B -m unittest discover -s tests -p 'test_execution*.py' -v
python3 -B -m unittest discover -s tests -p 'test_invalidation*.py' -v
python3 -B tools/check_architecture.py
```

Structured test-report validation, public run/import-result interpretation and
the sequence integration gate remain separate work; this implementation does
not certify their requirements or other platform rows.

## Integrated public declaration capture

G10.1 connects `begin`/`refresh` declaration capture to the same typed projection
path. The commands accept `--environment-file` and `--env NAME=VALUE`, returning
an exact redacted snapshot and identity without observing a tool or launching a
process. See [the execution gate](execution-gate.md) for request identity,
invalidation, missing-input semantics and reproducible public-boundary checks.
