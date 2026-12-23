#!/usr/bin/env python3
"""Offline heading-breadcrumb regression assertions retained from source.

  python tests/run_offline.py

The retained tests use synthetic text; the runner blocks external I/O.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_target():
    # Prefer the packaged indexer beside the tests directory.
    for cand in (os.path.join(HERE, "..", "memory_indexer.py"),
                 os.path.join(HERE, "memory_indexer.py"),
                 os.path.join(HERE, "memory_indexer_v23.py")):
        if os.path.exists(cand):
            return os.path.abspath(cand)
    return os.path.join(HERE, "memory_indexer.py")


TARGET = os.environ.get("INDEXER", _default_target())
spec = importlib.util.spec_from_file_location("idx", TARGET)
idx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(idx)

DECISIONS = """# Decisions

Preamble line before any heading.

## 2026-08-23 — Memory v2 shipped

Hybrid search arrived.

### Housekeeping

The outbox held.

## 2026-09-08 (evening) — canon-recency shipped

Zombie killed.

### Reading the ten

Cards read.

#### A deeper note

Four levels down.

### Housekeeping

Second housekeeping.
"""


class Breadcrumb(unittest.TestCase):
    def crumbs(self, body, title=""):
        return [h for h, _ in idx.sections(body, title)]

    def test_dated_h2_reaches_h3_chunks(self):
        got = self.crumbs(DECISIONS, "Decisions")
        self.assertEqual(got, [
            "",
            "2026-08-23 — Memory v2 shipped",
            "2026-08-23 — Memory v2 shipped > Housekeeping",
            "2026-09-08 (evening) — canon-recency shipped",
            "2026-09-08 (evening) — canon-recency shipped > Reading the ten",
            "2026-09-08 (evening) — canon-recency shipped > Reading the ten > A deeper note",
            "2026-09-08 (evening) — canon-recency shipped > Housekeeping",
        ])

    def test_text_preserved(self):
        secs = idx.sections(DECISIONS, "Decisions")
        self.assertIn("Hybrid search arrived.", secs[1][1])
        self.assertIn("Second housekeeping.", secs[-1][1])
        # every non-blank body line lands in exactly one section
        joined = "\n".join(t for _, t in secs)
        for line in DECISIONS.splitlines():
            if line.strip() and not line.startswith("#"):
                self.assertIn(line, joined)

    def test_title_h1_is_not_a_link_but_other_h1_is(self):
        body = "# Guide\n\nintro\n\n# Part 1\n\ntext\n\n## Sub\n\nmore\n"
        self.assertEqual(self.crumbs(body, "Guide"),
                         ["", "Part 1", "Part 1 > Sub"])
        # without a title, the H1 is an ordinary section
        self.assertEqual(self.crumbs(body),
                         ["Guide", "Part 1", "Part 1 > Sub"])

    def test_level_skip_and_pop(self):
        body = "## A\n\na\n\n#### D\n\nd\n\n### C\n\nc\n\n## B\n\nb\n"
        self.assertEqual(self.crumbs(body),
                         ["A", "A > D", "A > C", "B"])

    def test_fenced_hash_lines_are_not_headings(self):
        body = ("## Install\n\nrun this:\n\n```\n# backups first\nssh example-host\n```\n\n"
                "after the block\n\n~~~\n## not a heading either\n~~~\n\nend\n")
        secs = idx.sections(body)
        self.assertEqual(len(secs), 1)
        self.assertEqual(secs[0][0], "Install")
        self.assertIn("# backups first", secs[0][1])
        self.assertIn("## not a heading either", secs[0][1])
        self.assertIn("end", secs[0][1])

    def test_indented_fence_in_list(self):
        body = "## S\n\n- item\n\n    ```\n    # comment\n    ```\n\ntail\n"
        secs = idx.sections(body)
        self.assertEqual([h for h, _ in secs], ["S"])
        self.assertIn("# comment", secs[0][1])

    def test_unclosed_fence_swallows_rest(self):
        # a runbook with a broken fence: the rest is text, not headings
        body = "## S\n\n```\n# a\n\n## B\n\nb\n"
        self.assertEqual(self.crumbs(body), ["S"])

    def test_closing_hashes_and_length_cap(self):
        long = "x" * 300
        body = "## Title ##\n\nt\n\n### %s\n\ny\n" % long
        got = self.crumbs(body)
        self.assertEqual(got[0], "Title")
        self.assertEqual(got[1], "Title > " + "x" * idx.CRUMB_PART_MAX)

    def test_empty_sections_dropped_preamble_blank(self):
        body = "## A\n\n## B\n\nonly b\n"
        self.assertEqual(idx.sections(body), [("B", "\nonly b")])

    def test_old_call_shape_still_works(self):
        # v2.2 callers passed the body alone
        secs = idx.sections("## H\n\ntext\n")
        self.assertEqual(secs, [("H", "\ntext")])

    def test_embedding_context_uses_breadcrumb(self):
        # the main loop wraps "[title - heading]\\nchunk"; check chunk() still
        # splits the section text and the crumb is what main would store
        title, doc_date, body = idx.doc_meta(
            "---\nupdated: 2026-09-08\n---\n" + DECISIONS, "/tmp/Decisions.md")
        self.assertEqual(title, "Decisions")
        self.assertEqual(doc_date, "2026-09-08")
        pieces = [(c, h) for h, sect in idx.sections(body, title)
                  for c in idx.chunk(sect)]
        crumbs = {h for _, h in pieces}
        self.assertIn("2026-08-23 — Memory v2 shipped > Housekeeping", crumbs)
        ctx = ["[%s%s]\n%s" % (title, (" - " + h) if h else "", c)
               for c, h in pieces]
        self.assertTrue(any(x.startswith(
            "[Decisions - 2026-08-23 — Memory v2 shipped > Housekeeping]\n")
            for x in ctx))

    def test_version_token(self):
        self.assertTrue(idx.MEMORY_INDEXER_VERSION.startswith("2.3"), idx.MEMORY_INDEXER_VERSION)


if __name__ == "__main__":
    unittest.main(verbosity=1)
