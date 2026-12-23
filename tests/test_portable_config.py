import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import memory_config as cfg
import memory_indexer as idx
import memory_mcp as reader
import ask

ROOT = Path(__file__).resolve().parents[1]


class Configuration(unittest.TestCase):
    def test_import_and_pure_helpers_need_no_settings(self):
        self.assertEqual(idx.sq("a'b"), "'a''b'")
        self.assertEqual(idx.DIM, 4096)

    def test_missing_embed_settings_fail_before_external_io(self):
        with patch.object(idx, "OLLAMA_URL", ""), self.assertRaisesRegex(cfg.ConfigurationError, "OLLAMA_URL"):
            idx.embed(["example"])
        with patch.object(ask, "OLLAMA_URL", ""), self.assertRaisesRegex(cfg.ConfigurationError, "OLLAMA_URL"):
            ask.ollama("/api/embed", {"model": "example"})

    def test_command_is_json_arguments_without_shell_interpretation(self):
        with patch.dict(os.environ, {"MEMORY_PSQL_CMD": '["psql","a path with spaces","$(literal)"]'}):
            args = cfg.psql_command("memory_ro", csv=True)
        self.assertEqual(args[:3], ["psql", "a path with spaces", "$(literal)"])
        self.assertIn("--csv", args)

    def test_malformed_commands_are_refused(self):
        for raw in ('"psql -d memory"', "[]", "[1]", '[""]', "not json"):
            with self.subTest(raw=raw), patch.dict(os.environ, {"MEMORY_PSQL_CMD": raw}):
                with self.assertRaises(cfg.ConfigurationError):
                    cfg.psql_command("memory_ro")

    def test_database_roles_and_absolute_compose_path(self):
        with patch.dict(os.environ, {}, clear=True):
            read = cfg.psql_command(reader.PSQL_DEFAULT_USER)
            write = cfg.psql_command(idx.PSQL_DEFAULT_USER)
        self.assertEqual(read[read.index("-U") + 1], "memory_ro")
        self.assertEqual(write[write.index("-U") + 1], "memory")
        self.assertTrue(os.path.isabs(read[read.index("-f") + 1]))

    def test_bind_accepts_loopback_and_refuses_wildcard(self):
        for host in ("127.0.0.1", "::1", "localhost"):
            cfg.require_loopback(host)
        for host in ("0.0.0.0", "::", "example.com"):
            with self.subTest(host=host), self.assertRaises(cfg.ConfigurationError):
                cfg.require_loopback(host)

    def test_no_empty_or_universal_public_host_allowance(self):
        self.assertNotIn("", reader.TRANSPORT_SECURITY.allowed_hosts)
        self.assertNotIn("*", reader.TRANSPORT_SECURITY.allowed_hosts)
        self.assertNotIn("https://", reader.TRANSPORT_SECURITY.allowed_origins)
        self.assertTrue(reader.TRANSPORT_SECURITY.enable_dns_rebinding_protection)

    def test_unconfigured_wake_never_launches_a_process(self):
        with patch.object(reader, "_embed_once", side_effect=RuntimeError("offline")) as embed:
            with self.assertRaises(RuntimeError):
                reader._embed("example", wake=True)
        self.assertEqual(embed.call_count, 1)

    def test_wake_false_never_evaluates_or_runs_hook(self):
        with patch.object(reader, "_embed_once", side_effect=RuntimeError("offline")):
            with patch.dict(os.environ, {"MEMORY_WAKE_CMD": "invalid hook"}):
                with self.assertRaisesRegex(RuntimeError, "offline"):
                    reader._embed("example", wake=False)

    def test_network_and_process_guards_are_active(self):
        import socket
        import subprocess
        import urllib.request
        for operation in (lambda: socket.create_connection(("127.0.0.1", 9)),
                          lambda: subprocess.run(["never-launch"]),
                          lambda: urllib.request.urlopen("http://127.0.0.1:9")):
            with self.assertRaisesRegex(AssertionError, "External I/O"):
                operation()

    def test_proxy_host_rejects_wildcards_and_url_syntax(self):
        self.assertEqual(cfg.optional_public_host(""), "")
        self.assertEqual(cfg.optional_public_host("memory.example.com"), "memory.example.com")
        for value in ("*", "*.example.com", "https://example.com", "example.com:80",
                      "example.com/path", "bad..example", "-bad.example", "bad example"):
            with self.subTest(value=value), self.assertRaises(cfg.ConfigurationError):
                cfg.optional_public_host(value)
