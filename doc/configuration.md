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

**Planned: repository-tracked policy ([23.03](../TASKS.md#todo-23-03)).**
Gate definitions and rules are often tracked in the repository while evidence
stays in the external state root. A state root will be able to follow a
repository-relative catalogue: `status` and `check` will report a pending
difference from a case's frozen policy, and `policy refresh` applies it. A
narrowing still needs its named scope decision, and repository settings
still cannot raise user ceilings. A commit alone never resets results.

## Core tables

`[inputs]` supplies unknown-change behavior and named global input sets.
`[input_sets.NAME]` defines deterministic includes/excludes.
`[[coverage.irrelevant]]` supplies selector plus rationale for changes deliberately
not material to declared checks. Gate/profile definitions remain in GATES.md and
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
([policy classes, stages and clocks](retention.md#policy-classes-stages-and-clocks-1601)).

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
