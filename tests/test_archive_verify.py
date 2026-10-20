"""20.03: delivered-archive safety, the source/tracker difference report and extraction.

`tools/verify_archive.py` checks the exact delivered ZIP against the inputs of
the build whose tests passed. These checks use real ZIP files made here:
unsafe members (escaping, absolute or backslashed paths, links, directories,
duplicates, case collisions, encryption, extra roots, bad modes) are refused;
a tracker-only closure update is reported but allowed, while any production
difference (content, mode, missing or added member) fails; the external
checksum line names the archive without being inside it; and a fresh
extraction reproduces the members exactly.
"""

import hashlib
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

from tools import verify_archive as verify

PREFIX = "ledgislate-0.1.0"


def entry(raw, mode="0o644"):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "mode": mode}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)

    def archive(self, members, name="a.zip"):
        """members: (name, raw, mode, extra) with extra flag tweaks."""
        path = self.base / name
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as stream:
            for member, raw, mode, *extra in members:
                info = zipfile.ZipInfo(member, date_time=(1980, 1, 1, 0, 0, 0))
                info.external_attr = mode << 16
                info.create_system = 3
                info.compress_type = zipfile.ZIP_DEFLATED
                for key, value in (extra[0] if extra else {}).items():
                    setattr(info, key, value)
                stream.writestr(info, raw)
        return path

    def good(self):
        return [(f"{PREFIX}/README.md", b"r\n", stat.S_IFREG | 0o644),
                (f"{PREFIX}/tools/run.py", b"#!x\n", stat.S_IFREG | 0o755),
                (f"{PREFIX}/TODO.md", b"- [ ] 20.03\n", stat.S_IFREG | 0o644)]


class MemberSafety(Fixture):
    def test_a_well_formed_archive_has_one_root_and_no_problems(self):
        problems, root = verify.member_problems(self.archive(self.good()))
        self.assertEqual((problems, root), ([], PREFIX))

    def test_every_unsafe_member_shape_is_reported(self):
        regular = stat.S_IFREG | 0o644
        cases = {
            "escape": [(f"{PREFIX}/../evil", b"x", regular)],
            "absolute": [("/etc/passwd", b"x", regular)],
            "backslash": [(f"{PREFIX}\\evil", b"x", regular)],
            "symlink": [(f"{PREFIX}/link", b"README.md", stat.S_IFLNK | 0o777)],
            "directory": [(f"{PREFIX}/dir/", b"", stat.S_IFDIR | 0o755)],
            "setuid": [(f"{PREFIX}/bin", b"x", stat.S_IFREG | 0o4755)],
            "world-writable": [(f"{PREFIX}/w", b"x", stat.S_IFREG | 0o666)],
            "case-collision": [(f"{PREFIX}/readme.md", b"x", regular)],
            "second-root": [("other/README.md", b"x", regular)],
        }
        for label, extra in cases.items():
            with self.subTest(label=label):
                problems, _ = verify.member_problems(self.archive(self.good() + extra, label + ".zip"))
                self.assertTrue(problems, label)

    def test_an_encrypted_member_is_reported(self):
        path = self.archive(self.good())
        raw = bytearray(path.read_bytes())
        # zipfile never writes the flag; set bit 0 in every local and central header.
        for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
            start = 0
            while (start := raw.find(signature, start)) != -1:
                raw[start + offset] |= 0x1
                start += 4
        path.write_bytes(bytes(raw))
        problems, _ = verify.member_problems(path)
        self.assertTrue(any("encrypted" in p for p in problems), problems)

    def test_duplicate_members_are_reported(self):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # zipfile warns about the duplicate it writes.
            path = self.archive(self.good() + [self.good()[0]])
        self.assertIn("duplicate member names", verify.member_problems(path)[0])

    def test_the_checksum_line_names_the_archive_from_outside(self):
        path = self.archive(self.good())
        line = verify.checksum_line(path)
        self.assertEqual(line, f"{hashlib.sha256(path.read_bytes()).hexdigest()}  a.zip\n")
        with zipfile.ZipFile(path) as stream:
            self.assertFalse(any(n.endswith(".sha256") for n in stream.namelist()))


class SourceVersusTracker(Fixture):
    def tested(self):
        return {"README.md": entry(b"r\n"), "tools/run.py": entry(b"#!x\n", "0o755"),
                "TODO.md": entry(b"- [ ] 20.03\n"), "codette.toml": entry(b"c\n")}

    def test_identical_payload_has_no_differences(self):
        delivered = verify.members(self.archive(self.good()), PREFIX)
        result = verify.differences(delivered, self.tested())
        self.assertEqual((result["ok"], result["production"], result["tracker_only"]),
                         (True, [], []))
        self.assertEqual(result["unchanged_production"], 2)  # codette.toml is not distributed.

    def test_a_tracker_only_closure_is_reported_and_allowed(self):
        members = self.good()
        members[2] = (f"{PREFIX}/TODO.md", b"No pending work.\n", stat.S_IFREG | 0o644)
        delivered = verify.members(self.archive(members), PREFIX)
        result = verify.differences(delivered, self.tested(),
                                    {"TODO.md": (b"- [ ] 20.03\n", b"No pending work.\n")})
        self.assertTrue(result["ok"])
        self.assertEqual([c["path"] for c in result["tracker_only"]], ["TODO.md"])
        self.assertIn("+No pending work.", result["tracker_only"][0]["diff"])

    def test_production_content_mode_missing_and_added_differences_fail(self):
        variants = {
            "content": [(f"{PREFIX}/README.md", b"changed\n", stat.S_IFREG | 0o644)] + self.good()[1:],
            "mode": [self.good()[0], (f"{PREFIX}/tools/run.py", b"#!x\n", stat.S_IFREG | 0o644),
                     self.good()[2]],
            "missing": self.good()[1:],
            "added": self.good() + [(f"{PREFIX}/stray.py", b"x\n", stat.S_IFREG | 0o644)],
            "tracker-mode": self.good()[:2] + [(f"{PREFIX}/TODO.md", b"- [ ] 20.03\n",
                                                stat.S_IFREG | 0o755)],
        }
        for kind, members in variants.items():
            with self.subTest(kind=kind):
                delivered = verify.members(self.archive(members, kind + ".zip"), PREFIX)
                result = verify.differences(delivered, self.tested())
                self.assertFalse(result["ok"])
                self.assertEqual(len(result["production"]), 1)
                self.assertEqual(result["tracker_only"], [])

    def test_caches_or_the_excluded_config_in_the_archive_fail(self):
        for member in ("src/__pycache__/m.cpython-311.pyc", "codette.toml"):
            with self.subTest(member=member):
                delivered = verify.members(self.archive(
                    self.good() + [(f"{PREFIX}/{member}", b"x", stat.S_IFREG | 0o644)],
                    member.replace("/", "_") + ".zip"), PREFIX)
                self.assertIn(member, verify.differences(delivered, self.tested())["forbidden"])


class FreshExtraction(Fixture):
    def test_extraction_reproduces_members_bytes_and_modes(self):
        path = self.archive(self.good())
        extracted = verify.extract(path, PREFIX, self.base / "out")
        self.assertEqual(verify.tree(extracted), verify.members(path, PREFIX))
        self.assertEqual(extracted.joinpath("tools/run.py").stat().st_mode & 0o777, 0o755)
        with self.assertRaises(ValueError):
            verify.extract(path, PREFIX, self.base / "out")  # Never into an existing tree.


if __name__ == "__main__":
    unittest.main()
