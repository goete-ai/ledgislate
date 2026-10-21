# Configuration and precedence

## Local roots and policy ownership

The runtime default is an explicit state root outside the repository. Ledger
policy, evidence and accounting need not be tracked by Git. A project may explicitly
import a policy template from source control, but importing or later editing that
file does not silently change existing qualification policy or execute its code.

The state root is explicit `--state-root`, then `LEDGISLATE_STATE_ROOT`, with no
discovery or default. Settings come from explicit CLI/API input, then the state
root's `ledgislate.toml`, then built-in defaults. User security/resource ceilings,
where introduced, cannot be silently raised by repository-provided templates.
Runtime settings and policy revisions are distinct: a display preference should
not invalidate tests, while a runner/input/acceptance change must be reconciled.

### Repository-tracked catalogue (23.03)

Gate definitions are often tracked in the repository while evidence stays in
the external state root. The state root's `ledgislate.toml` may name a
repository-relative catalogue to follow:

```toml
[catalogue]
tracked = "GATES.md"
max_bytes = 1048576   # optional; at most the built-in ceiling of 8 MiB

[[coverage.irrelevant]]
include = ["GATES.md"]
reason = "The tracked catalogue reaches gates only through policy refresh."
```

The path must be classified (normally as irrelevant, as here); otherwise
following it is refused, because every catalogue edit would then be an unknown
input change invalidating required gates. Its effect belongs to policy
refresh. A gate bound to the whole candidate (such as a full diff review)
still sees the edited file as part of the candidate.

The catalogue is read from each case's own captured candidate, by the blob
identity recorded in its inventory. It is therefore the catalogue at the
revision being qualified, staged changes included. Reading it is
`git cat-file blob` of that object, or the candidate's retained bytes. No
filter, textconv, hook or other repository program runs, and replacement
objects are ignored. The bytes are hashed again, and a blob over `max_bytes` is
reported rather than read.

- `begin` without `--catalogue` freezes the tracked catalogue of the candidate
  it captures. The response's `catalogue` records `source`, `path` and `blob`
  (or `file`, `state_root` or `predecessor`). If the file is missing at that
  candidate, `begin` refuses and suggests `--catalogue`.
- `status` and `check` report `tracked_catalogue`. It holds the frozen
  semantic and presentation policy IDs, the tracked blob and `state`:
  - `current`;
  - `presentation` (titles or authored weights only: nothing is invalidated);
  - `pending` (semantic changes, with the exact changed, added and removed
    obligations and narrowings);
  - `missing`, `unreadable`, `invalid`, `unsupported` or `closed`.

  Reporting never changes a frozen policy, and readiness and exit status do
  not depend on it.
- `policy refresh` without `--catalogue` applies the tracked catalogue at the
  case's latest candidate, so run `refresh` first to capture a newer one. Its
  dry run shows the `catalogue` source. Narrowings, including removed or
  weakened gates and a relaxed weight limit, still need their named
  `--accept-narrowing` decision. Semantic changes stale exactly the
  recertified contracts.

Only the catalogue comes from the repository. Input rules, retention and every
setting stay in the state root, and a `ledgislate.toml` in the repository is
never read. A repository therefore cannot raise a limit, and the state root's
own `max_bytes` cannot exceed the built-in ceiling. A commit alone resets
nothing. A successor case of a commit that left the catalogue's semantics
unchanged is under the same policy, so its passes carry forward
([adoption](cases.md#carrying-results-forward-2302)). Evidence never moves into
the repository.

## Core tables

`[inputs]` supplies unknown-change behavior and named global input sets.
`[input_sets.NAME]` defines deterministic includes/excludes.
`[[coverage.irrelevant]]` supplies selector plus rationale for changes deliberately
not material to declared checks; a gate may instead exclude paths for itself
alone ([per-gate exclusions](rule-language.md#per-gate-exclusions-2401)). Gate/profile definitions remain in GATES.md and
reference those sets. Avoid two authorities for the same gate membership.

The implemented [profile schema](profile-resolution.md) keeps matrices,
requirement dispositions, explicit empty-profile policy and optional
`max_gate_weight_ms` in `GATES.md`. The ceiling applies to each required matrix
instance, not a total or a command timeout. It belongs to frozen policy, not
`[execution]` or `[output]` configuration. Unknown costs cannot satisfy a ceiling;
see [maximum-weight policies](weight-limits.md).
Resolution never filters that population using host capabilities or observed
results. A missing required environment stays an obligation. This internal
resolver does not activate repository configuration or refresh existing cases.
Task 01.03 resolves [explicit dependency declarations](dependency-graphs.md) in
that same selected population. Unknown, disabled, outside-profile or ambiguous
targets reject; configuration and display order never supply implicit edges.

`[retention]` and named classes specify ordered stage thresholds and operations
([policy classes, stages and clocks](retention.md#policy-classes-stages-and-clocks-1601)),
and an optional aggregate `max_bytes` budget
([size budget](retention.md#aggregate-size-budget-2501)), which
`automatic = true` applies after writes
([automatic maintenance](retention.md#automatic-budget-maintenance-2502)).

`[workspace]`, `[execution]`, `[hooks]` and `[output]` are **reserved**. The
parser accepts these table names, and nothing reads their contents yet, so a
setting in them has no effect. Runner options, hook installation and output
format are explicit command options today. None of these tables could ever
enable automatic execution, hook installation or a different JSON contract.

Use a strict schema with unknown/duplicate field rejection. Paths resolve from the
captured configuration root, not arbitrary caller CWD. Distinguish empty explicit
lists from missing values. Invalid policy is not replaced with permissive defaults.

## Safe defaults

No input contract means whole-candidate binding. Declared-input mode requires an
explicit closed-set declaration and conservative unknown-change handling. Unknown
required checks remain nonready. Globals cannot be excluded locally. Automatic
reuse applies only to the same selected result and compatible inputs; no historical
pass search is permitted.

Owned evidence capture is default; reference-only is opt-in. No network access,
implicit shell, automatic hook install, automatic maintenance, custom code loading
or unprompted editor launch occurs on ordinary reads. Runtime state paths inside
the candidate source root are refused by default to avoid qualification cycles.

An explicit inside-tree override must keep local accounting/evidence excluded from
candidate inputs and make the limitation visible. It is not the normal layout.

## Changes and retention

Changing acceptance prose, gate population, selectors, test commands, environment
requirements or evidence requirements produces a new semantic policy revision.
Existing cases require explicit refresh/reconciliation with exact changed/removed
obligations; historical receipts keep their old snapshot. Pure display title/order
changes have separate presentation identity where semantics truly do not change.
Task 01.04 implements these [policy revisions](policy-revisions.md) over supplied
catalogue bytes and rule/runner identities; activation and storage remain later.
Task 01.05 implements the [settings precedence](catalogue-authoring.md#settings-precedence)
above as one shared resolver; configuration file parsing remains with the CLI.

Retention changes take effect through explicit maintenance proposals and captured
stage receipts. They do not rewrite gate freshness, reset epochs or action history.

See [example configuration](../examples/ledgislate.toml),
[rules](rule-language.md), [retention](retention.md) and [format](format.md).
