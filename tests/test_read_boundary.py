import builtins
import contextlib
import datetime
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import memory_config as cfg
import memory_indexer as idx
import memory_mcp as reader

ROOT = Path(__file__).resolve().parents[1]


class Boundary(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=ROOT / ".build-temp")
        self.base = Path(self.temporary.name)
        self.corpus = self.base / "corpus"
        self.corpus.mkdir()
        self.good = self.corpus / "good.md"
        self.good.write_text("# Example\nAllowed text.", encoding="utf-8")
        self.policy = self.base / "exclude.txt"
        self.policy.write_text("excluded/\n*.key\n", encoding="utf-8")
        self.patches = contextlib.ExitStack()
        for module in (idx, reader):
            self.patches.enter_context(patch.multiple(module, CORPUS=str(self.corpus),
                                                      CANON="", EXCLUDE_FILE=str(self.policy)))

    def tearDown(self):
        self.patches.close()
        self.temporary.cleanup()

    def test_disabled_second_root_does_not_fall_back_to_current_directory(self):
        (self.corpus / "canon").mkdir()
        (self.corpus / "canon" / "trap.md").write_text("# Never read", encoding="utf-8")
        with patch("os.getcwd", return_value=str(self.corpus)):
            self.assertIsNone(reader.document_path("canon/trap.md"))
            self.assertIsNone(idx.document_path("canon/trap.md"))
        self.assertEqual([row[0] for row in idx.find_docs()], ["good.md"])

    def test_configured_unavailable_root_blocks_scan_and_purge(self):
        with patch.object(idx, "CANON", str(self.base / "unavailable")):
            with self.assertRaisesRegex(RuntimeError, "root unavailable"):
                idx.find_docs()
            with self.assertRaisesRegex(RuntimeError, "root unavailable"):
                idx.purge_missing([])

    def test_traversal_alias_and_non_document_paths_are_rejected(self):
        for rel in ("../good.md", "./good.md", "/good.md", "x//good.md",
                    "C:/good.md", "x\\good.md", ".hidden.md", "good.txt", "good.md\0"):
            for module in (idx, reader):
                with self.subTest(rel=rel, module=module.__name__):
                    self.assertIsNone(module.document_path(rel))

    def test_realpath_alias_is_rejected(self):
        original = os.path.realpath
        target = str(self.good)
        def aliased(path, *args, **kwargs):
            if os.path.normcase(str(path)) == os.path.normcase(target):
                return str(self.base / "outside.md")
            return original(path, *args, **kwargs)
        with patch("os.path.realpath", side_effect=aliased):
            self.assertIsNone(reader.document_path("good.md"))
            self.assertIsNone(idx.document_path("good.md"))

    def test_exclusion_applies_in_both_roots(self):
        other = self.base / "other"
        for base in (self.corpus, other):
            (base / "excluded").mkdir(parents=True)
            (base / "excluded" / "note.md").write_text("# Excluded", encoding="utf-8")
        with patch.object(reader, "CANON", str(other)), patch.object(idx, "CANON", str(other)):
            for module in (reader, idx):
                self.assertIsNone(module.document_path("excluded/note.md"))
                self.assertIsNone(module.document_path("canon/excluded/note.md"))
            self.assertEqual([row[0] for row in idx.find_docs()], ["good.md"])

    # No list of folders to leave out, no run: each of these used to mean "leave nothing out".

    def bad_lists(self):
        """The four ways the list can be wrong, with what the message has to say."""
        self.policy.unlink()
        yield "isn't there"
        self.policy.mkdir()
        yield "can't be read"
        self.policy.rmdir()
        self.policy.write_bytes(b"\xff\xfe excluded")
        yield "not text"
        self.policy.write_text("# only a note\n\n", encoding="utf-8")
        yield "is empty"

    def test_indexer_refuses_before_it_reads_or_changes_anything(self):
        marker = self.base / "run.json"
        ready = patch.multiple(idx, OLLAMA_URL="http://model", EMBED_MODEL="model", RUN_MARKER=str(marker))
        for problem in self.bad_lists():
            with self.subTest(problem), ready, patch("sys.argv", ["memory_indexer.py"]), \
                    patch.object(idx, "psql") as query, patch.object(idx, "embed") as embed:
                for step in (idx.main, idx.find_docs, lambda: idx.purge_missing([])):
                    with self.assertRaisesRegex(cfg.ConfigurationError, problem):
                        step()
                query.assert_not_called()
                embed.assert_not_called()
                self.assertFalse(marker.exists())

    def test_server_refuses_to_start(self):
        for problem in self.bad_lists():
            for asked in ([], ["--stdio"]):
                with self.subTest(problem, asked=asked), patch("sys.argv", ["memory_mcp.py"] + asked), \
                        patch.object(reader.mcp, "run") as serve:
                    with self.assertRaisesRegex(cfg.ConfigurationError, problem):
                        reader.main()
                    serve.assert_not_called()

    def test_server_starts_the_way_it_is_asked(self):
        for asked, transport in (([], "streamable-http"), (["--stdio"], "stdio")):
            with self.subTest(transport), patch("sys.argv", ["memory_mcp.py"] + asked), \
                    patch.object(reader.mcp, "run") as serve:
                reader.main()
                self.assertEqual(serve.call_args.kwargs["transport"], transport)

    def test_every_server_tool_refuses_before_the_database(self):
        """The list can go missing while the server runs, so each tool checks too."""
        for problem in self.bad_lists():
            with self.subTest(problem), patch.object(reader, "_psql") as query, patch.object(reader, "_embed") as embed:
                for answer in (reader.memory_search("example"), reader.memory_read_doc("good.md"), reader.memory_stats()):
                    self.assertTrue(answer.startswith("Error: "), answer)
                    self.assertIn(problem, answer)
                query.assert_not_called()
                embed.assert_not_called()

    def test_refusal_is_one_plain_line(self):
        self.policy.unlink()
        with self.assertRaises(SystemExit) as stopped:
            cfg.run(idx.find_docs)
        self.assertEqual(str(stopped.exception), "Stopped. The list of folders to leave out isn't there. "
                         "MEMORY_EXCLUDE_FILE has to point to it. Nothing was read or changed.")

    def test_a_list_can_be_empty_only_on_purpose(self):
        self.policy.write_text("# every note may go in\nNOTHING\n", encoding="utf-8")
        for module in (idx, reader):
            self.assertFalse(module.is_excluded("excluded/note.md"))
        self.assertEqual([row[0] for row in idx.find_docs()], ["good.md"])
        self.policy.write_text("NOTHING\nexcluded/\n", encoding="utf-8")
        for module in (idx, reader):
            self.assertTrue(module.is_excluded("excluded/note.md"))

    def test_stats_do_not_name_a_note_that_is_left_out(self):
        rows = [[["2"]], [["9"]], [["good.md", "today"], ["excluded/old.md", "today"]]]
        with patch.object(reader, "_psql", side_effect=rows):
            answer = reader.memory_stats()
        self.assertIn("good.md", answer)
        self.assertNotIn("excluded/old.md", answer)

    def test_unindexed_document_is_not_opened(self):
        original_open = builtins.open
        with patch.object(reader, "_psql", return_value=[]):
            with patch("builtins.open", wraps=original_open) as opened:
                result = reader.memory_read_doc("good.md")
        self.assertIn("not an indexed document", result)
        self.assertFalse(any(str(call.args[0]) == str(self.good) for call in opened.call_args_list))

    def test_indexed_document_is_read_and_size_limit_is_preserved(self):
        with patch.object(reader, "_psql", return_value=[["1"]]):
            self.assertEqual(reader.memory_read_doc("good.md"), "# Example\nAllowed text.")
            self.good.write_text("x" * (reader.MAX_DOC_CHARS + 1), encoding="utf-8")
            result = reader.memory_read_doc("good.md")
        self.assertEqual(result[:reader.MAX_DOC_CHARS], "x" * reader.MAX_DOC_CHARS)
        self.assertTrue(result.endswith("[truncated at 60k chars]"))

    def test_purge_guard_refuses_large_disappearance(self):
        known = "path\n" + "\n".join("lost%d.md" % n for n in range(6)) + "\n"
        with patch.object(idx, "psql", return_value=known) as query:
            with contextlib.redirect_stdout(io.StringIO()) as output:
                idx.purge_missing([])
        self.assertIn("PURGE REFUSED", output.getvalue())
        self.assertEqual(query.call_count, 1)

    def test_small_purge_uses_existing_transaction_shape(self):
        with patch.object(idx, "psql", side_effect=["path\nlost.md\n", ""]) as query:
            with contextlib.redirect_stdout(io.StringIO()):
                idx.purge_missing([])
        self.assertEqual(query.call_count, 2)
        self.assertIn("BEGIN; DELETE FROM chunks", query.call_args.args[0])
        self.assertTrue(query.call_args.args[0].endswith("COMMIT;"))

    def test_fictional_sample_has_one_intentional_exclusion(self):
        with patch.multiple(idx, CORPUS=str(ROOT / "sample_corpus"), CANON="",
                            EXCLUDE_FILE=str(ROOT / "memory-exclude.txt")):
            paths = [row[0] for row in idx.find_docs()]
        self.assertEqual(len(list((ROOT / "sample_corpus").rglob("*.md"))), 5)
        self.assertEqual(len(paths), 4)
        self.assertNotIn("excluded/training-note.md", paths)

    def test_explicit_document_date_precedes_file_mtime(self):
        title, date, body = idx.doc_meta("---\nupdated: 2026-01-02\n---\n# Example\nBody", str(self.good))
        self.assertEqual((title, date), ("Example", "2026-01-02"))

    def test_keyword_fallback_returns_allowed_source_and_warning(self):
        row = ["good.md", "0", "0.1", "Example", "Section", "2026-01-02", "Allowed text."]
        with patch.object(reader, "_embed", side_effect=RuntimeError("offline")):
            with patch.object(reader, "_kw_rows", side_effect=[[], [row]]) as query:
                hits, warning = reader._retrieve("example current document", 6, wake=False)
        self.assertEqual(hits[0]["path"], "good.md")
        self.assertEqual(hits[0]["arms"], {"kw"})
        self.assertEqual(query.call_count, 2)
        self.assertIn(" OR ", query.call_args.args[0])
        self.assertIn("keyword-only", warning)
