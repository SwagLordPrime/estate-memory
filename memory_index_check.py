#!/usr/bin/env python3
"""Read-only status of the configured index, corpus and run marker.

  python3 memory_index_check.py

Reports source revision, counts, missing or pending documents, run freshness
and sample breadcrumbs. This is a human-readable diagnostic, not an exit-code
health gate. Database times in the report are UTC; file and run times are
this machine's local time, and the header shows its offset. No model request
is needed.
"""
import csv
import datetime
import importlib.util
import io
import json
import os
import re
import subprocess
import time

MEMORY_INDEX_CHECK_VERSION = "1.1-run-marker-2026-09-09"
from memory_config import psql_command, require_setting

HERE = os.path.dirname(os.path.abspath(__file__))
INDEXER = os.environ.get("MEMORY_INDEXER", os.path.join(HERE, "memory_indexer.py"))
RUN_MARKER = os.environ.get("MEMORY_RUN_MARKER", "")
RUN_MAX_AGE_H = 26.0      # the 21:00 cron: a completed run older than this is a missed night
RUN_MAX_LEN_H = 1.0       # a run "started" longer ago than this and never finished is dead
PSQL_DEFAULT_USER = "memory_ro"

SQL = """
SELECT 'docs', count(*) FROM docs;
SELECT 'chunks', count(*) FROM chunks;
SELECT 'crumb_chunks', count(*) FROM chunks WHERE position(chr(62) in heading) > 0;
SELECT 'newest_indexed_at', to_char(max(indexed_at) AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI') FROM docs;
SELECT 'oldest_indexed_at', to_char(min(indexed_at) AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI') FROM docs;
SELECT 'newest_doc_date', max(doc_date)::text FROM docs;
SELECT 'empty_heading_chunks', count(*) FROM chunks WHERE heading = '';
SELECT 'newest_indexed_epoch', extract(epoch FROM max(indexed_at))::bigint FROM docs;
"""

MTIMES = "SELECT path, mtime FROM docs;"


SAMPLE = """
SELECT n, heading FROM chunks WHERE path = 'notes/decisions.md'
ORDER BY n DESC LIMIT 3;
"""


def psql(sql):
    r = subprocess.run(psql_command(PSQL_DEFAULT_USER, csv=True, tuples=True),
                       input=sql.encode(), capture_output=True)
    if r.returncode != 0:
        return None, r.stderr.decode(errors="replace").strip()
    return r.stdout.decode(errors="replace"), ""


def read_marker():
    """(marker dict or None, note). The marker is the indexer's own account
    of its last run (v2.3.1+); without it the last run is inferred from the
    docs table, which cannot see a run that indexed nothing."""
    require_setting(RUN_MARKER, "MEMORY_RUN_MARKER")
    try:
        with open(RUN_MARKER, encoding="utf-8") as fh:
            return json.load(fh), ""
    except FileNotFoundError:
        return None, "no run marker (indexer older than v2.3.1, or never run)"
    except (OSError, ValueError) as e:
        return None, "run marker unreadable (%s)" % e


def load_indexer():
    spec = importlib.util.spec_from_file_location("estate_indexer", INDEXER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    print("memory_index_check %s  clock %s" % (
        MEMORY_INDEX_CHECK_VERSION,
        datetime.datetime.now().astimezone().isoformat(timespec="minutes")))

    # 1. installed indexer
    try:
        src = open(INDEXER, encoding="utf-8").read()
        m = re.search(r'^MEMORY_INDEXER_VERSION\s*=\s*"([^"]+)"', src, flags=re.M)
        print("indexer installed: %s" % (m.group(1) if m else "NO SOURCE REVISION"))
    except OSError as e:
        print("indexer installed: UNREADABLE (%s)" % e)
        src = ""

    # 2. the index
    out, err = psql(SQL)
    fig = {}
    if out is None:
        print("index: UNREACHABLE (%s)" % (err.splitlines() or ["?"])[-1])
    else:
        for row in csv.reader(io.StringIO(out)):
            if len(row) == 2:
                fig[row[0]] = row[1]
        print("index: %s docs / %s chunks; indexed_at (UTC) newest %s, oldest %s; "
              "newest doc_date %s" % (fig.get("docs"), fig.get("chunks"),
                                      fig.get("newest_indexed_at"),
                                      fig.get("oldest_indexed_at"),
                                      fig.get("newest_doc_date")))
        print("breadcrumbs: %s chunks carry an ancestor chain (v2.3); "
              "%s chunks have no heading" % (fig.get("crumb_chunks"),
                                            fig.get("empty_heading_chunks")))

    # 3. the disk, through the indexer's own eyes (roots + exclusion policy).
    # A file edited after the last run is PENDING (normal until 21:00); a
    # file that existed before the last run and is not in the index at its
    # current mtime was MISSED -- that is the figure that must never be
    # reported as "healthy".
    marker, note = read_marker()
    now = time.time()
    run_start = None
    if marker:
        st, fin = marker.get("started"), marker.get("finished")
        when = lambda t: datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")
        if st and not fin:
            if now - st > RUN_MAX_LEN_H * 3600:
                print("LAST RUN DID NOT FINISH: started %s (%s), never wrote its "
                      "end -- the run died; nothing after that point is indexed"
                      % (when(st), marker.get("version", "?")))
            else:
                print("run in progress: started %s (%s)" % (when(st), marker.get("version", "?")))
            run_start = st
        elif st and fin:
            age_h = (now - fin) / 3600.0
            print("last run: %s -> %s, %s%s; indexed %s, skipped %s%s"
                  % (when(st), when(fin), marker.get("version", "?"),
                     " --full" if marker.get("full") else "",
                     marker.get("indexed", "?"), marker.get("skipped", "?"),
                     ("; %.1f h ago" % age_h)))
            if age_h > RUN_MAX_AGE_H:
                print("NO COMPLETED RUN in %.0f h -- the 21:00 cron did not run "
                      "or did not finish" % age_h)
            run_start = st
    else:
        print("run marker: %s -- last run inferred from the docs table" % note)

    try:
        idx = load_indexer()
        docs = idx.find_docs()
        newest = max((mt for _, _, mt in docs), default=0.0)
        print("disk: %d .md files the indexer would index; newest mtime %s"
              % (len(docs), datetime.datetime.fromtimestamp(newest)
                 .strftime("%Y-%m-%d %H:%M")))
        indexed = {}
        out2, err2 = psql(MTIMES)
        if out2 is None:
            raise RuntimeError("mtime query failed: %s" % err2[-120:])
        for row in csv.reader(io.StringIO(out2)):
            if len(row) == 2:
                try:
                    indexed[row[0]] = float(row[1])
                except ValueError:
                    pass
        # a file edited after the last run STARTED is pending (the run may
        # have read it before the edit); one edited before it started and
        # not indexed at its current mtime was missed
        last_run = run_start if run_start else float(fig.get("newest_indexed_epoch") or 0)
        pending, missed = [], []
        for rel, _, mt in docs:
            if rel in indexed and abs(indexed[rel] - mt) < 1e-6:
                continue
            (pending if mt >= last_run else missed).append(rel)
        on_disk = {rel for rel, _, _ in docs}
        orphans = [p for p in indexed if p not in on_disk]
        print("pending: %d file(s) edited since the last run (normal before 21:00)"
              % len(pending))
        if missed:
            print("MISSED: %d file(s) existed before the last run and are not "
                  "indexed at their current mtime -- the index is stale:"
                  % len(missed))
            for p in missed[:8]:
                print("    %s" % p)
        else:
            print("missed: none -- the last run took every file that existed")
        if orphans:
            print("orphans: %d indexed path(s) no longer on disk (the next run "
                  "purges up to the guard): %s" % (len(orphans),
                                                   ", ".join(orphans[:5])))
        else:
            print("orphans: none")
    except Exception as e:  # the check must never die silently
        print("disk: could not count through the indexer (%s: %s)"
              % (type(e).__name__, e))

    # 4. sample
    out, err = psql(SAMPLE)
    if out:
        print("Decisions, last three chunk headings:")
        for row in csv.reader(io.StringIO(out)):
            if len(row) == 2:
                print("  [%s] %s" % (row[0], row[1][:110]))
    print("END -- nothing written")


if __name__ == "__main__":
    main()
