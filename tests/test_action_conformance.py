"""Run the action-adapter conformance harness for artifact publication and Git commits."""

import hashlib
from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests")]

from action_conformance import AdapterConformance
from test_cli_recording import RecordingFixture, WAIVABLE
from test_cli_workspace import POLICY

GATES3 = ("review/diff", "test/integration", "test/unit")


class ArtifactConformance(AdapterConformance, RecordingFixture):
    kind = "artifact.publish"
    module = "ledgislate.adapters.files.artifact"

    def open_ready_case(self):
        self.work = self.base / "work tree"
        for name in ("src/app.py", "test/unit/t.py", "test/integration/t.py"):
            (self.work / name).parent.mkdir(parents=True, exist_ok=True)
            (self.work / name).write_text(f"{name} v1\n")
        self.destination = self.base / "published" / "app.py"
        self.destination.parent.mkdir()
        (self.state / "GATES.md").write_text(WAIVABLE.replace('"action":"git.commit"',
                                                              '"action":"artifact.publish"'))
        selection = ("--context", "none:release")
        case = self.run_cli("begin", *selection, "--profile", "commit", "--path",
                            str(self.work), "--include", "src", "--include", "test",
                            "--request-id", "begin-release")["result"]["qualification"]
        for gate in GATES3:
            self.run_cli("done", *selection, "--gate", gate, "--file", str(self.log),
                         "--request-id", f"art-{gate}")
        return selection, case

    def options(self):
        return ("--path", str(self.work))

    def verify_options(self):
        return self.options() + ("--include", "src", "--include", "test")

    def prepare_options(self):
        return self.verify_options() + ("--destination", str(self.destination),
                                        "--artifact", "src/app.py")

    def perform(self, how):
        if how == "correct":
            shutil.copyfile(self.work / "src" / "app.py", self.destination)
        elif how == "wrong":
            self.destination.write_text("truncated")

    def disturb(self):
        self.destination.write_text("replaced by someone else\n")

    def claim(self):
        return None

    def test_digest_identity_is_the_qualified_content(self):
        prepared = self.begin()
        expected = dict(map(tuple, prepared["expected_external_state"]))
        content = (self.work / "src" / "app.py").read_bytes()
        self.assertEqual(expected["digest"], "sha256:" + hashlib.sha256(content).hexdigest())
        self.assertEqual((expected["destination_before"], expected["size"]),
                         ("absent", str(len(content))))
        # Someone writes the destination before the action: the preparation is stale.
        self.destination.write_text("early")
        verify = self.act("verify", *self.verify_options(), expect=1)["result"]
        self.assertEqual(verify["problems"], ["external_state_changed"])
        self.destination.unlink()
        self.destination.mkdir()
        result = self.observe()["result"]
        self.assertEqual((result["state"], result["reasons"]),
                         ("observed-unqualified", ["destination_not_regular_file"]))

    def test_artifact_must_be_captured_content(self):
        self.selection, self.case_id = self.open_ready_case()
        for extra in (("--artifact", "src/missing.py"), ("--artifact", "../escape"),
                      ("--artifact", "src/app.py", "--destination", "relative/path")):
            with self.subTest(extra=extra):
                argv = [*self.verify_options(), "--destination", str(self.destination),
                        *extra]
                self.assertEqual(self.act("prepare", *argv, expect=2)["error"]["code"],
                                 "invalid_request")
        self.assertEqual(self.stored().preparations, ())


class GitConformance(AdapterConformance, RecordingFixture):
    kind = "git.commit"
    module = "ledgislate.adapters.git.commit_action"

    def open_ready_case(self):
        for gate in GATES3:
            self.run_cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                         "--request-id", f"git-{gate}")
        return self.here(), self.case

    def perform(self, how):
        if how == "wrong":
            (self.repo_path / "src" / "app.py").write_text("unqualified edit")
            self.git(self.repo_path, "add", ".")
        if how != "none":
            self.git(self.repo_path, "commit", "--quiet", "-m", "the action")

    def disturb(self):
        self.git(self.repo_path, "commit", "--quiet", "--allow-empty", "-m", "on top")

    def claim(self):
        return self.git(self.repo_path, "rev-parse", "HEAD")


if __name__ == "__main__":
    unittest.main()
