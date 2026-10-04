"""G01.1 integration: authored file to frozen policy, refresh and action refusal.

One scenario drives the catalogue sequence end to end through its service and
file-adapter boundary with two profiles sharing definitions, a matrix and all
three dependency kinds. Expected instances, edges and states are literal.
"""

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.adapters.files.catalogue import read_catalogue, write_proposal
from ledgislate.domain.actions import ActionDescriptor, prepare_action, validate_preparation
from ledgislate.domain.contracts import (Candidate, Gate, Projection, Qualification, Result,
                                         Selection, evaluate, record)
from ledgislate.domain.errors import Conflict, InvalidRequest, NotReady
from ledgislate.domain.identity import digest_bytes
from ledgislate.domain.policy import Narrowing, ScopeDecision
from ledgislate.services.authoring import Change, propose_changes
from ledgislate.services.policy import (capture_policy, create_qualification, preview_refresh,
                                        propose_refresh)
from test_policy_revisions import gate, profile

INPUTS = Projection((("tree", "tree-1"),))
CATALOGUE = (
    b"# Project gates\n\n"
    + gate("build", text="Build the tree from a clean checkout.")
    + gate("unit", requires=["build"], matrix={"python": ["3.11", "3.14"]},
           text="Run the unit suite.")
    + gate("package", consumes=["build"], after=["review"], text="Package the built tree.")
    + gate("review", required=False, text="Review the diff.")
    + profile(("build", "unit", "review"))
    + profile(("build", "package", "review"), title="Qualify release",
              requirements={"review": "required"}).replace(
                  b'"id": "commit"', b'"id": "release"').replace(
                  b"Profile commit", b"Profile release").replace(b"git.commit", b"artifact.publish")
)
UNIT = ("unit[python=3.11]", "unit[python=3.14]")


def new(profile_id, rows):
    empty = Qualification(f"case-{profile_id}", Candidate("candidate", "content"), "unfrozen",
                          tuple(Gate(name, 0, INPUTS) for name in rows))
    return empty


def passed(value, name, result_id=None, consumed=()):
    contract = dict(value.policy.contracts)[name]
    return record(value, Result(result_id or f"{value.id}:{name}", name, "candidate", 0,
                                "passed", INPUTS, contract=contract, consumed=consumed))


def states(value):
    return {item.gate_id: (item.outcome, item.applicability, item.ready)
            for item in evaluate(value).gates}


class CatalogueSequence(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-g01-")
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name).resolve() / "GATES.md"
        self.path.write_bytes(CATALOGUE)

    def test_multi_profile_lifecycle_and_changed_policy_refusal(self):
        # Authored definitions resolve to exact per-profile instances and edges.
        source = read_catalogue(self.path).document.source
        commit = create_qualification(new("commit", ("build",) + UNIT), source, "commit")
        release = create_qualification(new("release", ("build", "package", "review")),
                                       source, "release")
        self.assertEqual([(i.id, i.requirement) for i in commit.population.instances],
                         [("build", "required"), ("review", "optional"),
                          (UNIT[0], "required"), (UNIT[1], "required")])
        self.assertEqual([(i.id, i.requirement) for i in release.population.instances],
                         [("build", "required"), ("package", "required"),
                          ("review", "required")])
        self.assertEqual([(e.dependent, e.prerequisite, e.kind) for e in commit.graph.edges],
                         [(UNIT[0], "build", "requires"), (UNIT[1], "build", "requires")])
        self.assertEqual([(e.dependent, e.prerequisite, e.kind) for e in release.graph.edges],
                         [("package", "review", "after"), ("package", "build", "consumes")])
        self.assertNotEqual(commit.policy_id, release.policy_id)
        # Shared definitions have one contract across profiles.
        self.assertEqual(dict(commit.policy.contracts)["build"],
                         dict(release.policy.contracts)["build"])

        # Commit profile: requires blocks readiness; the optional member does not.
        commit = passed(commit, UNIT[0])
        self.assertEqual(states(commit)[UNIT[0]], ("passed", "current", False))
        commit = passed(passed(commit, "build"), UNIT[1])
        self.assertEqual(evaluate(commit).missing_runtime, ("review",))
        self.assertTrue(evaluate(commit).ready)
        prepared = prepare_action(commit, "commit-1", ActionDescriptor("git.commit", "candidate"))
        with self.assertRaisesRegex(Conflict, "action kind differs"):
            prepare_action(commit, "x", ActionDescriptor("artifact.publish", "candidate"))

        # Release profile: consumes binds the exact build result; after only orders.
        release = passed(release, "build")
        release = passed(release, "package",
                         consumed=(Selection("build", "case-release:build", 0),))
        self.assertEqual(states(release)["package"], ("passed", "current", True))
        self.assertFalse(evaluate(release).ready)  # review is required in this profile
        with self.assertRaises(NotReady):
            prepare_action(release, "release-1", ActionDescriptor("artifact.publish", "candidate"))
        release = passed(release, "review")
        self.assertTrue(evaluate(release).ready)
        order = evaluate(release).analysis.execution_order
        self.assertLess(order.index("review"), order.index("package"))
        rebuilt = passed(release, "build", "case-release:build-2")
        self.assertEqual(states(rebuilt)["package"], ("passed", "stale", False))

        # An authored edit is validated as a whole and published to the file.
        base = digest_bytes(source)
        with self.assertRaisesRegex(InvalidRequest, "dangling reference"):
            propose_changes(source, (Change("retire", "gate", "build"),), expected=base)
        proposal = propose_changes(source, (
            Change("edit", "gate", "build", description="Build with warnings as errors."),
            Change("edit", "profile", "commit",
                   metadata={"id": "commit", "action": "git.commit", "gates": ["build", "unit"]}),
        ), expected=base)
        self.assertEqual([(row.profile_id, row.status) for row in proposal.preview],
                         [("commit", "changed"), ("release", "changed")])
        write_proposal(read_catalogue(self.path), proposal)
        edited = read_catalogue(self.path).document.source
        self.assertEqual(edited, proposal.after.source)

        # Publishing the file changed no existing qualification or prepared action.
        self.assertEqual(commit.policy, capture_policy(source, "commit"))
        self.assertTrue(evaluate(commit).ready)
        validate_preparation(prepared, commit)

        # Refresh is explicit; stale revisions refuse and nothing is narrowed silently.
        change = preview_refresh(commit, edited)
        self.assertEqual((change.removed, change.narrowings, [c.gate_id for c in change.changed]),
                         ((("review", "optional"),), (), ["build"]))
        with self.assertRaisesRegex(Conflict, "revision changed"):
            propose_refresh(commit, edited, reason="edit", expected_revision=0,
                            expected_policy_id=commit.policy.id)
        with self.assertRaisesRegex(Conflict, "not narrowed"):
            propose_refresh(commit, edited, reason="edit", expected_revision=commit.revision,
                            expected_policy_id=commit.policy.id, scope_decision=ScopeDecision(
                                "unneeded", (Narrowing("gate_removed", "review"),)))
        refreshed = propose_refresh(commit, edited, reason="stricter build",
                                    expected_revision=commit.revision,
                                    expected_policy_id=commit.policy.id)

        # Changed-policy refusal: the old build report no longer qualifies anything.
        self.assertEqual(states(refreshed), {
            "build": ("passed", "stale", False),
            UNIT[0]: ("passed", "current", False), UNIT[1]: ("passed", "current", False)})
        self.assertFalse(evaluate(refreshed).ready)
        with self.assertRaises(NotReady):
            prepare_action(refreshed, "commit-2", ActionDescriptor("git.commit", "candidate"))
        with self.assertRaisesRegex(Conflict, "prepared qualification has changed"):
            validate_preparation(prepared, refreshed)
        late = record(refreshed, Result("late-old-contract", "build", "candidate", 0, "passed",
                                        INPUTS, contract=dict(commit.policy.contracts)["build"]))
        self.assertFalse(evaluate(late).ready)
        self.assertEqual(prepared.qualification.policy, capture_policy(source, "commit"))
        self.assertEqual(refreshed.policy_events[0].previous, capture_policy(source, "commit"))

        # A result under the new contract restores readiness; history is intact.
        current = passed(late, "build", "case-commit:build-new")
        self.assertTrue(evaluate(current).ready)
        self.assertEqual([r.id for r in current.results],
                         ["case-commit:unit[python=3.11]", "case-commit:build",
                          "case-commit:unit[python=3.14]", "late-old-contract",
                          "case-commit:build-new"])
        prepare_action(current, "commit-2", ActionDescriptor("git.commit", "candidate"))

        # The release case needs an auditable decision to drop nothing here, but
        # removing its required gate would: the narrowing is refused undecided.
        narrowed = propose_changes(edited, (
            Change("edit", "profile", "release",
                   metadata={"id": "release", "action": "artifact.publish",
                             "gates": ["build", "package"], "requirements": {}}),
            Change("edit", "gate", "package",
                   metadata={"id": "package", "consumes": ["build"]}),
        )).after.source
        with self.assertRaisesRegex(Conflict, "undecided: gate_removed review"):
            propose_refresh(release, narrowed, reason="drop review",
                            expected_revision=release.revision,
                            expected_policy_id=release.policy.id)
        self.assertTrue(evaluate(release).ready)


if __name__ == "__main__":
    unittest.main()
