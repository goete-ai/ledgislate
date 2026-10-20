"""20.04: the operational handoff's commands work as documented.

Each workflow in `doc/handoff.md` runs here through the real `ledgislate`
executable against a real repository and state root: initialization, backup
and restore with verification and rebinding, hook installation, status,
removal and spool recovery, a reviewed reset, and rule testing with a reviewed
policy refresh. Every command shape executed here must also appear in the
handoff, so the document and the product cannot drift apart unnoticed.
"""

import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests")]

from test_end_to_end_workflows import GATES, WorkflowFixture

HANDOFF = ROOT / "doc" / "handoff.md"


def documented_commands():
    """Each `ledgislate ...` command line in the handoff's sh blocks, continuations joined."""
    text = HANDOFF.read_text(encoding="utf-8")
    commands = []
    for block in re.findall(r"```sh\n(.*?)```", text, re.S):
        for line in block.replace("\\\n", " ").splitlines():
            words = line.split()
            while words and "ledgislate" not in Path(words[0]).name:
                words = words[1:]
            if words and Path(words[0]).name == "ledgislate":
                commands.append(words[1:])
    return commands


def shape(argv):
    """The subcommand words and option names of a command, without values."""
    words = []
    for word in argv:
        if word.startswith("--"):
            words.append(word)
        elif not words or not words[-1].startswith("--"):
            if not any(w.startswith("--") for w in words):
                words.append(word)
    return words


class Handoff(WorkflowFixture):
    def setUp(self):
        super().setUp()
        self.executed = []
        self.init()
        self.case = self.cli("begin", "--repository", str(self.repo), "--profile", "commit",
                                 "--request-id", "begin")["result"]["qualification"]

    def run_cli(self, *argv, expect=0, state=None):
        self.executed.append(list(argv))
        return self.cli(*argv, expect=expect, state=state)

    def tearDown(self):
        documented = [set(shape(command)) for command in documented_commands()]
        for argv in self.executed:
            with self.subTest(argv=argv):
                wanted = set(shape(argv)) - {"--request-id", "--state-root", "--json"}
                self.assertTrue(any(wanted <= command for command in documented),
                                f"undocumented handoff command shape: {sorted(wanted)}")

    def test_init_with_a_source_root(self):
        other = self.base / "file-state"
        source = self.base / "source"
        source.mkdir()
        (source / "hello.txt").write_text("hello\n")
        self.run_cli("init", "--source-root", str(source), state=other)
        self.assertTrue((other / "root.json").exists() or any(other.iterdir()))

    def test_backup_restore_verify_and_rebind(self):
        for gate in GATES:
            self.cli("done", "--qualification", self.case, "--gate", gate,
                     "--message", "reviewed", "--request-id", f"done-{gate}")
        backup = self.base / "backup"
        self.run_cli("backup", "--output", str(backup))
        self.assertTrue(self.run_cli("verify", "--payloads")["result"]["ok"])
        self.run_cli("diagnose", expect=(0, 1))
        restored = self.base / "restored"
        self.run_cli("restore", "--backup", str(backup), state=restored)
        self.assertTrue(self.run_cli("verify", "--payloads", state=restored)["result"]["ok"])
        self.run_cli("rebind", "--repository", str(self.repo), state=restored)
        self.assertEqual(self.run_cli("check", "--qualification", self.case, state=restored)
                         ["outcome"], "succeeded")

    def test_hooks_install_status_uninstall_and_spool_recovery(self):
        status = self.run_cli("hooks", "status", "--repository", str(self.repo))["result"]
        self.assertEqual(status["scope"], "common")
        self.run_cli("hooks", "install", "--repository", str(self.repo), "--scope", "common",
                     "--hook", "pre-commit", "--hook", "post-commit")
        hooks = Path(self.git(self.repo, "rev-parse", "--path-format=absolute",
                              "--git-path", "hooks"))
        self.assertTrue((hooks / "pre-commit").is_file() and (hooks / "post-commit").is_file())
        self.assertEqual(self.run_cli("hooks", "spool")["result"]["entries"], [])
        self.run_cli("hooks", "replay")
        refused = self.run_cli("hooks", "discard", "--entry", "no-such-entry", expect=2)
        self.assertEqual(refused["error"]["code"], "invalid_request")
        self.run_cli("hooks", "uninstall", "--repository", str(self.repo), "--hook", "pre-commit")
        self.assertFalse((hooks / "pre-commit").exists())
        self.assertTrue((hooks / "post-commit").is_file())

    def test_a_reset_applies_exactly_the_reviewed_preview(self):
        self.cli("done", "--qualification", self.case, "--gate", "test/unit",
                 "--message", "passed", "--request-id", "unit")
        preview = self.run_cli("reset", "--qualification", self.case, "--gate", "test/unit",
                               "--reason", "runner was wrong", "--dry-run")["result"]
        self.cli("done", "--qualification", self.case, "--gate", "review/diff",
                 "--message", "reviewed", "--request-id", "review")
        stale = self.run_cli("reset", "--qualification", self.case, "--gate", "test/unit",
                             "--reason", "runner was wrong",
                             "--expect-revision", str(preview["expected_revision"]),
                             "--expect-policy", preview["expected_policy"], expect=(1, 2))
        self.assertFalse(stale["ok"])  # Something changed since the preview.
        preview = self.run_cli("reset", "--qualification", self.case, "--gate", "test/unit",
                               "--reason", "runner was wrong", "--dry-run")["result"]
        self.run_cli("reset", "--qualification", self.case, "--gate", "test/unit",
                     "--reason", "runner was wrong",
                     "--expect-revision", str(preview["expected_revision"]),
                     "--expect-policy", preview["expected_policy"])

    def test_rules_test_and_a_reviewed_policy_refresh(self):
        cases = self.work / "rule-cases.json"
        cases.write_text(json.dumps({"gates": {}, "cases": []}))
        self.assertEqual(self.run_cli("rules", "test", "--cases", str(cases))["result"]["failed"], [])
        gates = self.state / "GATES.md"
        gates.write_text(gates.read_text().replace(
            "Review the exact staged diff", "Review the exact staged diff and its tests", 1))
        preview = self.run_cli("policy", "refresh", "--qualification", self.case,
                               "--reason", "new integration gate", "--dry-run")["result"]
        self.assertFalse(preview["applied"])
        self.run_cli("policy", "refresh", "--qualification", self.case,
                     "--reason", "new integration gate",
                     "--expect-revision", str(preview["expected_revision"]),
                     "--expect-policy", preview["expected_policy"])
        self.run_cli("impact", "--qualification", self.case, "--repository", str(self.repo))
        self.run_cli("check", "--qualification", self.case, expect=1)


if __name__ == "__main__":
    unittest.main()
