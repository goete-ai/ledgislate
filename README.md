# Ledgislate — qualification that stays attached to the right change

**Delivery: design and implementation-plan scaffold, revision 0.1.0.**
This bundle does not yet contain a production `ledgislate` CLI. It contains
native Queuetie tracker files, a complete implementation plan, normative starting
contracts, examples, an independent specification model and scaffold validation.
All Ledgislate implementation items and acceptance gates are pending.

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
These commands operate today; `ledgislate ...` commands in `doc/` are proposed
interfaces to implement and are explicitly not current executable features.

## Contents

`doc/` defines product and engineering contracts. `examples/` contains proposed
runtime policy/catalogue files plus working JSON-request producers.
`spec/` contains stable requirements, independent invalidation cases and a small
reference oracle; it is not the production engine. `tests/` verifies that scaffold.
`tools/` supplies the frozen creation seed and a read-only bundle validator.
`verification/` records the actual scaffold checks and their limits. Nothing in
these reports qualifies a real patch for commit.

## Implementation discipline

Select and complete implementation items through Queuetie. Preserve stable IDs,
sequence membership and history. A written design or a passing reference-model
case does not satisfy a production task's acceptance criteria. Do not run the
frozen seeder over an evolving project; root TASKS.md becomes the authority after
initial creation. Do not add a license or claim a supported platform without the
owner's decision and actual verification evidence.
