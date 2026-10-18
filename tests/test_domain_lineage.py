"""Task 15.01: validated rewrite relations and lineage events.

Fixture mappings come from real Git rewrites: amend, rebase and an interactive
squash report their mappings through a plain post-rewrite hook, while split and
drop are explicit caller mappings, as Git reports neither. Validation covers
duplicate exact mappings, conflicting relations, cycles, object formats and
missing objects, and checks that no relation copies gate clearance.
"""

import ast
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.lineage import (Lineage, MappingSource, RewriteEvent, RewriteRelation,
                                       amend_event, decode_event, encode_event, record_rewrite,
                                       reuse_basis, verification)

REPO = "repo_" + "1" * 32
OTHER = "repo_" + "2" * 32


def sha1(n):
    return "sha1:" + format(n, "040x")


def event(request, operation, *relations, source=("caller", "test"), repository=REPO):
    return RewriteEvent(request, repository, operation, tuple(relations),
                        MappingSource(*source), 100)


def rel(originals, replacements=(), unknown=False):
    return RewriteRelation(tuple(originals), tuple(replacements), unknown)


class GitRewrites(unittest.TestCase):
    """Real rewrites; each mapping line is exactly what Git's post-rewrite reported."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="ledgislate lineage "))
        self.path = self.base / "repo"
        home = self.base / "home"
        home.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(home), "LC_ALL": "C",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "a",
                    "GIT_AUTHOR_EMAIL": "a@example.invalid", "GIT_COMMITTER_NAME": "a",
                    "GIT_COMMITTER_EMAIL": "a@example.invalid"}
        self.git("init", "--quiet", "-b", "main", str(self.path), cwd=self.base)
        self.mapping = self.base / "post-rewrite input"
        hook = self.path / ".git" / "hooks" / "post-rewrite"
        hook.write_text(f"#!/bin/sh\necho \"# $1\" >> {shlex.quote(str(self.mapping))}\n"
                        f"cat >> {shlex.quote(str(self.mapping))}\n")
        hook.chmod(0o755)
        self.commit("base")

    def tearDown(self):
        subprocess.run(["rm", "-rf", str(self.base)], check=False)

    def git(self, *args, cwd=None, env=None):
        return subprocess.run(["git", *args], cwd=cwd or self.path, check=True, text=True,
                              capture_output=True, env={**self.env, **(env or {})}
                              ).stdout.strip()

    def commit(self, name):
        (self.path / f"{name}.txt").write_text(name + "\n")
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", name)
        return "sha1:" + self.git("rev-parse", "HEAD")

    def reported(self):
        """Git's post-rewrite lines as (command, old, new), then cleared."""
        rows, command = [], None
        for line in self.mapping.read_text().splitlines():
            if line.startswith("# "):
                command = line[2:]
            else:
                old, new = line.split()[:2]
                rows.append((command, "sha1:" + old, "sha1:" + new))
        self.mapping.unlink()
        return rows

    def present(self, object_id):
        return subprocess.run(["git", "cat-file", "-e", object_id.split(":", 1)[1]],
                              cwd=self.path, env=self.env).returncode == 0

    def test_amend_from_git_is_a_verified_one_to_one_relation(self):
        old = self.commit("first")
        self.git("commit", "--quiet", "--amend", "-m", "first, reworded")
        [(command, mapped_old, new)] = self.reported()
        self.assertEqual((command, mapped_old, new),
                         ("amend", old, "sha1:" + self.git("rev-parse", "HEAD")))
        amended = event("amend-1", "amend", rel([old], [new]), source=("post-rewrite", "hook-1"))
        lineage = record_rewrite(Lineage(), amended)
        [(_, relation)] = lineage.relations(REPO)
        self.assertEqual((relation.shape, amended.status, verification(relation, self.present)),
                         ("one_to_one", "observed", "verified"))
        basis = reuse_basis(lineage, REPO, new)
        self.assertEqual((basis["originals"], basis["clearance_copied"], basis["requires"]),
                         ([old], False, ["input_projection_comparison"]))

    def test_verified_amend_action_becomes_an_observed_event(self):
        old, new = sha1(1), sha1(2)
        rewrite = {"operation": "amend", "old": old, "new": new, "source": "verified_action",
                   "action": "act-1", "qualified": True}
        made = amend_event(rewrite, REPO, "amend-action", 5)
        self.assertEqual((made.operation, made.source.kind, made.status,
                          made.relations[0].edges()),
                         ("amend", "verified_action", "observed", ((old, new),)))
        with self.assertRaises(InvalidRequest):
            amend_event(None, REPO, "none", 5)

    def test_rebase_maps_each_commit_and_keeps_its_original(self):
        self.git("checkout", "--quiet", "-b", "topic")
        first, second = self.commit("one"), self.commit("two")
        self.git("checkout", "--quiet", "main")
        self.commit("main moved")
        self.git("checkout", "--quiet", "topic")
        self.git("rebase", "--quiet", "main")
        rows = self.reported()
        self.assertEqual([(c, o) for c, o, _ in rows], [("rebase", first), ("rebase", second)])
        rebased = event("rebase-1", "rebase", *[rel([o], [n]) for _, o, n in rows],
                        source=("post-rewrite", "hook-2"))
        lineage = record_rewrite(Lineage(), rebased)
        self.assertEqual([r.shape for _, r in lineage.relations()], ["one_to_one"] * 2)
        self.assertEqual(reuse_basis(lineage, REPO, rows[1][2])["originals"], [second])
        self.assertTrue(all(verification(r, self.present) == "verified"
                            for _, r in lineage.relations()))

    def test_interactive_squash_keeps_every_original_and_needs_explicit_coverage(self):
        self.git("checkout", "--quiet", "-b", "topic")
        first, second, third = (self.commit(n) for n in ("one", "two", "three"))
        editor = "sed -i.bak -e '2,3s/^pick/fixup/'"
        self.git("rebase", "--quiet", "-i", "main", env={"GIT_SEQUENCE_EDITOR": editor,
                                                          "GIT_EDITOR": "true"})
        rows = self.reported()
        new = "sha1:" + self.git("rev-parse", "HEAD")
        # Git reports each internal fixup amend, then one rebase line per original.
        amends = [(o, n) for c, o, n in rows if c == "amend"]
        summary = [(o, n) for c, o, n in rows if c == "rebase"]
        self.assertEqual(sorted(o for o, _ in summary), sorted([first, second, third]))
        self.assertEqual({n for _, n in summary}, {new})
        self.assertEqual((amends[0][0], amends[-1][1]), (first, new))
        with self.assertRaises(Conflict):  # As separate pairs a squash is ambiguous.
            event("squash-pairs", "rebase", *[rel([o], [n]) for o, n in summary])
        lineage = Lineage()
        for index, (old, replacement) in enumerate(amends):
            lineage = record_rewrite(lineage, event(f"amend-{index}", "amend",
                                                    rel([old], [replacement]),
                                                    source=("post-rewrite", f"hook-a{index}")))
        squashed = event("squash-1", "rebase", rel([o for o, _ in summary], [new]),
                         source=("post-rewrite", "hook-3"))
        # The summary agrees with the recorded intermediate amends.
        lineage = record_rewrite(lineage, squashed)
        basis = reuse_basis(lineage, REPO, new)
        self.assertTrue({first, second, third} <= set(basis["originals"]))
        self.assertEqual((basis["requires"], basis["clearance_copied"]),
                         (["input_projection_comparison", "explicit_coverage"], False))
        self.assertIn("many_to_one", basis["shapes"])
        # Alone, in a fresh lineage, the summary is a plain squash.
        alone = reuse_basis(record_rewrite(Lineage(), squashed), REPO, new)
        self.assertEqual((sorted(alone["originals"]), alone["shapes"]),
                         (sorted([first, second, third]), ["many_to_one"]))

    def test_explicit_split_and_drop_are_caller_mappings(self):
        whole = self.commit("whole")
        self.git("reset", "--quiet", "--hard", "HEAD~1")
        part_a, part_b = self.commit("part a"), self.commit("part b")
        dropped = sha1(99)  # A commit that no longer exists anywhere.
        split = event("split-1", "split", rel([whole], [part_a, part_b]),
                      source=("mapping-import", "split.json", "sha256:" + "a" * 64))
        drop = event("drop-1", "drop", rel([dropped]))
        lineage = record_rewrite(record_rewrite(Lineage(), split), drop)
        shapes = [r.shape for _, r in lineage.relations()]
        self.assertEqual(shapes, ["one_to_many", "dropped"])
        self.assertEqual(split.status, "claimed")
        for part in (part_a, part_b):  # Each part descends from the whole, once.
            basis = reuse_basis(lineage, REPO, part)
            self.assertEqual((basis["originals"], basis["requires"]),
                             ([whole], ["input_projection_comparison", "explicit_coverage"]))
        # The dropped commit is missing: the claim stays, verification is unknown.
        relations = dict((e.request, r) for e, r in lineage.relations())
        self.assertEqual(verification(relations["split-1"], self.present), "verified")
        self.assertEqual(verification(relations["drop-1"], self.present), "unknown")


class Validation(unittest.TestCase):
    def test_duplicate_exact_mappings_collapse_and_repeat_idempotently(self):
        one = rel([sha1(1)], [sha1(2)])
        doubled = event("dup", "rebase", one, one)
        self.assertEqual(doubled.relations, (one,))
        lineage = record_rewrite(Lineage(), doubled)
        self.assertIs(record_rewrite(lineage, doubled), lineage)  # Exact repeat.
        again = record_rewrite(lineage, event("dup-later", "rebase", one))
        self.assertEqual(len(again.events), 2)  # A second witness of the same relation.
        with self.assertRaises(Conflict):  # Same request, other content.
            record_rewrite(lineage, event("dup", "rebase", rel([sha1(1)], [sha1(3)])))

    def test_conflicting_relations_are_refused_within_and_across_events(self):
        with self.assertRaises(Conflict):
            event("x", "rebase", rel([sha1(1)], [sha1(2)]), rel([sha1(1)], [sha1(3)]))
        with self.assertRaises(Conflict):
            event("x", "rebase", rel([sha1(1)], [sha1(2)]), rel([sha1(1)]))  # Mapped, dropped.
        lineage = record_rewrite(Lineage(), event("a", "amend", rel([sha1(1)], [sha1(2)])))
        for conflicting in (event("b", "amend", rel([sha1(1)], [sha1(3)])),
                            event("c", "drop", rel([sha1(1)])),
                            event("e", "unknown", rel([sha1(1)], unknown=True))):
            with self.assertRaises(Conflict):
                record_rewrite(lineage, conflicting)
        # A later mapping of the same original agrees only along recorded lineage.
        chained = record_rewrite(lineage, event("g", "amend", rel([sha1(2)], [sha1(3)])))
        record_rewrite(chained, event("h", "rebase", rel([sha1(1)], [sha1(3)])))
        # Another repository has its own lineage.
        record_rewrite(lineage, event("f", "amend", rel([sha1(1)], [sha1(3)]), repository=OTHER))

    def test_an_unknown_relation_may_later_be_resolved_definitely(self):
        lineage = record_rewrite(Lineage(), event("u", "unknown", rel([sha1(1)], unknown=True)))
        [(_, unknown)] = lineage.relations()
        self.assertEqual((unknown.shape, verification(unknown, lambda o: True)),
                         ("unknown", "unknown"))
        resolved = record_rewrite(lineage, event("r", "rebase", rel([sha1(1)], [sha1(2)])))
        self.assertEqual([r.shape for _, r in resolved.relations()], ["unknown", "one_to_one"])

    def test_cycles_and_self_mappings_are_refused(self):
        with self.assertRaises(InvalidRequest):
            rel([sha1(1)], [sha1(1)])
        with self.assertRaises(Conflict):
            event("c", "rebase", rel([sha1(1)], [sha1(2)]), rel([sha1(2)], [sha1(1)]))
        lineage = record_rewrite(Lineage(), event("a", "rebase", rel([sha1(1)], [sha1(2)]),
                                                  rel([sha1(2)], [sha1(3)])))
        with self.assertRaises(Conflict):
            record_rewrite(lineage, event("b", "rebase", rel([sha1(3)], [sha1(1)])))

    def test_ambiguous_object_formats_are_refused(self):
        sha256 = "sha256:" + "b" * 64
        for bad in ("1" * 40, "sha1:" + "1" * 39, "md5:" + "1" * 32, "sha1:" + "G" * 40,
                    "sha256:" + "b" * 40):
            with self.assertRaises(InvalidRequest):
                rel([bad], [sha1(2)])
        with self.assertRaises(InvalidRequest):
            event("mixed", "amend", rel([sha1(1)], [sha256]))
        lineage = record_rewrite(Lineage(), event("a", "amend", rel([sha1(1)], [sha1(2)])))
        with self.assertRaises(InvalidRequest):  # One repository, one object format.
            record_rewrite(lineage, event("b", "amend", rel(["sha256:" + "c" * 64], [sha256])))
        record_rewrite(lineage, event("c", "amend", rel(["sha256:" + "c" * 64], [sha256]),
                                      repository=OTHER))

    def test_operation_shapes_and_ambiguous_many_to_many(self):
        with self.assertRaises(InvalidRequest):
            event("a", "amend", rel([sha1(1), sha1(2)], [sha1(3)]))
        with self.assertRaises(InvalidRequest):
            event("s", "split", rel([sha1(1)], [sha1(2)]))
        with self.assertRaises(InvalidRequest):
            rel([sha1(1), sha1(2)], [sha1(3), sha1(4)])
        with self.assertRaises(InvalidRequest):
            rel([sha1(1)], [sha1(2)], unknown=True)
        with self.assertRaises(InvalidRequest):
            RewriteEvent("x", "not-a-repo", "amend", (rel([sha1(1)], [sha1(2)]),),
                         MappingSource("caller", "t"), 1)
        with self.assertRaises(InvalidRequest):
            MappingSource("guess", "t")

    def test_missing_objects_keep_lineage_but_verification_is_unknown(self):
        squash = rel([sha1(1), sha1(2)], [sha1(3)])
        lineage = record_rewrite(Lineage(), event("s", "squash", squash))
        present = {sha1(1), sha1(3)}.__contains__
        self.assertEqual(verification(squash, present), "unknown")
        self.assertEqual(sorted(reuse_basis(lineage, REPO, sha1(3))["originals"]),
                         [sha1(1), sha1(2)])
        self.assertEqual(verification(squash, lambda o: True), "verified")

    def test_transitive_lineage_and_round_trip_encoding(self):
        amend = event("a", "amend", rel([sha1(1)], [sha1(2)]), source=("post-rewrite", "h"))
        split = event("b", "split", rel([sha1(2)], [sha1(3), sha1(4)]))
        lineage = record_rewrite(record_rewrite(Lineage(), amend), split)
        basis = reuse_basis(lineage, REPO, sha1(4))
        self.assertEqual((basis["originals"], basis["shapes"], basis["sources"]),
                         ([sha1(2), sha1(1)], ["one_to_many", "one_to_one"],
                          ["caller", "post-rewrite"]))
        for item in (amend, split):
            self.assertEqual(decode_event(encode_event(item)), item)
        broken = encode_event(amend) | {"extra": 1}
        with self.assertRaises(InvalidRequest):
            decode_event(broken)
        with self.assertRaises(InvalidRequest):
            decode_event(encode_event(amend) | {"schema": 2})

    def test_lineage_never_touches_cases_or_gate_selections(self):
        import ledgislate.domain.lineage as lineage  # The runtime under test.
        tree = ast.parse(Path(lineage.__file__).read_text())
        imported = {node.module for node in ast.walk(tree)
                    if isinstance(node, ast.ImportFrom) and node.module}
        # Pure relations: no case book, result or readiness module is reachable.
        self.assertEqual(imported - {"__future__", "dataclasses", "errors"}, set())


if __name__ == "__main__":
    unittest.main()
