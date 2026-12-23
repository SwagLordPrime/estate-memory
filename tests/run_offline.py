"""Run isolated logic tests. --sdk additionally requires the real MCP v2 SDK.

The default mode uses an explicit decorator/settings test double; it cannot
establish real SDK compatibility. Both modes block network and child processes
before importing project code. No database, model or running server is used.
"""
import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
import types
import unittest
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))


def blocked(*args, **kwargs):
    raise AssertionError("External I/O is forbidden in offline checks")


def audit(event, args):
    if event.startswith("socket.") or event in {
        "subprocess.Popen", "os.system", "os.posix_spawn", "os.posix_spawnp",
        "os.spawn", "os.exec",
    }:
        blocked()


def install_test_double():
    # Only supports module construction and decorators. No protocol implementation.
    sdk = types.ModuleType("mcp")
    server = types.ModuleType("mcp.server")
    security = types.ModuleType("mcp.server.transport_security")

    class ServerDouble:
        def __init__(self, *args, **kwargs):
            pass

        def tool(self):
            return lambda function: function

        def run(self, **kwargs):
            blocked()

    class SettingsDouble:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    server.MCPServer = ServerDouble
    security.TransportSecuritySettings = SettingsDouble
    sys.modules.update({"mcp": sdk, "mcp.server": server,
                        "mcp.server.transport_security": security})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", action="store_true")
    args = parser.parse_args()
    for key in list(os.environ):
        if key.startswith("MEMORY_") or key in {"OLLAMA_URL", "EMBED_MODEL", "INDEXER"}:
            del os.environ[key]
    # Use no host configuration and keep synthetic temporary files in the repo.
    (ROOT / ".build-temp").mkdir(exist_ok=True)
    os.environ["TMP"] = os.environ["TEMP"] = str(ROOT / ".build-temp")
    sys.dont_write_bytecode = True
    sys.addaudithook(audit)
    class BlockedPopen(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            blocked()

    subprocess.Popen = BlockedPopen
    subprocess.run = blocked
    urllib.request.urlopen = blocked
    socket.create_connection = blocked
    if args.sdk:
        import importlib.metadata
        version = importlib.metadata.version("mcp")
        if version != "2.2.0":
            raise RuntimeError("SDK check requires the pinned mcp 2.2.0; found " + version)
        from mcp.server import MCPServer
        from mcp.server.transport_security import TransportSecuritySettings
        print("REAL SDK import: mcp " + version)
    else:
        install_test_double()
        print("LOGIC ONLY: MCP decorator/settings double; SDK compatibility unverified")
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
