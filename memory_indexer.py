#!/usr/bin/env python3
"""Estate memory indexer -- MEMORY SCHEMA v2 (M1 hybrid + M2 context tags).

v2 changes: chunks carry doc_title + nearest heading (M2), embeddings are
computed on context-wrapped text ("[title - heading]\\n<chunk>"), a generated
tsvector column + GIN index enables keyword search (M1), and docs carry a
doc_date (frontmatter `updated:` else file mtime) for recency (M3).

Core indexer uses the Python standard library.
  python3 memory_indexer.py            # index new/changed .md files
  python3 memory_indexer.py --full     # re-embed everything
First run after the v1->v2 upgrade auto-forces --full (embeddings change).
v2.1 (2026-09-08): COPY uses FORCE_NOT_NULL for doc_title/heading (a doc whose
text starts before its first heading no longer crashes the run) and docs rows
left with zero chunks by a failed run are forgotten so they re-index.
Roots: MEMORY_CORPUS and optional MEMORY_CANON (indexed under canon/).
v2.2 (2026-09-09): read boundary -- one exclusion policy honoured here and by
the reader, purge of vanished sources under a max(5, 10 %) per-run guard.
v2.3 (2026-09-09): each chunk's heading is a BREADCRUMB of its ancestor
headings ("2026-09-08 (evening) -- ... > Housekeeping"), so a log entry's date
travels with every chunk beneath it (the canon run-1 date leak); lines inside
```fences``` are never headings. Changes the embedded text: install with
--full (mtimes alone would skip every unchanged file).
v2.3.1 (2026-09-09): every run writes a RUN MARKER (MEMORY_RUN_MARKER:
started, finished, version, counts) so memory_index_check.py can tell a file
the last run MISSED from one edited after it, and can see a run that never
finished -- the Aug 26 - Sep 8 class, where the run died before indexing
anything and the docs table showed no trace of it.
v2.3.2 (2026-12-22): no run without the list of folders to leave out. A missing
list used to mean that everything went in.
"""
import argparse
import csv
import io
import json
import os
import re
import subprocess
import sys
import time
import datetime
import urllib.error
import urllib.request

MEMORY_INDEXER_VERSION = "2.3.2-list-required-2026-12-22"  # source revision

from memory_config import is_left_out, left_out, psql_command, require_setting, run

OLLAMA_URL = os.environ.get("OLLAMA_URL", "")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "")
CORPUS = os.environ.get("MEMORY_CORPUS", "")
CANON = os.environ.get("MEMORY_CANON", "")
EXCLUDE_FILE = os.environ.get("MEMORY_EXCLUDE_FILE", "")
RUN_MARKER = os.environ.get("MEMORY_RUN_MARKER", "")
DIM = 4096
CHUNK_CHARS = 1200
OVERLAP = 150
BATCH = 16

PSQL_DEFAULT_USER = "memory"

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS docs (
  path text PRIMARY KEY,
  mtime double precision NOT NULL,
  chunks int NOT NULL,
  indexed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS chunks (
  id bigserial PRIMARY KEY,
  path text NOT NULL REFERENCES docs(path) ON DELETE CASCADE,
  n int NOT NULL,
  content text NOT NULL,
  embedding vector(%d) NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_path_idx ON chunks(path);
ALTER TABLE docs ADD COLUMN IF NOT EXISTS doc_date date;
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS doc_title text NOT NULL DEFAULT '';
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS heading text NOT NULL DEFAULT '';
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS fts tsvector
  GENERATED ALWAYS AS (to_tsvector('english', content)) STORED;
CREATE INDEX IF NOT EXISTS chunks_fts_idx ON chunks USING GIN (fts);
""" % DIM


def psql(sql, data=None):
    PSQL = psql_command(PSQL_DEFAULT_USER)
    if data is None:
        p = subprocess.run(PSQL + ["--csv"], input=sql.encode(),
                           capture_output=True)
    else:
        p = subprocess.run(PSQL + ["-c", sql], input=data, capture_output=True)
    if p.returncode != 0:
        sys.exit("psql failed:\n%s" % p.stderr.decode(errors="replace"))
    return p.stdout.decode(errors="replace")


def embed(texts):
    require_setting(OLLAMA_URL, "OLLAMA_URL")
    require_setting(EMBED_MODEL, "EMBED_MODEL")
    body = json.dumps({"model": EMBED_MODEL, "input": texts}).encode()
    req = urllib.request.Request(OLLAMA_URL + "/api/embed", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            out = json.load(r)
    except (urllib.error.URLError, OSError) as e:
        sys.exit("Cannot reach Ollama at %s (%s).\n"
                 "Check the configured embedding service." % (OLLAMA_URL, e))
    vecs = out["embeddings"]
    for v in vecs:
        if len(v) != DIM:
            sys.exit("Embedding came back %d-dim, expected %d." % (len(v), DIM))
    return vecs


def vec_literal(v):
    return "[" + ",".join("%.7g" % x for x in v) + "]"


def sq(s):
    return "'" + s.replace("'", "''") + "'"


def split_frontmatter(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, flags=re.S)
    if m:
        return m.group(1), text[m.end():]
    return "", text


def doc_meta(text, full_path):
    front, body = split_frontmatter(text)
    m = re.search(r"^updated:\s*(\d{4}-\d{2}-\d{2})", front, flags=re.M)
    if m:
        doc_date = m.group(1)
    else:
        doc_date = datetime.date.fromtimestamp(
            os.path.getmtime(full_path)).isoformat()
    t = re.search(r"^#\s+(.+)$", body, flags=re.M)
    title = t.group(1).strip() if t else \
        os.path.splitext(os.path.basename(full_path))[0]
    return title, doc_date, body


CRUMB_SEP = " > "        # joins ancestor headings in a chunk's heading
CRUMB_PART_MAX = 120     # per heading; the head of a heading carries its date


def sections(body, title=""):
    """Split into (breadcrumb, text) on markdown headings.

    v2.3: the heading stored with a chunk is the chain of its ancestor
    headings ("H2 > H3"), not just the nearest one, so a dated H2 in a log
    (Decisions, Handoffs) reaches every chunk beneath it. A level-1 heading
    equal to the document title is the title (already carried as doc_title)
    and resets the chain; any other H1 is a section like the rest. Lines
    inside ``` or ~~~ fences are text, never headings (a shell comment in a
    runbook used to split the section). Preamble breadcrumb is ''.
    """
    out, stack, buf, fence = [], [], [], None   # stack: [(level, text)]

    def flush():
        if any(l.strip() for l in buf):
            out.append((CRUMB_SEP.join(t for _, t in stack), "\n".join(buf)))

    for line in body.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            mark = stripped[:3]
            if fence is None:
                fence = mark
            elif mark == fence:
                fence = None
            buf.append(line)
            continue
        m = re.match(r"(#{1,6})\s+(.*)", line) if fence is None else None
        if not m:
            buf.append(line)
            continue
        flush()
        buf = []
        level = len(m.group(1))
        text = m.group(2).strip().rstrip("#").strip()[:CRUMB_PART_MAX]
        while stack and stack[-1][0] >= level:
            stack.pop()
        if level == 1 and title and text == title.strip():
            stack = []                      # the document title, not a section
            continue
        stack.append((level, text))
    flush()
    return out


def chunk(text):
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    merged, cur = [], ""
    for p in paras:
        if cur and len(cur) + len(p) + 2 > CHUNK_CHARS:
            merged.append(cur)
            cur = cur[-OVERLAP:] + "\n\n" + p
        else:
            cur = (cur + "\n\n" + p) if cur else p
    if cur:
        merged.append(cur)
    out = []
    for c in merged:
        while len(c) > CHUNK_CHARS * 2:
            out.append(c[:CHUNK_CHARS])
            c = c[CHUNK_CHARS - OVERLAP:]
        out.append(c)
    return out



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


PURGE_MIN = 5        # a run may purge this many stale rows without asking...
PURGE_FRACTION = 0.10  # ...or this share of the index, whichever is larger


def purge_missing(docs, purge_all=False):
    """Both roots must be available; never turn an outage into deletion.

    Estate guard (2026-09-09 review): a corpus directory that exists but is
    empty or half-synced (Syncthing resync, folder reset, mount that came up
    bare) looks exactly like "every document vanished". So a run may purge at
    most max(PURGE_MIN, PURGE_FRACTION of the index) rows on its own; beyond
    that it lists what it WOULD purge, deletes nothing, and asks for
    --purge-all from a human who has looked."""
    require_setting(CORPUS, "MEMORY_CORPUS")
    if not all(os.path.isdir(base) for base in ([CORPUS] + ([CANON] if CANON else []))):
        raise RuntimeError("Corpus root unavailable; refusing to purge.")
    left_out(EXCLUDE_FILE)  # no list, no deletion
    allowed = {rel for rel, _, _ in docs}
    rows = csv.reader(io.StringIO(psql("SELECT path FROM docs;")))
    known = [row[0] for row in rows if row and row[0] != "path"]
    stale = [p for p in known if p not in allowed]
    limit = max(PURGE_MIN, int(len(known) * PURGE_FRACTION))
    if stale and len(stale) > limit and not purge_all:
        print("  PURGE REFUSED: %d of %d indexed documents are not on disk "
              "(limit %d per run). Corpus half-synced? Nothing deleted. "
              "Re-run with --purge-all after looking. Would purge:"
              % (len(stale), len(known), limit))
        for p in stale:
            print("    would purge %s" % p)
        return
    for p in stale:
        path = sq(p)
        psql("BEGIN; DELETE FROM chunks WHERE path = %s; "
             "DELETE FROM docs WHERE path = %s; COMMIT;" % (path, path))
        print("  purged %s" % p)


def _scan_error(error):
    raise error

def find_docs():
    left_out(EXCLUDE_FILE)  # no list, no scan, even when both roots are empty
    require_setting(CORPUS, "MEMORY_CORPUS")
    roots = [(CORPUS, "")] + ([(CANON, "canon/")] if CANON else [])
    found = []
    for base, prefix in roots:
        if not os.path.isdir(base):
            raise RuntimeError("Corpus root unavailable; refusing to scan/purge.")
        base = os.path.realpath(base)
        for root, dirs, files in os.walk(base, onerror=_scan_error):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for f in files:
                if f.lower().endswith(".md"):
                    full = os.path.join(root, f)
                    rel = prefix + os.path.relpath(full, base).replace(os.sep, "/")
                    if document_path(rel) == os.path.abspath(full):
                        found.append((rel, full, os.path.getmtime(full)))
    return sorted(found)


def write_marker(**fields):
    """Best-effort run marker, written atomically; never breaks a run."""
    require_setting(RUN_MARKER, "MEMORY_RUN_MARKER")
    try:
        tmp = RUN_MARKER + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(fields, fh, indent=1, sort_keys=True)
        os.replace(tmp, RUN_MARKER)
    except OSError as e:
        print("  (run marker not written: %s)" % e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--purge-all", action="store_true",
                    help="allow purging more than the per-run guard limit")
    args = ap.parse_args()
    for name, value in (("OLLAMA_URL", OLLAMA_URL), ("EMBED_MODEL", EMBED_MODEL),
                        ("MEMORY_CORPUS", CORPUS), ("MEMORY_EXCLUDE_FILE", EXCLUDE_FILE),
                        ("MEMORY_RUN_MARKER", RUN_MARKER)):
        require_setting(value, name)
    left_out(EXCLUDE_FILE)
    print("memory_indexer %s%s" % (MEMORY_INDEXER_VERSION,
                                     " --full" if args.full else ""))
    started = time.time()
    write_marker(started=started, finished=None, version=MEMORY_INDEXER_VERSION,
                 full=bool(args.full), pid=os.getpid())

    docs = find_docs()
    psql(SCHEMA)
    purge_missing(docs, purge_all=args.purge_all)
    if not docs:
        print("No allowed .md files; stale indexed documents purged.")
        write_marker(started=started, finished=time.time(), version=MEMORY_INDEXER_VERSION,
                     full=bool(args.full), indexed=0, skipped=0, docs_on_disk=0)
        return

    rows = csv.reader(io.StringIO(
        psql("SELECT count(*) FROM chunks WHERE doc_title = '';")))
    legacy = [r for r in rows if r and r[0].isdigit()]
    if legacy and int(legacy[0][0]) > 0 and not args.full:
        print("v1 rows detected -- schema v2 upgrade requires full re-embed. "
              "Forcing --full.")
        args.full = True

    # v2.1 (2026-09-08) self-heal: a doc whose chunk COPY failed mid-run is
    # left with a docs row and zero chunks, and its fresh mtime would make
    # every later run skip it forever. Forget such rows so they re-index.
    healed = psql("DELETE FROM docs d WHERE NOT EXISTS "
                  "(SELECT 1 FROM chunks c WHERE c.path = d.path) "
                  "RETURNING path;")
    for row in csv.reader(io.StringIO(healed)):
        if row and row[0] != "path":
            print("  re-indexing half-indexed doc: %s" % row[0])

    known = {}
    for row in csv.reader(io.StringIO(psql("SELECT path, mtime FROM docs;"))):
        if row and row[0] != "path":
            known[row[0]] = float(row[1])

    indexed = skipped = total_chunks = 0
    for rel, full, mtime in docs:
        if not args.full and rel in known and abs(known[rel] - mtime) < 1e-6:
            skipped += 1
            continue
        with open(full, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        title, doc_date, body = doc_meta(text, full)
        pieces = []  # (content, heading)
        for heading, sect in sections(body, title):
            for c in chunk(sect):
                pieces.append((c, heading))
        ctx_texts = [("[%s%s]\n%s" % (title, (" - " + h) if h else "", c))
                     for c, h in pieces]
        vecs = []
        for i in range(0, len(ctx_texts), BATCH):
            vecs.extend(embed(ctx_texts[i:i + BATCH]))
        psql("DELETE FROM docs WHERE path = %s;" % sq(rel))
        psql("INSERT INTO docs (path, mtime, chunks, doc_date) "
             "VALUES (%s, %r, %d, %s);"
             % (sq(rel), mtime, len(pieces), sq(doc_date)))
        buf = io.StringIO()
        w = csv.writer(buf)
        for i, ((c, h), v) in enumerate(zip(pieces, vecs)):
            w.writerow([rel, i, c, title, h, vec_literal(v)])
        # FORCE_NOT_NULL: an empty CSV field is NULL to COPY, so a doc whose
        # text starts before its first heading (heading '') crashed the run
        # against the NOT NULL column (2026-09-08, a document with a preamble).
        psql("COPY chunks (path, n, content, doc_title, heading, embedding) "
             "FROM STDIN WITH (FORMAT csv, FORCE_NOT_NULL (doc_title, heading));",
             data=buf.getvalue().encode())
        indexed += 1
        total_chunks += len(pieces)
        print("  indexed %-60s %3d chunks" % (rel, len(pieces)))

    counts = psql("SELECT count(*) FROM docs; SELECT count(*) FROM chunks;")
    print("\nDone. %d docs embedded now, %d unchanged (skipped)."
          % (indexed, skipped))
    print("Memory holds (docs, chunks): %s"
          % " / ".join(x for x in counts.split() if x.isdigit()))
    write_marker(started=started, finished=time.time(), version=MEMORY_INDEXER_VERSION,
                 full=bool(args.full), indexed=indexed, skipped=skipped,
                 docs_on_disk=len(docs), chunks_written=total_chunks)


if __name__ == "__main__":
    run(main)
