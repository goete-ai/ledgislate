# Executable architecture checks

Task 00.04 provides a read-only development command:

```sh
python3 -B tools/check_architecture.py --root .
```

The command emits JSON for `imports`, `links`, `requirements` and `reports` and
exits nonzero if any required check fails. Repeat `--check` to select named checks.
The tool and its tests use only the standard library, remain outside the runtime
package and neither invoke nor import Queuetie. Native task operations still use
the external launcher described in [implementation strategy](implementation-strategy.md).

## Runtime directions

The import checker parses every Python module under `src/ledgislate` without
executing it. Absolute and relative imports become explicit graph edges. Domain
and port code may depend on their own pure layers and a declared pure-standard-
library allowlist. CLI and public API are peers that use services, domain values
and ports. Runtime imports cannot depend on development tools, specification
oracles, Queuetie or third-party packages. Unknown layers, unresolved modules,
star imports and dynamic loading constructs require an explicit contract change.
The report retains source locations and reachable modules, so reexports cannot
hide a forbidden dependency.

`pyproject.toml` must declare an empty runtime dependency list, without dynamic
dependencies. Database modules are forbidden for persistent state. Task 32.04's
[D02 decision](decisions.md) permits only `storage.inspection_index` to import
`sqlite3` for disposable metadata indexes outside the state root; the other
database modules remain forbidden there too. These are explicit architectural
rules, not a sandbox: computed Python
behavior and the internals of standard-library modules are not fully traced.
Adapter/execution processes are allowed by their layer contracts. Actual delivered
bootstrap probes verify imports and queries work without an external daemon,
database, network, filesystem discovery or application writes. Future operational
services retain their own verification obligations.

## Links and requirement ownership

Maintained README, document, specification, example and tooling Markdown is checked
for local targets and fragments. Inline links, images, references and HTML links
are covered; fenced examples and inline code are excluded. External links are not
fetched. Historical verification directories are targets when explicitly linked,
but their raw retained snapshots are not treated as maintained documents.

The [requirement crosswalk](requirements.md) preserves the stable required
capabilities, their implementation owners and concrete verification obligations.
References to delivered tests must resolve to actual definitions. Planned
verification tasks remain planned obligations; a referenced test is not an
execution result and a helper pass cannot qualify an integrated future capability.
The checker reads task definitions structurally and never calculates scheduling,
deferrals or completion evidence in place of Queuetie.

## Public reports

The report probe executes `ledgislate.api.v1.runtime_info` in an isolated fresh
interpreter. It checks the public export and complete field/slot/attribute inventories, immutable payloads, frozen
fields, distinct returned instances and independent client copies. Bypassing a
frozen field on one returned value must not change another or a later report.
Future API additions must extend this inventory with real mutation witnesses.
There is no invented ledger state in this probe and no claim that future snapshots
or batch services are implemented.

## Verification

Use a new evidence directory for every attempt:

```sh
python3 -B tools/run_checks.py --root . \
  --output-dir verification/00.04/attempt-new \
  --input src --input tests --input tools --input spec --input doc --input examples \
  --input README.md --input MANIFEST.in --input pyproject.toml \
  --input TASKS.md --input TODO.md --input DONE.md --input verification/README.md \
  --input verification/00.04/expected-ids.json \
  --expected-ids verification/00.04/expected-ids.json \
  --module test_architecture_imports --module test_architecture_links \
  --module test_architecture_requirements --module test_architecture_reports \
  --module test_architecture_cli \
  --module test_bootstrap.Bootstrap.test_public_api_values_and_typed_errors \
  --module test_bootstrap.Bootstrap.test_all_module_imports_are_silent_and_guarded \
  --module test_bootstrap.Bootstrap.test_sentinels_have_independent_positive_controls \
  --timeout 120
```

The harness retains exact selected inputs, discovered/executed IDs, commands,
outcomes and the identities of original/copied inputs and tracker files. Negative
controls edit disposable copies only. Their failed checks remain failed evidence
even when the parent regression passes by detecting the failure. API/process logs
and mutated files are retained under the attempt's `artifacts` directory.
After native closure the tracker files legitimately change; those updates do not
change the source/test bytes of the retained attempt.

This is focused source acceptance for 00.04. G00.1 still requires all foundations
members and its integrated source/installed scenarios. Other platforms, full
runtime workflows and final distributions remain their separate required rows.
