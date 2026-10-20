"""Executable cohort identities respect captured links and real path traversal."""

from types import SimpleNamespace
import unittest
from unittest import mock

from test_gate_weights import WeightFixture
from ledgislate.adapters.files.workspace import capture_fileset
from ledgislate.domain.candidates import Inventory, InventoryEntry
from ledgislate.domain.executions import Command
from ledgislate.domain.identity import parse_digest
from ledgislate.domain.weights import _executable_identity, gate_weight
from platform_support import requires_execution_capture


def recorded_path(executable, *, root="/capture/tree", links=()):
    """Only the recorded path facts the pure identity helper reads."""
    inventory = Inventory(tuple(InventoryEntry(path, "symlink", "120000", "sha256:" + "a" * 64)
                                for path in links), True)
    return SimpleNamespace(executable=executable,
                           inputs=SimpleNamespace(root=root, inventory=inventory))


class RecordedExecutablePaths(unittest.TestCase):
    def test_containment_uses_components_and_normalizes_ordinary_parent_traversal(self):
        cases = (
            (None, None),
            ("/capture/tree/check", "source:check"),
            ("/capture/tree/./check", "source:check"),
            ("/capture/tree/pkg/../check", "source:check"),
            ("/capture/tree/pkg/../../tool", "/capture/tool"),
            ("/capture/tree/../tool", "/capture/tool"),
            ("/capture/tree-sibling/check", "/capture/tree-sibling/check"),
            ("/capture/tree", "/capture/tree"),
            ("/usr/bin/tool", "/usr/bin/tool"),
            ("/capture/tree/../../../../usr/bin/tool", "/usr/bin/tool"),
        )
        for executable, expected in cases:
            with self.subTest(executable=executable):
                self.assertEqual(_executable_identity(recorded_path(executable)), expected)

    def test_a_captured_link_preserves_the_original_path_before_parent_reduction(self):
        paths = (
            "/capture/tree/a/b/link/../../../tool",
            "/capture/tree/a/b/link/tool",
            "/capture/tree/a/b/link",
            "/capture/tree/a/unused/../b/link/../../../tool",
            "/capture/tree/a/b/link/../../../../outside",
        )
        for executable in paths:
            with self.subTest(executable=executable):
                run = recorded_path(executable, links=(b"a/b/link",))
                self.assertEqual(_executable_identity(run), executable)

    def test_untraversed_links_and_prefix_siblings_do_not_disable_safe_normalization(self):
        cases = (
            ("/capture/tree/pkg/../check", "source:check"),
            ("/capture/tree/a/b/link-sibling/../tool", "source:a/b/tool"),
            ("/capture/tree/a/b/../other/tool", "source:a/other/tool"),
            ("/capture/tree/../external/tool", "/capture/external/tool"),
        )
        for executable, expected in cases:
            with self.subTest(executable=executable):
                run = recorded_path(executable, links=(b"a/b/link", b"unrelated/\xff"))
                self.assertEqual(_executable_identity(run), expected)

    def test_path_inspection_uses_only_stored_inventory_without_filesystem_reads(self):
        run = recorded_path("/capture/tree/a/b/link/../../../tool", links=(b"a/b/link",))
        with mock.patch("builtins.open", side_effect=AssertionError("read a live path")), \
                mock.patch("os.stat", side_effect=AssertionError("inspected a live path")), \
                mock.patch("os.readlink", side_effect=AssertionError("resolved a live link")):
            self.assertEqual(_executable_identity(run), run.executable)


class CapturedExecutablePaths(WeightFixture):
    @requires_execution_capture
    def test_link_and_parent_traversal_to_different_external_tools_never_share_a_cohort(self):
        work = self.base / "link-source"
        (work / "a" / "b").mkdir(parents=True)
        (work / "x").mkdir()
        (work / "x" / "retained.txt").write_bytes(b"keep the link target directory\n")
        (work / "a" / "b" / "link").symlink_to("../../x", target_is_directory=True)
        # This is the path a lexical '..' reduction would name. It must never
        # execute: the OS follows the directory link before applying parents.
        (work / "tool").write_bytes(b"#!/bin/sh\nprintf 'wrong-source-tool\\n'\nexit 9\n")
        (work / "tool").chmod(0o755)
        candidate = capture_fileset(self.fresh_id("candidate"), work,
                                     ("a", "x", "tool"), store=self.root)
        case_id, _unused_ticket = self.open(candidate)
        command = Command(("./a/b/link/../../../tool",))
        captured = []
        for label, duration in (("first", 10), ("second", 90)):
            outer = self.base / label
            (outer / "runs").mkdir(parents=True)
            external = outer / "tool"
            external.write_bytes(f"#!/bin/sh\nprintf '{label}-external\\n'\nexit 0\n".encode())
            external.chmod(0o755)
            destination = outer / "runs" / "private"
            ticket = self.ticket(case_id)
            clock = mock.Mock(side_effect=(7_000_000_000,
                                           7_000_000_000 + duration * 1_000_000))
            run = self.ledger.run_candidate(
                self.root, case_id, ticket.id, command, destination=destination,
                duration_clock=clock)
            self.assert_finished(run, candidate, ticket, command)
            self.assertEqual((clock.call_count, run.duration_ms), (2, duration))
            self.assertEqual(run.executable,
                             str(destination / "a" / "b" / "link" / ".." / ".." / ".." / "tool"))
            self.assertEqual((destination / "a" / "b" / "link" / ".." / ".." / ".." / "tool")
                             .resolve(strict=True), external)
            stdout = self.root.path / "objects" / "sha256" / parse_digest(run.stdout.object_id).hex
            self.assertEqual(stdout.read_bytes(), f"{label}-external\n".encode())
            captured.append((run, duration))

        weight = gate_weight(self.case(case_id), "check")
        self.assertEqual((weight.source, weight.duration_ms, weight.samples), ("unknown", None, ()))
        self.assertEqual(weight.reason, "multiple_environments_require_selection")
        self.assertEqual(len(weight.environments), 2)
        cohorts = {row.executable: row for row in weight.environments}
        self.assertEqual(set(cohorts), {run.executable for run, _ in captured})
        for run, duration in captured:
            cohort = cohorts[run.executable]
            self.assertEqual((cohort.argv, cohort.duration_ms), (command.argv, duration))
            self.assertEqual([sample.run_id for sample in cohort.samples], [str(run.ticket.id)])
            selected = gate_weight(self.case(case_id), "check", environment_id=cohort.id)
            self.assertEqual((selected.source, selected.duration_ms), ("measured", duration))


if __name__ == "__main__":
    unittest.main()
