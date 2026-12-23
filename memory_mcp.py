#!/usr/bin/env python3
"""Estate Memory MCP reader: hybrid search, source documents and freshness.

Uses MCP Python SDK v2. The direct launcher serves Streamable HTTP on
loopback with DNS-rebinding protection. An optional explicit host can be
allowed for a separately secured reverse proxy. No write tools are exposed.

Source v2.1 added indexed-document reads, OR keyword fallback and degraded
keyword-only search when embeddings are unavailable. A configured wake
command may run once after an embedding failure when wake=True.
v2.3 (2026-12-22): no start and no answer without the list of folders to leave
out. A missing list used to mean that every indexed document could be read.
--stdio serves a desktop app that starts the server itself.
"""
import csv
import datetime
import io
import json
import math
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

MEMORY_MCP_VERSION = "2.3-list-required-2026-12-22"   # source revision

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from memory_config import (configured_command, is_left_out, left_out, optional_public_host,
                           psql_command, require_loopback, require_setting, run)

OLLAMA_URL = os.environ.get("OLLAMA_URL", "")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "")
CORPUS = os.environ.get("MEMORY_CORPUS", "")
CANON = os.environ.get("MEMORY_CANON", "")
EXCLUDE_FILE = os.environ.get("MEMORY_EXCLUDE_FILE", "")
BIND_HOST = os.environ.get("MEMORY_MCP_HOST", "127.0.0.1")
BIND_PORT = int(os.environ.get("MEMORY_MCP_PORT", "8765"))
# Keep explicit host/origin checks when placing a secured proxy in front.
PUBLIC_HOST = optional_public_host(os.environ.get("MEMORY_MCP_PUBLIC_HOST", ""))
TRANSPORT_SECURITY = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=["127.0.0.1:*", "localhost:*", "[::1]:*"]
                  + ([PUBLIC_HOST, PUBLIC_HOST + ":*"] if PUBLIC_HOST else []),
    allowed_origins=["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]
                    + (["https://" + PUBLIC_HOST] if PUBLIC_HOST else []),
)
MAX_DOC_CHARS = 60000

POOL = 20
RRF_K = 60
REC_WEIGHT = 0.008
REC_TAU = 45.0

# The reader defaults to the restricted database role.
PSQL_DEFAULT_USER = "memory_ro"

SELECT = ("SELECT c.path, c.n, %s, c.doc_title, c.heading, "
          "coalesce(d.doc_date::text,''), c.content "
          "FROM chunks c JOIN docs d ON d.path = c.path")

mcp = MCPServer(
    "estate_memory",
    instructions=(
        "Semantic and keyword search over the configured Markdown collection, "
        "with recency weighting. Read-only tools. memory_search finds passages, "
        "memory_read_doc reads an indexed source, and memory_stats checks freshness. "
        "An optional operator-configured wake command may run on embedding failure; "
        "wake=False forbids that action. Unavailable embeddings allow keyword fallback."
    ),
)



def is_excluded(rel):
    return is_left_out(rel, left_out(EXCLUDE_FILE))


def document_path(rel):
    """Canonical markdown identity only; no path or symlink aliases."""
    parts = rel.split("/")
    if ("\\" in rel or ":" in rel or "\0" in rel
            or any(p in ("", ".", "..") or p.startswith(".") for p in parts)
            or not rel.lower().endswith(".md") or is_excluded(rel)):
        return None
    if parts[0] == "canon" and not CANON:
        return None
    base = os.path.realpath(CANON if parts[0] == "canon" else
                            require_setting(CORPUS, "MEMORY_CORPUS"))
    full = os.path.abspath(os.path.join(base, *(parts[1:] if parts[0] == "canon" else parts)))
    if os.path.normcase(os.path.realpath(full)) != os.path.normcase(full):
        return None
    return full if os.path.isfile(full) else None

def _sq(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _psql(sql: str) -> list[list[str]]:
    p = subprocess.run(psql_command(PSQL_DEFAULT_USER, csv=True),
                       input=sql.encode(), capture_output=True,
                       timeout=60)
    if p.returncode != 0:
        raise RuntimeError("database error: "
                           + p.stderr.decode(errors="replace").strip())
    rows = list(csv.reader(io.StringIO(p.stdout.decode(errors="replace"))))
    return rows[1:] if rows else []


def _embed(text: str, wake: bool = True) -> list[float]:
    """Embed via the configured service; optionally invoke a wake hook and retry."""
    try:
        return _embed_once(text)
    except RuntimeError:
        if not wake:
            raise
        wake_cmd = configured_command("MEMORY_WAKE_CMD", [])
        if not wake_cmd:
            raise
        try:
            subprocess.run(wake_cmd, capture_output=True, timeout=130)
        except Exception:
            pass
        return _embed_once(text)


def _embed_once(text: str) -> list[float]:
    require_setting(OLLAMA_URL, "OLLAMA_URL")
    require_setting(EMBED_MODEL, "EMBED_MODEL")
    req = urllib.request.Request(
        OLLAMA_URL + "/api/embed",
        data=json.dumps({"model": EMBED_MODEL, "input": [text]}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.load(r)["embeddings"][0]
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(
            f"cannot reach the embedder at {OLLAMA_URL} ({e}). "
            "Check the configured embedding service and network."
        ) from e


def _or_query(text: str) -> str:
    """websearch_to_tsquery ANDs plain words, so a long question matches
    nothing. OR-join the salient terms instead (the canonizer's lesson)."""
    words = re.findall(r"[A-Za-z0-9./$-]{4,}", text)[:24]
    return " OR ".join(dict.fromkeys(words)) if words else text


def _kw_rows(tsquery_text: str):
    q = "websearch_to_tsquery('english', " + _sq(tsquery_text) + ")"
    return _psql(SELECT % ("round(ts_rank(c.fts, " + q + ")::numeric, 4)")
                 + " WHERE c.fts @@ " + q
                 + " ORDER BY 3 DESC, d.doc_date DESC NULLS LAST, c.path, c.n"
                 + " LIMIT %d;" % POOL)


def _retrieve(question: str, k: int, wake: bool = True):
    """Returns (hits, warning). warning is '' or a note about degraded
    retrieval (embedder unreachable -> keyword-only)."""
    warning = ""
    try:
        vec = _embed(question, wake=wake)
    except RuntimeError as e:
        vec_rows = []
        warning = ("KEYWORD-ONLY RESULTS: %s Meaning-based search is off "
                   "until the embedder is available; these hits matched words only." % e)
        if not wake:
            warning = "[keyword-only: embedder asleep, wake=False]"
    else:
        lit = "[" + ",".join("%.7g" % x for x in vec) + "]"
        vec_rows = _psql(
            "WITH q AS (SELECT '%s'::vector AS v) " % lit
            + SELECT % "round((1 - (c.embedding <=> q.v))::numeric, 3)"
            + ", q ORDER BY c.embedding <=> q.v LIMIT %d;" % POOL)
    fts_rows = _kw_rows(question)
    if len(fts_rows) < 3:
        fts_rows = _kw_rows(_or_query(question))

    today = datetime.date.today()
    fused = {}
    for arm, rows in (("vec", vec_rows), ("kw", fts_rows)):
        for rank, r in enumerate(rows):
            if len(r) != 7 or document_path(r[0]) is None:
                continue
            key = (r[0], r[1])
            e = fused.setdefault(key, {"path": r[0], "n": r[1], "sim": "",
                                       "title": r[3], "heading": r[4],
                                       "date": r[5], "content": r[6],
                                       "score": 0.0, "arms": set()})
            e["score"] += 1.0 / (RRF_K + rank + 1)
            e["arms"].add(arm)
            if arm == "vec":
                e["sim"] = r[2]
    for e in fused.values():
        if e["date"]:
            try:
                age = (today - datetime.date.fromisoformat(e["date"])).days
                e["score"] += REC_WEIGHT * math.exp(-max(age, 0) / REC_TAU)
            except ValueError:
                pass
    return sorted(fused.values(), key=lambda e: -e["score"])[:k], warning


@mcp.tool()
def memory_search(query: str, k: int = 6, wake: bool = True) -> str:
    """Hybrid search (meaning + keywords, recency-weighted) over the configured
    Markdown collection.

    Returns the k best chunks (default 6, max 20) with source path, chunk
    number, similarity, matched arms (vec/kw), document title, section
    heading, and document date. Read-only. Cite sources by path. If the
    embedder is unavailable, a configured wake hook may run. wake=False
    forbids the hook; unavailable embeddings allow keyword-only results.
    """
    k = max(1, min(int(k), 20))
    try:
        left_out(EXCLUDE_FILE)
        hits, warning = _retrieve(query, k, wake=wake)
    except RuntimeError as e:
        return f"Error: {e}"
    if not hits:
        return (warning + "\n\n" if warning else "") + (
            "Nothing matched. The memory may need indexing (run "
            "memory_indexer.py) or try different words.")
    parts = [warning] if warning else []
    for e in hits:
        where = e["title"] + ((" > " + e["heading"]) if e["heading"] else "")
        sim = e["sim"] or "kw-only"
        parts.append("[%s | %s | %s] %s (chunk %s) -- %s\n%s" % (
            sim, "+".join(sorted(e["arms"])), e["date"] or "undated",
            e["path"], e["n"], where, e["content"].strip()))
    return ("\n\n" + "=" * 60 + "\n\n").join(parts)


@mcp.tool()
def memory_read_doc(path: str) -> str:
    """Read one full source document from the corpus.

    `path` is the relative path exactly as returned by memory_search
    (e.g. 'notes/decisions.md'; canon cards are under 'canon/'). Read-only.
    Truncated at 60,000 characters.
    """
    try:
        full = document_path(path)
    except RuntimeError as e:
        return f"Error: {e}"
    if full is None:
        return ("Error: path is missing, excluded, or not canonical markdown "
                "inside the corpus. Use a path from memory_search results.")
    # v2.1 read boundary: only what the indexer has read is readable.
    # Anything else under the corpus root (configuration or binary files) is not
    # a document, whatever its path, and is refused without being opened.
    try:
        indexed = _psql("SELECT 1 FROM docs WHERE path = %s;" % _sq(path))
    except RuntimeError as e:
        return f"Error: {e}"
    if not indexed:
        return (f"Error: '{path}' is not an indexed document. Only documents "
                "the indexer has read (markdown under the corpus and canon) "
                "can be opened; paths come from memory_search results.")
    if not os.path.isfile(full):
        return (f"Error: no document at '{path}'. Paths come from "
                "memory_search results; check spelling and case.")
    with open(full, encoding="utf-8", errors="replace") as fh:
        text = fh.read(MAX_DOC_CHARS + 1)
    if len(text) > MAX_DOC_CHARS:
        text = text[:MAX_DOC_CHARS] + "\n...[truncated at 60k chars]"
    return text


@mcp.tool()
def memory_stats() -> str:
    """Corpus freshness: document/chunk counts and the five most recently
    indexed documents. Read-only; works without the embedding service.
    """
    try:
        left_out(EXCLUDE_FILE)
        n_docs = _psql("SELECT count(*) FROM docs;")
        n_chunks = _psql("SELECT count(*) FROM chunks;")
        recent = _psql("SELECT path, indexed_at FROM docs "
                       "ORDER BY indexed_at DESC LIMIT 5;")
    except RuntimeError as e:
        return f"Error: {e}"
    lines = [f"Documents: {n_docs[0][0]}   Chunks: {n_chunks[0][0]}",
             "Most recently indexed:"]
    for row in recent:
        if len(row) >= 2 and not is_excluded(row[0]):
            lines.append(f"  {row[1]}  {row[0]}")
    return "\n".join(lines)


def main():
    left_out(EXCLUDE_FILE)
    if sys.argv[1:] == ["--stdio"]:
        mcp.run(transport="stdio")
        return
    require_loopback(BIND_HOST)
    mcp.run(transport="streamable-http", host=BIND_HOST, port=BIND_PORT,
            json_response=True, stateless_http=True,
            transport_security=TRANSPORT_SECURITY)


if __name__ == "__main__":
    run(main)
