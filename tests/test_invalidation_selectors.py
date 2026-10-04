"""Path selector grammar fixtures with literal expected matches."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.selectors import (InputSet, Selector, changed_paths, parse_selector,
                                         select)

PATHS = (b"a.py", b"src/a.py", b"src/deep/b.py", b"src/.hidden", b".github/ci.yml",
         b"srcfile.txt", b"src", b"test/unit/t.py", b"test/integration/t.py",
         b"lit[1].txt", b"back\\slash.txt", "café.txt".encode(), b"bad\xff.bin",
         b"src/a.pyc", b"x/a.py/y")


def hits(selector):
    return [p for p in PATHS if parse_selector(selector).matches(p)]


class Grammar(unittest.TestCase):
    def test_literals_and_prefixes(self):
        self.assertEqual(hits({"literal": "src/a.py"}), [b"src/a.py"])
        self.assertEqual(hits({"literal": "lit[1].txt"}), [b"lit[1].txt"])
        self.assertEqual(hits({"literal": "back\\slash.txt"}), [b"back\\slash.txt"])
        self.assertEqual(hits({"prefix": "src/"}),
                         [b"src/a.py", b"src/deep/b.py", b"src/.hidden", b"src/a.pyc"])
        self.assertNotIn(b"srcfile.txt", hits({"prefix": "src/"}))
        self.assertNotIn(b"src", hits({"prefix": "src/"}))

    def test_star_and_question_stay_within_a_segment(self):
        self.assertEqual(hits("*.py"), [b"a.py"])
        self.assertEqual(hits("src/*.py"), [b"src/a.py"])
        self.assertEqual(hits("src/a.py?"), [b"src/a.pyc"])
        self.assertEqual(hits("src/*"), [b"src/a.py", b"src/.hidden", b"src/a.pyc"])
        self.assertEqual(hits("?.py"), [b"a.py"])

    def test_double_star_matches_zero_or_more_segments_including_dotfiles(self):
        self.assertEqual(hits("**/a.py"), [b"a.py", b"src/a.py"])
        self.assertEqual(hits("src/**"), [b"src/a.py", b"src/deep/b.py", b"src/.hidden",
                                          b"src/a.pyc"])
        self.assertEqual(hits("src/**/b.py"), [b"src/deep/b.py"])
        self.assertEqual(hits("**/*.yml"), [b".github/ci.yml"])
        self.assertEqual(hits("**/.hidden"), [b"src/.hidden"])
        self.assertIn(b"x/a.py/y", hits("**/a.py/**"))
        self.assertEqual(len(hits("**")), len(PATHS))
        self.assertEqual(hits("**/**/b.py"), [b"src/deep/b.py"])

    def test_unicode_and_non_utf8_names_match_by_bytes(self):
        self.assertEqual(hits("café.txt"), ["café.txt".encode()])
        self.assertEqual(hits("café.txt"), [])  # No normalization.
        self.assertEqual(hits("CAFÉ.TXT"), [])   # No case folding.
        self.assertEqual(hits({"literal_base64": "YmFk/y5iaW4="}), [b"bad\xff.bin"])
        self.assertEqual(hits("bad?.bin"), [b"bad\xff.bin"])

    def test_rejected_syntax(self):
        for value in ("/abs", "a//b", "./a", "a/../b", "a/", "", "src/**x", "a**/b",
                      "[ab].py", "{a,b}.py", "!a.py", {"prefix": "src"}, {"prefix": "/"},
                      {"literal": "a", "glob": "b"}, {"regex": ".*"}, 7,
                      {"literal_base64": "%%%"}, {"literal": "a\x00b"}, "\ud800"):
            with self.subTest(value=value):
                with self.assertRaises(InvalidRequest):
                    parse_selector(value)
        with self.assertRaises(InvalidRequest):
            Selector("regex", b".*")
        with self.assertRaises(InvalidRequest):
            parse_selector("*.py").matches("a.py")

    def test_no_shell_or_host_glob_expansion(self):
        for value in ("$(rm -rf /)", "~/x", "*`id`*", "$HOME/*"):
            selector = parse_selector(value)
            self.assertEqual(hits(value), [])
            self.assertTrue(selector.matches(value.encode()))

    def test_pathological_patterns_finish_quickly(self):
        selector = parse_selector("**/" + "*a" * 20 + "/b")
        self.assertFalse(selector.matches(b"/".join([b"a" * 50] * 30)))


class Sets(unittest.TestCase):
    def test_union_minus_exclusions_with_globals_preserved(self):
        source = InputSet("source", (parse_selector("src/**"),), (parse_selector("**/*.pyc"),))
        unit = InputSet("unit", (parse_selector("test/unit/**"), parse_selector("src/**")))
        materialize = InputSet("git", (parse_selector({"literal": "src/a.pyc"}),))
        self.assertEqual(select(PATHS, (source,)),
                         {b"src/a.py", b"src/deep/b.py", b"src/.hidden"})
        self.assertEqual(select(PATHS, (source, unit)),
                         {b"src/a.py", b"src/deep/b.py", b"src/.hidden", b"src/a.pyc",
                          b"test/unit/t.py"})
        self.assertIn(b"src/a.pyc", select(PATHS, (source,), global_sets=(materialize,)))
        self.assertEqual(select(PATHS, (unit, source)), select(PATHS, (source, unit)))
        with self.assertRaises(InvalidRequest):
            InputSet("empty", ())

    def test_renames_affect_old_and_new_paths(self):
        self.assertEqual(changed_paths(b"test/unit/t.py", b"test/integration/t.py"),
                         (b"test/integration/t.py", b"test/unit/t.py"))
        self.assertEqual(changed_paths(None, b"new.py"), (b"new.py",))
        self.assertEqual(changed_paths(b"old.py", None), (b"old.py",))


if __name__ == "__main__":
    unittest.main()
