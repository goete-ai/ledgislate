# Executable specification, not the production engine

`reference_model.py` is a small independent oracle for synthetic UTF-8 inventories,
path sets, context changes, selected-result applicability and reset epochs. It does
not implement Git capture, durable publication, process observation, full policy
admission, filesystem byte-path transport, waivers, retention or action finalization.
Its pure reset model has no persistent side effects and is not a production API.

`invalidation-cases.json` contains 40 independently chosen expected cases. Content
values are symbolic fixture identities, not invented SHA-256s or actual test results.
Passing these cases establishes only consistency of the specified examples.

`requirements.json` maps the full product contract to pending implementation owners
and planned verification witnesses. It is not a claim of production test coverage.
`batch-request.schema.json` and `request_validation.py` describe the delivered
reset/import example subset of the implemented schema-1 protocol. Unknown operations are
rejected, not treated as future supported functionality.

Historical input identities are documented in [sources](../doc/sources.md).
The original Queuetie reference files and dependency archive are no longer retained
in this repository. Their historical completion evidence belongs to Queuetie,
not Ledgislate.

The JSON Schema validates structural shape. The standard-library request validator
also checks semantic bindings such as exact reset epoch targets, named qualification
references and original candidate agreement. Neither substitutes for the installed
engine's current-state, ticket authenticity or publication validation.
