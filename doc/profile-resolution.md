# Frozen profile membership and gate instances

Task 01.02 resolves explicit catalogue bytes into an immutable action profile and
its complete gate-instance population. It extends the [catalogue parser](catalogue-parser.md)
and connects that population to the existing [domain evaluator](domain-contracts.md).
It performs no workspace discovery, environment detection, runner execution,
configuration activation or ledger publication.

## Authored population

Profiles still name exact gate definition IDs in `gates`. An unknown profile,
missing definition or requirement override outside those members rejects the
resolution. A missing definition cannot become a disabled optional member.
Independent profiles share definitions without acquiring each other's members.

Gate metadata can declare a `matrix`, a nonempty object of named axes with
nonempty arrays of distinct values. Axis names match `[a-z][a-z0-9_-]*`; values
are nonblank Unicode strings without whitespace or control characters. Unknown
fields, duplicate JSON keys and malformed values reject before resolution.
Omitting `matrix` gives one ordinary instance. Empty matrices and empty axis
arrays reject instead of making obligations disappear.

```markdown
## Profile commit — Qualify a commit
<!-- profile: {"id":"commit","action":"git.commit","gates":["test/unit","review/docs"],"requirements":{"review/docs":"disabled"},"allow_empty":false} -->

- [ ] **test/unit — Run all declared environments**
<!-- gate: {"id":"test/unit","matrix":{"os":["linux","macos"],"python":["3.11","3.14"]}} -->

- [ ] **review/docs — Optional documentation review**
<!-- gate: {"id":"review/docs","required":false} -->
```

Profile `requirements` maps selected definition IDs to `required`, `optional`
or `disabled`. Omission uses the definition's `required` flag, whose default is
true. A profile can strengthen an optional definition to required. It cannot
weaken or disable a required definition. Disabling an optional definition keeps
its membership and instances visible with the `disabled` disposition.
These are requirement rules, not waivers, passes or not-applicable decisions.

Task 22.02 adds optional `max_gate_weight_ms`: an inclusive nonnegative integer
ceiling for each effective required instance, not the sum. Resolution retains the
full population and an explicit support report; binding, capture and authoring
refuse excessive or unknown required weights. Optional/disabled rows do not count;
missing runtime rows and every required matrix cell do. See
[maximum-weight policies](weight-limits.md) for exact rules and scope decisions.

Expansion is the complete Cartesian product, independent of the current host,
installed interpreters and available results. No row is dropped because its
environment is unavailable. Axes, values and members are sorted deterministically
by their exact strings; Unicode is not normalized. Populations order instances
by definition ID and dimension pairs. Display order changes do not change IDs.

An ordinary instance keeps its definition ID. A matrix instance appends canonical
dimensions, for example `test/unit[os=linux,python=3.11]`. Values use uppercase
UTF-8 percent encoding except ASCII letters, digits and `-._~`, so commas,
brackets, equal signs and percent signs cannot collide with structural syntax.
IDs are stable across profiles, declaration reorderings and unrelated additions.
No identity is a filesystem path or a command. Changing a dimension value changes
that instance ID; policy reconciliation remains a separate explicit operation.

## Internal resolution and binding

`services.profiles.resolve_profile(source, profile_id)` parses supplied bytes and
returns a frozen `domain.profiles.ResolvedProfile`. It retains the source
catalogue, selected profile and complete selected definitions, plus a frozen
`ProfilePopulation` and `weight_limit` report. The population contains the profile ID, action, member IDs,
all `ProfileInstance` values and the explicit `allow_empty` flag. Each instance
retains its definition ID, dimension pairs and requirement disposition. Mutating
an input object or editing a later catalogue cannot change that snapshot.

`services.profiles.bind_profile(resolved, qualification)` produces a replacement
qualification bound to that complete population. It revalidates the resolved
snapshot against its source. It refuses a conflicting existing population and
does not silently refresh policy. Runtime rows must have known active instance
IDs and matching required flags; disabled and unknown runtime rows reject.
Sparse runtime rows are allowed as incomplete observations, never as a new
definition of the population.

The binding is carried in `Qualification.population`. Shared `evaluate` uses
the entire frozen active population, including missing runtime rows, and
`prepare_action` uses that same evaluation and checks the declared action kind.
Ordinary qualification replacements, recording and resets retain the captured
binding; replacing it with another population or removing it rejects. Existing
low-level unbound qualification construction remains available for explicitly
admitted domain facts. It does not resolve policy. These Python values are a
trusted implementation boundary, not protection from arbitrary hostile Python.

No missing row acquires an invented result, input capture or durable epoch.
Evaluation represents it as an unselected obligation and reports its ID in
`missing_runtime`. Recording and reset operations still need actual admitted
runtime rows; inspection does not manufacture writable state. The existing
selected-result, input-applicability and reset rules apply to present rows.

## Empty and incomplete reporting

Evaluation returns all active instances, plus the bound `profile_id`, explicit
`missing_runtime` and `disabled` IDs, `empty`, `allow_empty` and profile-level
`reasons`. Missing required rows are nonready. Missing optional rows remain
visible without independently blocking readiness. Disabled optional instances
are separate from missing active instances.

`empty` means zero active instances, including an all-disabled profile. The
default `allow_empty=false` makes that profile nonready with
`empty_profile_forbidden`; an authored true value permits it with
`empty_profile_allowed`. This permission never waives a missing required row in
a nonempty population. Template checkboxes supply no runtime result.

## Scope and verification

Task 01.03 maps authored `requires`, `after` and `consumes` declarations to a
frozen active-instance graph and validates its readiness and execution orders.
Binding installs those exact edges and rejects conflicting runtime relationships.
An ambiguous matrix target rejects; names, prefixes, order and shared dimensions
do not infer relationships. See [dependency graphs](dependency-graphs.md) for
mapping and separate readiness/validity explanations. Semantic policy revisions,
durable case creation, public API/CLI authoring and G01.1 integration remain their
own tasks. No new public capability is advertised by this internal service.

Focused checks in `test_profile_schema`, `test_profile_resolution` and
`test_profile_contracts` exercise production parsing, expansion, binding and shared
readiness/action refusal. They include independent exact populations, Unicode and
delimiter collisions, sparse required and optional rows, invalid overrides, empty
profiles and frozen snapshot mutations. Run these with affected catalogue and
domain regressions plus architecture/import guards using the retained
[verification harness](verification-harness.md). Evidence under
`verification/01.02` records exact commands, inputs and actual outcomes; these
focused checks do not claim installed, real Git or unexecuted release-platform
coverage.
