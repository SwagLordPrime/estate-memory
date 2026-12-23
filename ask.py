#!/usr/bin/env python3
"""Ask the estate -- MEMORY v2 query tool (M1 hybrid + M2 context + M3 recency).

Retrieval: vector similarity AND keyword full-text search, fused by
reciprocal rank (RRF), with a small recency bonus so newer rulings outrank
the stale plans they superseded. Core CLI uses the Python standard library.

  python3 ask.py workshop backup retention
  python3 ask.py -k 10 backup retention days
  python3 ask.py --answer how do the nightly backups work
v2.1 (2026-09-09): keyword arm ANDs the words first (websearch semantics),
and if that finds fewer than 3 chunks it retries OR-joined -- a long
question no longer matches nothing. Same fallback the MCP reader has had
since 2026-09-08. Source revision: ask 2.1-or-fallback-2026-09-09.
"""
import argparse
import csv
import io
import json
import math
import datetime
import subprocess
import sys
import os
import re
import urllib.error
import urllib.request

ASK_VERSION = "2.1-or-fallback-2026-09-09"
KW_MIN_ROWS = 3   # fewer AND hits than this -> retry the keyword arm OR-joined

from memory_config import psql_command, require_setting

OLLAMA_URL = os.environ.get("OLLAMA_URL", "")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "")
GEN_MODEL = os.environ.get("MEMORY_GEN_MODEL", "")

POOL = 20          # candidates pulled from each search arm
RRF_K = 60         # reciprocal-rank-fusion constant
REC_WEIGHT = 0.008  # recency bonus scale (approx half a rank step)
REC_TAU = 45.0     # days for the bonus to decay by ~2/3

PSQL_DEFAULT_USER = "memory_ro"

SELECT = ("SELECT c.path, c.n, %s, c.doc_title, c.heading, "
          "coalesce(d.doc_date::text,''), c.content "
          "FROM chunks c JOIN docs d ON d.path = c.path")


def sq(s):
    return "'" + s.replace("'", "''") + "'"


def psql_rows(sql):
    p = subprocess.run(psql_command(PSQL_DEFAULT_USER, csv=True),
                       input=sql.encode(), capture_output=True)
    if p.returncode != 0:
        sys.exit("psql failed:\n%s" % p.stderr.decode(errors="replace"))
    rows = list(csv.reader(io.StringIO(p.stdout.decode(errors="replace"))))
    return [r for r in rows[1:] if len(r) == 7]


def ollama(path, payload, timeout=600):
    require_setting(OLLAMA_URL, "OLLAMA_URL")
    require_setting(payload.get("model"), "MEMORY_GEN_MODEL" if path == "/api/generate" else "EMBED_MODEL")
    req = urllib.request.Request(OLLAMA_URL + path,
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except (urllib.error.URLError, OSError) as e:
        sys.exit("Cannot reach Ollama at %s (%s). Check the configured service "
                 "and network." % (OLLAMA_URL, e))


def or_query(text):
    """websearch_to_tsquery ANDs plain words, so a long question matches
    nothing. OR-join the salient terms instead (the canonizer's lesson)."""
    words = re.findall(r"[A-Za-z0-9./$-]{4,}", text)[:24]
    return " OR ".join(dict.fromkeys(words)) if words else text


def kw_rows(tsquery_text):
    q = "websearch_to_tsquery('english', " + sq(tsquery_text) + ")"
    return psql_rows(
        SELECT % ("round(ts_rank(c.fts, " + q + ")::numeric, 4)")
        + " WHERE c.fts @@ " + q
        + " ORDER BY 3 DESC, d.doc_date DESC NULLS LAST, c.path, c.n"
        + " LIMIT %d;" % POOL)


def retrieve(question, k):
    vec = ollama("/api/embed",
                 {"model": EMBED_MODEL, "input": [question]})["embeddings"][0]
    lit = "[" + ",".join("%.7g" % x for x in vec) + "]"
    vec_rows = psql_rows(
        "WITH q AS (SELECT '%s'::vector AS v) " % lit
        + SELECT % "round((1 - (c.embedding <=> q.v))::numeric, 3)"
        + ", q ORDER BY c.embedding <=> q.v LIMIT %d;" % POOL)
    fts_rows = kw_rows(question)
    if len(fts_rows) < KW_MIN_ROWS:          # v2.1: AND found little; OR the terms
        fts_rows = kw_rows(or_query(question)) or fts_rows

    today = datetime.date.today()
    fused = {}
    for arm, rows in (("vec", vec_rows), ("kw", fts_rows)):
        for rank, r in enumerate(rows):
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
    hits = sorted(fused.values(), key=lambda e: -e["score"])[:k]
    return hits


def label(e):
    where = e["title"] + ((" > " + e["heading"]) if e["heading"] else "")
    sim = e["sim"] if e["sim"] else "kw-only"
    arms = "+".join(sorted(e["arms"]))
    return "[%s | %s | %s] %s (chunk %s) -- %s" % (
        sim, arms, e["date"] or "undated", e["path"], e["n"], where)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="+")
    ap.add_argument("-k", type=int, default=6)
    ap.add_argument("--answer", action="store_true")
    args = ap.parse_args()
    question = " ".join(args.question)

    hits = retrieve(question, args.k)
    if not hits:
        sys.exit("The memory is empty or nothing matched -- run "
                 "memory_indexer.py, or rephrase.")

    if not args.answer:
        for e in hits:
            print("=" * 72)
            print(label(e))
            print("-" * 72)
            print(e["content"].strip())
        print("=" * 72)
        return

    context = "\n\n---\n\n".join(
        "SOURCE %d (%s, chunk %s, %s):\n%s" % (
            i + 1, e["path"], e["n"], e["date"] or "undated", e["content"])
        for i, e in enumerate(hits))
    prompt = ("You answer questions about the document collection using ONLY "
              "the sources below. Cite sources by number. Prefer newer-dated "
              "sources when they conflict. If the sources do not contain the "
              "answer, say so plainly.\n\n%s\n\nQUESTION: %s"
              % (context, question))
    out = ollama("/api/generate",
                 {"model": GEN_MODEL, "prompt": prompt, "stream": False,
                  "think": False, "options": {"num_predict": 700}})
    import re as _re
    text = _re.sub(r"<think>.*?</think>", "", out.get("response", ""),
                   flags=_re.S).strip()
    print(text)
    print("\nSources:")
    for i, e in enumerate(hits):
        print("  %d. %s chunk %s (%s)" % (i + 1, e["path"], e["n"],
                                          e["date"] or "undated"))


if __name__ == "__main__":
    main()
