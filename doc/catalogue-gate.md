# Catalogue sequence gate

G01.1 accepts the integration of tasks 01.01–01.05: lossless parsing,
profile populations, typed dependency graphs, frozen policy revisions and
whole-catalogue authoring. Member evidence establishes each behaviour; the gate
adds one scenario that crosses all of them through the service and file-adapter
boundary, `tests/test_catalogue_gate.py`.

The scenario reads an authored catalogue file with two profiles that share
definitions, a two-cell matrix and `requires`, `after` and `consumes` edges. It
creates one frozen qualification per profile and checks literal instances, edges
and readiness, including a requirement tightened by one profile only, an action
kind bound to its profile and a consumed result going stale when its upstream is
replaced. It then proposes and publishes an authored edit, shows that neither
existing qualification nor a prepared action changed, applies an explicit
refresh, and shows the changed-policy refusal: the old report is stale, a late
old-contract report stays stale, the earlier preparation conflicts, and only a
result under the new contract restores readiness. A narrowing refresh without a
scope decision is refused.

Run it with the member regressions through the [retained harness](verification-harness.md)
and the domain runner. This gate covers pure services and the standalone
catalogue file adapter on the executed platform. Stored policy, CLI commands,
installed distributions and other platforms belong to later sequences.
