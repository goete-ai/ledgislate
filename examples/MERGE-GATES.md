# Merge qualification gates — runtime example

The same gates as [GATES.md](GATES.md), for a `git merge` action on an integration case. These template boxes do not record runtime completion. This example permits all required evidence attachment types; projects may require stronger execution/report policies.

## Profile merge — Qualify a proposed merge result

<!-- profile: {"id":"merge","action":"git.merge","gates":["test/unit","test/integration","review/diff"]} -->

- [ ] **test/unit — Run unit checks**

<!-- gate: {"id":"test/unit","required":true,"requires":[],"after":[],"consumes":[],"inputs":{"mode":"declared","sets":["source","shared","unit"]},"evidence":{"accept":["message","file","directory","execution"]}} -->

Satisfy the full declared test obligation and retain a truthful result for the captured inputs. Shared fixtures/configuration are inputs; the other independent test directory is not.

- [ ] **test/integration — Run integration checks**

<!-- gate: {"id":"test/integration","required":true,"requires":[],"after":[],"consumes":[],"inputs":{"mode":"declared","sets":["source","shared","integration"]},"evidence":{"accept":["message","file","directory","execution"]}} -->

Satisfy the full declared test obligation and retain a truthful result for the captured inputs. Shared fixtures/configuration are inputs; the other independent test directory is not.

- [ ] **review/diff — Review the exact proposed change**

<!-- gate: {"id":"review/diff","required":true,"requires":[],"after":[],"consumes":[],"inputs":{"mode":"candidate"},"evidence":{"accept":["message","file","directory","execution"]}} -->

Review all relevant changes in the complete candidate.
