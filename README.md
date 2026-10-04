# Ledgislate — qualification that stays attached to the right change

**Delivery: package foundations, domain contracts and profile resolution, version 0.1.0.**
The installable `ledgislate` package provides help, version and capability queries,
an immutable introspection API and typed errors. Its internal domain layer also
implements qualification evaluation, result recording, epoch resets and action
qualification over explicitly supplied immutable facts. Internal catalogue services
also parse authored gate/profile Markdown, make validated localized file edits,
resolve frozen profile populations with explicit matrix instances, validate
typed readiness, execution-order and certification graphs, freeze policy
revisions that change only through explicit, receipted refresh, and validate
whole authoring proposals with explicit, inert imports. Typed candidates and
an explicit adapter registry define how subjects are captured. Pure storage
values define typed identities, canonical digests and transaction envelopes, and
filesystem primitives admit state roots with durable writes and a stable lock;
complete batches publish at one root-generation boundary, with idempotent
request retries, explicit recovery of interrupted publications and detached
read-only snapshots that diagnose rather than repair.
Ledger, evidence and Git operations remain planned work and are rejected by the
CLI. The repository also contains native
Queuetie tracker files, design contracts, examples and an independent specification
model. See [TASKS.md](TASKS.md) for current implementation and acceptance status.

Ledgislate will track which checks qualify a particular patch, branch integration
or other action, retain supporting evidence locally outside Git, and finalize the
accounting when the external action actually happens. A passing check is not a
permanent checkbox: applicability depends on declared inputs and explicit reset
barriers. Independent integration-test edits should not force a unit-test rerun.

## Start here

Read [the pitch](doc/pitch.md), [vision](doc/vision.md), [glossary](doc/glossary.md),
[architecture](doc/architecture.md), [implementation strategy](doc/implementation-strategy.md)
and [document index](doc/index.md). The key new contracts are
[reset](doc/reset.md), [selective invalidation](doc/invalidation.md) and
[the input-rule language](doc/rule-language.md).

The root [TASKS.md](TASKS.md) is the implementation catalogue, not a Ledgislate
runtime ledger. [TODO.md](TODO.md) is Queuetie's generated pending-work view;
[DONE.md](DONE.md) is its completion journal. `task-state.json`,
`task-policy.json` and `queuetie.toml` are native Queuetie files.

```sh
../queuetie/queuetie --root . status --sequence
../queuetie/queuetie --root . plan --ready
../queuetie/queuetie --root . status 00.01 --context
../queuetie/queuetie --root . check --strict-evidence --generated
python3 tools/validate_bundle.py
python3 -m unittest discover -s tests -v
```

Development uses the separate Queuetie checkout at `../queuetie`.
Its launcher manages its own environment; see [development tooling](tools/README.md).
Queuetie is not a Ledgislate runtime dependency. Ledgislate's runtime contract
remains Python 3.11+ with the standard library, independently of development tooling.
These development commands operate today. The [CLI contract](doc/cli.md)
distinguishes implemented bootstrap commands from proposed ledger interfaces.

## Package bootstrap

From the checkout, use Python 3.11+:

```sh
PYTHONPATH=src python3 -B -m ledgislate --help
PYTHONPATH=src python3 -B -m ledgislate --version
PYTHONPATH=src python3 -B -m ledgislate capabilities --json
```

To install the package in an isolated environment:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/ledgislate capabilities --json
```

Setuptools is a build dependency only; the installed runtime has no third-party
dependencies. Imports and bootstrap queries do not discover workspaces, read
project configuration, load user adapters, start processes, write application
files or access the network. Normal Python imports may create bytecode caches;
use `-B` or `PYTHONDONTWRITEBYTECODE=1` to disable those interpreter writes.
The [bootstrap checks](doc/testing.md#package-bootstrap-checks) verify source and
installed behavior; broader product/platform qualification is still pending.

## Domain contracts

Task 00.02 supplies reusable internal domain operations and production-facing
regressions for candidate identity, applicability, reset barriers, unknown inputs
and frozen action receipts. Capture and policy adapters must admit complete input
projections; action observation requires an explicit trusted verifier and a logical
ordering witness. These operations perform no storage or Git I/O and do not add
CLI or public API capabilities. See [the delivered domain contracts](doc/domain-contracts.md)
for the boundary and verification scope.

```sh
python3 tools/run_domain_checks.py --output-dir /tmp/ledgislate-domain-checks
```

The evidence runner requires a new output directory for each attempt. Completion
of this implementation member does not complete its sequence acceptance gate.

## Authored catalogues

Task 01.01 supplies a [lossless catalogue parser](doc/catalogue-parser.md), immutable
byte spans, strict gate/profile metadata and validated edits to explicitly selected
files. Code-fence examples remain prose; template checkboxes never record runtime
completion. Edits preserve unrelated bytes and ordinary file modes, and invalid
metadata rejects before publication. Task 01.02 adds
[frozen profile resolution](doc/profile-resolution.md): explicit matrix expansion,
required/optional/disabled dispositions and population-bound domain evaluation.
Missing required runtime rows remain obligations, and empty populations require
an explicit authored policy. Graph validation, policy activation and public
authoring commands remain subsequent implementation work.

## Contents

Task 00.03 adds reusable [verification tools](doc/verification-harness.md) under
`tools/checks`: isolated workspaces and real Git fixtures, explicit clocks/IDs,
named process checkpoints, controlled faults and exact-input test reports.
`tools/run_checks.py` runs required unittest rows from retained copies and keeps
failed or interrupted attempts. This development harness is independent of both
the Ledgislate runtime and external Queuetie; it adds no ledger CLI capability.

Task 00.04 adds executable [architecture checks](doc/architecture-checks.md) for
runtime imports, maintained local links, required capability ownership and the
delivered API's detached reports. Run `python3 -B tools/check_architecture.py` to
inspect these contracts. Requirement and test references describe ownership;
they do not certify the future product capabilities they name.

The [foundations sequence gate](doc/foundations-gate.md) combines these members in
one retained source/installed acceptance run. `tools/run_foundations_checks.py`
builds a wheel from an extracted sdist, installs it offline in a fresh environment
and exercises the delivered public boundary alongside the domain and development
contracts. Its reports keep actual installed imports separate from source tests;
the command's existence is not a passing gate or a release-platform claim.

`doc/` defines product and engineering contracts. `examples/` contains proposed
runtime policy/catalogue files plus working JSON-request producers.
`src/ledgislate/` contains the package, bootstrap interfaces, pure domain operations
and explicit authored-catalogue services/adapters.
`spec/` contains stable requirements, independent invalidation cases and a small
reference oracle; it is not the production engine. `tests/` separates bootstrap and
production-domain checks from specification/scaffold checks.
`tools/` supplies the frozen creation seed and a read-only bundle validator.
Retained verification evidence lives in a Ledgislate store outside the repository;
see [where evidence lives](doc/evidence-history.md). Nothing in those reports
qualifies a real patch for commit.

## Implementation discipline

Select and complete implementation items through Queuetie. Preserve stable IDs,
sequence membership and history. A written design or a passing reference-model
case does not satisfy a production task's acceptance criteria. Do not run the
frozen seeder over an evolving project; root TASKS.md becomes the authority after
initial creation. Do not add a license or claim a supported platform without the
owner's decision and actual verification evidence.
