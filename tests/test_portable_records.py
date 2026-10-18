"""Task 17.03: portable export and explicit import of qualification records.

A real source state root holds a finalized commit case (file, directory and
message evidence, a reset barrier, a wrapped commit's action history) and a
younger open case. Through the public CLI:

- full and metadata-only exports round-trip into a fresh state root with
  identities, results, reset epochs and action bindings intact; a
  metadata-only archive states every payload it leaves out;
- imported cases stay imported: never selected, never changed, never
  linked, and never used for local actions;
- local attachment is an explicit `--attach`;
- duplicate and conflicting histories are reported or refused;
- hostile archives (paths, links, devices, duplicates, tampered or
  undeclared members, compression) are refused before anything is written.
"""

import contextlib
import io
import json
from pathlib import Path
import sys
import tarfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import canonical_json, digest_bytes, parse_id
from ledgislate.storage.inspection import inspect
from ledgislate.storage.portable import MANIFEST
from ledgislate.wiring import FileLedger, main
from test_git_commit_wrapper import WrapperFixture
from test_storage_files import listing


class PortableFixture(WrapperFixture):
    def setUp(self):
        super().setUp()
        self.cli("done", *self.here(), "--gate", "test/integration", "--directory",
                 str(self.reports), "--request-id", "reports")
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "flaky runner",
                 "--request-id", "reset-unit")
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "unit rerun ok",
                 "--request-id", "unit-again")
        self.assertEqual(self.wrapper("-m", "first")[0]["result"]["ledger_outcome"],
                         "finalized")
        self.first = self.case
        (self.repo_path / "src/app.py").write_text("second change\n")
        self.git(self.repo_path, "add", "src/app.py")
        self.open_case = self.cli("begin", *self.here(), "--profile", "commit",
                                  "--request-id", "begin-2")["result"]["qualification"]
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "second review",
                 "--request-id", "second-review")
        self.dest = self.base / "dest"
        self.at(self.dest, "init", "--state-root", str(self.dest))

    def at(self, state, *argv, expect=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(state), "--json"]
                          if argv[0] != "init" else [*argv, "--json"])
        self.assertEqual(status, expect, (argv, out.getvalue(), err.getvalue()))
        return json.loads(out.getvalue() or err.getvalue())

    def export(self, *options, name="all.tar"):
        path = self.base / name
        result = self.cli("export", *options, "--output", str(path))["result"]
        return path, result

    def stored(self, state, case):
        ledger = FileLedger()
        return ledger.load_cases(ledger.admit_root(str(state))).get(parse_id(case, "qualification"))

    def members(self, path):
        with tarfile.open(path) as archive:
            return {i.name: archive.extractfile(i).read() for i in archive.getmembers()}

    def rewrite(self, path, members, *, extra=(), manifest=None, name=None):
        """A new tar with these members (and optional raw TarInfo extras)."""
        self.hostile = getattr(self, "hostile", 0) + 1
        target = self.base / (name or f"hostile-{self.hostile}.tar")
        with tarfile.open(target, "w") as archive:
            for member, data in members.items():
                info = tarfile.TarInfo(member)
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
            for info, data in extra:
                archive.addfile(info, io.BytesIO(data) if data is not None else None)
        return target


class RoundTrips(PortableFixture):
    def test_a_full_export_round_trips_identities_resets_and_action_history(self):
        path, exported = self.export("--all")
        self.assertEqual(exported["scope"], {"cases": sorted([self.first, self.open_case]),
                                             "payloads": "full"})
        self.assertEqual(exported["absent_payloads"], {})
        before = listing(self.dest)
        imported = self.at(self.dest, "import", "--archive", str(path))["result"]
        self.assertNotEqual(listing(self.dest), before)
        self.assertEqual(sorted(imported["imported"]), sorted([self.first, self.open_case]))
        self.assertEqual(imported["source"], exported["source"])
        for case in (self.first, self.open_case):
            source, copy = self.stored(self.state, case), self.stored(self.dest, case)
            self.assertEqual(copy, source)  # Identities, results, resets, actions.
            self.assertEqual(imported["imported"][case]["source_context"], source.context)
        finalized = self.stored(self.dest, self.first)
        self.assertEqual({g.id: g.epoch for g in finalized.qualification.gates}["test/unit"], 1)
        self.assertEqual(len(finalized.qualification.reset_events), 1)
        self.assertEqual([r.state for r in finalized.actions], ["finalized"])
        self.assertTrue(finalized.action_uses)
        # Never selected for, or matched to, any local repository.
        rows = self.at(self.dest, "cases")["result"]["cases"]
        self.assertTrue(all(r["imported"] and not r["current"] for r in rows))
        report = self.at(self.dest, "verify", "--payloads")["result"]
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(report["scope"]["imported_cases"], 2)
        # Every capture keeps its identity and exact bytes.
        ledger = FileLedger()
        root = ledger.admit_root(str(self.dest))
        for row in finalized.evidence:
            for item in row.evidence:
                self.assertEqual(inspect(root, parse_id(item.capture, "capture")).availability,
                                 "owned_original")
        # The exact import replays; another request finds the cases already present.
        again = self.at(self.dest, "import", "--archive", str(path))
        self.assertEqual(again["result"]["imported"], imported["imported"])
        other = self.at(self.dest, "import", "--archive", str(path), "--request-id", "again")
        self.assertEqual(sorted(other["result"]["already_present"]),
                         sorted([self.first, self.open_case]))
        self.assertEqual(other["result"]["imported"], {})

    def test_a_metadata_only_export_states_every_missing_payload(self):
        path, exported = self.export("--qualification", self.first, "--metadata-only",
                                     name="meta.tar")
        self.assertEqual(exported["scope"]["payloads"], "metadata_only")
        self.assertTrue(exported["absent_payloads"])
        self.assertEqual(set(exported["absent_payloads"].values()), {"not_exported"})
        self.assertFalse(any(n.startswith("objects/") for n in self.members(path)))
        imported = self.at(self.dest, "import", "--archive", str(path))["result"]
        self.assertEqual(imported["absent_payloads"], exported["absent_payloads"])
        self.assertEqual(self.stored(self.dest, self.first), self.stored(self.state, self.first))
        report = self.at(self.dest, "verify", "--payloads")["result"]
        self.assertTrue(report["ok"], report["problems"])
        # Checked payloads that are absent are the declared ones, never "missing".
        self.assertTrue(report["declared_absent"])
        self.assertLessEqual(set(report["declared_absent"].items()),
                             set(exported["absent_payloads"].items()))
        # The bytes are honestly absent: present clearance needs them, history keeps them.
        ledger = FileLedger()
        root = ledger.admit_root(str(self.dest))
        case = self.stored(self.dest, self.first)
        capture = case.evidence[0].evidence[0].capture
        self.assertEqual(inspect(root, parse_id(capture, "capture")).availability, "missing")
        self.assertEqual(case.qualification.results,
                         self.stored(self.state, self.first).qualification.results)


class ImportedStayImported(PortableFixture):
    def test_imported_cases_are_read_only_and_never_clear_local_gates(self):
        path, _ = self.export("--all")
        self.at(self.dest, "import", "--archive", str(path))
        before = listing(self.dest)
        for argv in (("done", "--qualification", self.open_case, "--gate", "test/unit",
                      "--message", "local claim", "--request-id", "local"),
                     ("reset", "--qualification", self.open_case, "--gate", "test/unit",
                      "--reason", "x", "--request-id", "local-reset"),
                     ("action", "prepare", "--qualification", self.open_case, "--action",
                      "imported-claim", "--commit-args", json.dumps(["-m", "x"]),
                      "--request-id", "imported-prepare"),
                     ("action", "observe", "--qualification", self.first, "--action",
                      self.stored(self.dest, self.first).preparations[0].action_id,
                      "--commit", "0" * 40, "--request-id", "observe")):
            with self.subTest(argv[0]):
                refused = self.at(self.dest, *argv, expect=2)["error"]
                self.assertIn("imported from another state root", refused["message"])
        self.assertEqual(listing(self.dest), before)
        # An imported action claim cannot be prepared again or linked into a local case.
        local_repo = self.base / "local repo"
        local_repo.mkdir()
        self.git(local_repo, "init", "-q")
        for name in ("src/app.py", "test/unit/t.py", "test/integration/t.py"):
            (local_repo / name).parent.mkdir(parents=True, exist_ok=True)
            (local_repo / name).write_text(name)
        self.git(local_repo, "add", ".")
        (self.dest / "GATES.md").write_text((self.state / "GATES.md").read_text())
        (self.dest / "ledgislate.toml").write_text((self.state / "ledgislate.toml").read_text())
        local = self.at(self.dest, "begin", "--repository", str(local_repo), "--profile",
                        "commit", "--request-id", "local-begin")["result"]["qualification"]
        linked = self.at(self.dest, "link", "--qualification", local, "--from", self.first,
                         "--gate", "review/diff", "--request-id", "laundered", expect=2)
        self.assertIn("cannot clear a local gate", linked["error"]["message"])
        # Reading an imported case stays possible, and says it is imported.
        self.assertIn(self.first, [r["id"] for r in self.at(self.dest, "cases")["result"]
                                   ["cases"] if r["imported"]])
        self.at(self.dest, "history", "--qualification", self.first)
        checked = self.at(self.dest, "check", "--qualification", self.open_case, expect=1)
        self.assertEqual(checked["result"]["imported"]["source"]["store"],
                         self.at(self.dest, "import", "--archive", str(path))["result"][
                             "source"]["store"])
        self.assertIn("never clear local gates", checked["result"]["imported"]["note"])
        local_check = self.at(self.dest, "check", "--qualification", local, expect=1)
        self.assertNotIn("imported", local_check["result"])

    def test_local_attachment_is_explicit(self):
        path, _ = self.export("--qualification", self.open_case, name="open.tar")
        local_repo = self.base / "attach repo"
        local_repo.mkdir()
        self.git(local_repo, "init", "-q")
        # Without --attach the imported case keeps its source context; select refuses.
        unattached = self.base / "unattached"
        self.at(unattached, "init", "--state-root", str(unattached))
        self.at(unattached, "import", "--archive", str(path))
        refused = self.at(unattached, "select", "--repository", str(local_repo),
                          "--qualification", self.open_case, "--request-id", "s", expect=2)
        self.assertIn("only in the context it belongs to", refused["error"]["message"])
        with self.assertRaises(AssertionError):  # A context alone never attaches.
            self.at(self.dest, "import", "--archive", str(path), "--repository",
                    str(local_repo), expect=0)
        attached = self.at(self.dest, "import", "--archive", str(path), "--attach",
                           self.open_case, "--repository", str(local_repo))["result"]
        row = attached["imported"][self.open_case]
        self.assertNotEqual(row["context"], row["source_context"])
        self.at(self.dest, "select", "--repository", str(local_repo), "--qualification",
                self.open_case, "--request-id", "explicit-select")
        self.assertEqual(self.at(self.dest, "check", "--repository", str(local_repo),
                                 expect=1)["result"]["qualification"], self.open_case)
        refused = self.at(self.dest, "done", "--repository", str(local_repo), "--gate",
                          "test/unit", "--message", "x", "--request-id", "x", expect=2)
        self.assertIn("imported from another state root", refused["error"]["message"])


class DuplicatesAndConflicts(PortableFixture):
    def test_duplicates_are_reported_and_conflicting_histories_refused(self):
        path, _ = self.export("--qualification", self.open_case, name="open.tar")
        same = self.cli("import", "--archive", str(path))["result"]  # Into its own source.
        self.assertEqual((same["imported"], same["already_present"]), ({}, [self.open_case]))
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "later",
                 "--request-id", "later")  # The source history moves on.
        before = listing(self.state)
        refused = self.cli("import", "--archive", str(path), "--request-id", "stale",
                           expect=2)["error"]
        self.assertEqual(refused["code"], "conflict")
        self.assertIn("conflicting local history", refused["message"])
        self.assertEqual(listing(self.state), before)


    def test_a_duplicate_capture_identity_with_other_facts_is_refused(self):
        path, _ = self.export("--qualification", self.first, name="first.tar")
        capture = next(n for n in self.members(path) if n.startswith("captures/"))[9:-5]
        self.at(self.dest, "import", "--archive", str(path))
        # An archive carrying a record with the same capture ID but other facts.
        record = json.loads((self.dest / "staging" / f"{capture}.json").read_text())
        record["size"] += 1
        archive = self.members(path)
        archive[f"captures/{capture}.json"] = canonical_json(record)
        manifest = json.loads(archive[MANIFEST])
        manifest["inventory"][f"captures/{capture}.json"] = {
            "sha256": digest_bytes(archive[f"captures/{capture}.json"]).hex,
            "size": len(archive[f"captures/{capture}.json"])}
        archive[MANIFEST] = canonical_json(manifest)
        forged = self.rewrite(path, archive)
        target = self.base / "third"
        self.at(target, "init", "--state-root", str(target))
        (target / "staging").mkdir()
        (target / "staging" / f"{capture}.json").write_bytes(
            (self.dest / "staging" / f"{capture}.json").read_bytes())
        before = listing(target)
        refused = self.at(target, "import", "--archive", str(forged), expect=2)["error"]
        self.assertEqual(refused["code"], "conflict")
        self.assertIn(capture, refused["message"])
        self.assertEqual(listing(target), before)


class HostileArchives(PortableFixture):
    def assert_refused(self, archive, text):
        before = listing(self.dest)
        found = self.at(self.dest, "import", "--archive", str(archive), expect=None)
        self.assertFalse(found["ok"], found)
        self.assertIn(text, found["error"]["message"])
        self.assertEqual(listing(self.dest), before)

    def at(self, state, *argv, expect=0):
        if expect is not None:
            return super().at(state, *argv, expect=expect)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            main([*argv, "--state-root", str(state), "--json"])
        return json.loads(out.getvalue() or err.getvalue())

    def test_hostile_members_are_refused_before_any_write(self):
        path, _ = self.export("--qualification", self.first, name="good.tar")
        good = self.members(path)
        manifest = json.loads(good[MANIFEST])
        some = next(n for n in good if n.startswith("captures/"))

        def link(kind, name, target):
            info = tarfile.TarInfo(name)
            info.type, info.linkname = kind, target
            return info, None

        cases = {
            "parent path": (self.rewrite(path, {**good, "../evil.json": b"{}"}), "path"),
            "absolute path": (self.rewrite(path, {**good, "/etc/evil": b"{}"}), "path"),
            "symlink": (self.rewrite(path, good, extra=(link(tarfile.SYMTYPE, "objects/sha256/"
                                                               + "a" * 64, "/etc/passwd"),)),
                        "only regular files"),
            "hard link": (self.rewrite(path, good, extra=(link(tarfile.LNKTYPE, "policies/"
                                                                + "b" * 64 + ".json",
                                                                some),)), "only regular files"),
            "device": (self.rewrite(path, good, extra=(link(tarfile.CHRTYPE, "captures/cap_"
                                                             + "c" * 32 + ".json", ""),)),
                       "only regular files"),
            "unexpected": (self.rewrite(path, {**good, "notes.txt": b"hi"}), "unexpected"),
            "duplicate": (self.rewrite(path, good, extra=((self._info(some, good[some]),
                                                           good[some]),)), "duplicate"),
            "undeclared": (self.rewrite(path, {**good, "captures/cap_" + "d" * 32 + ".json":
                                               b"{}"}), "inventory"),
            "tampered": (self.rewrite(path, {**good, some: good[some].replace(b'"', b"'", 1)}),
                         "differs from its inventory"),
            "no manifest": (self.rewrite(path, {k: v for k, v in good.items()
                                                if k != MANIFEST}), "no MANIFEST"),
            "unknown format": (self.rewrite(path, {**good, MANIFEST: canonical_json(
                {**manifest, "format": "other.v9"})}), "unknown portable archive format"),
        }
        for label, (archive, text) in cases.items():
            with self.subTest(label):
                self.assert_refused(archive, text)
        compressed = self.base / "compressed.tar.gz"
        with tarfile.open(compressed, "w:gz") as archive:
            archive.add(path, arcname=MANIFEST)
        self.assert_refused(compressed, "not an uncompressed portable archive")

    def _info(self, name, data):
        info = tarfile.TarInfo(name)
        info.size = len(data)
        return info

    def test_incomplete_and_inconsistent_archives_are_refused(self):
        path, _ = self.export("--qualification", self.first, name="good.tar")
        good = self.members(path)
        manifest = json.loads(good[MANIFEST])
        some = next(n for n in good if n.startswith("captures/"))
        dropped = {k: v for k, v in good.items() if k != some}
        inventory = {k: v for k, v in manifest["inventory"].items() if k != some}
        self.assert_refused(self.rewrite(path, {**dropped, MANIFEST: canonical_json(
            {**manifest, "inventory": inventory})}), "lacks capture records")
        objects = [k for k in good if k.startswith("objects/")]
        stripped = {k: v for k, v in good.items() if k not in objects}
        inventory = {k: v for k, v in manifest["inventory"].items() if k not in objects}
        self.assert_refused(self.rewrite(path, {**stripped, MANIFEST: canonical_json(
            {**manifest, "inventory": inventory})}), "neither contains nor declares absent")


if __name__ == "__main__":
    unittest.main()
