#!/usr/bin/env python3
"""Run a known-answer set through ask.retrieve() and print recall.

  python3 recall_check.py -k 6
  python3 recall_check.py --set /path/to/known_answers.json --only F01,S01

The included set is fictional. quote@k finds a normalized quote fragment;
current<stale checks whether the expected current quote outranks an older
one. These are diagnostics, not a nonzero-exit acceptance gate. The CLI
requires the database and embedding service; it does not provide the MCP
reader\'s keyword-only degradation or document-path filtering.
"""
import argparse
import datetime
import importlib.util
import json
import os
import re
import sys

RECALL_CHECK_VERSION = "1.0-2026-09-09"
HERE = os.path.dirname(os.path.abspath(__file__))
ASK = os.environ.get("MEMORY_ASK", os.path.join(HERE, "ask.py"))
SET_CANDIDATES = [
    os.path.join(HERE, "known_answers.json"),
    os.path.join(HERE, "tests", "known_answers.json"),
]
FRAG = 50


def norm(s):
    """Whitespace/markup-insensitive comparison key."""
    s = s.replace("—", "-").replace("–", "-").replace("’", "'")
    s = re.sub(r"[*`_>#|]", "", s)
    return re.sub(r"\s+", " ", s).strip().casefold()


def fragment(quote):
    q = norm(quote)
    return q[:FRAG] if len(q) > FRAG else q


def rank_of(fragment_text, hits):
    """1-based rank of the first hit whose content holds the fragment; None."""
    if not fragment_text:
        return None
    for i, e in enumerate(hits, 1):
        if fragment_text in norm(e.get("content") or ""):
            return i
    return None


def load_ask():
    spec = importlib.util.spec_from_file_location("estate_ask", ASK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def find_set(path):
    if path:
        return path
    for c in SET_CANDIDATES:
        if os.path.exists(c):
            return c
    sys.exit("no known_answers.json found (looked in: %s)" % ", ".join(SET_CANDIDATES))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-k", type=int, default=6)
    ap.add_argument("--set", default=None, help="path to known_answers.json")
    ap.add_argument("--only", default="", help="comma-separated ids; prints their hits")
    args = ap.parse_args()

    set_path = find_set(args.set)
    with open(set_path, encoding="utf-8") as fh:
        items = json.load(fh)
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    if only:
        items = [q for q in items if q["id"] in only]
    ask = load_ask()
    print("recall_check %s  k=%d  set=%s (%d questions)  ask=%s  clock %s"
          % (RECALL_CHECK_VERSION, args.k, set_path, len(items),
             getattr(ask, "ASK_VERSION", "?"),
             datetime.datetime.now().astimezone().isoformat(timespec="minutes")))

    rows, quote_hits, facts, sup_pass, sups = [], 0, 0, 0, 0
    for q in items:
        try:
            hits = ask.retrieve(q["question"], args.k)
        except SystemExit as e:          # ask.py exits when Ollama is unreachable
            print("STOP: %s" % e)
            return
        except Exception as e:
            print("%-4s ERROR %s: %s" % (q["id"], type(e).__name__, e))
            continue
        r_cur = rank_of(fragment(q.get("expected_quote") or ""), hits)
        r_stale = rank_of(fragment(q.get("stale_quote") or ""), hits) if q.get("stale_quote") else None
        paths = [e["path"] for e in hits]
        path_rank = next((i for i, p in enumerate(paths, 1)
                          if p in (q.get("expected_paths") or [])), None)
        if q["kind"] == "fact":
            facts += 1
            quote_hits += 1 if r_cur else 0
            verdict = "quote@%d" % r_cur if r_cur else ("path@%d, quote MISSING" % path_rank if path_rank else "MISS")
        else:
            sups += 1
            ok = bool(r_cur) and (r_stale is None or r_cur < r_stale)
            sup_pass += 1 if ok else 0
            verdict = "%s current@%s stale@%s" % ("PASS" if ok else "FAIL",
                                                 r_cur or "-", r_stale or "-")
        rows.append((q["id"], q["kind"], verdict, q["question"][:70]))
        if only:
            print("\n== %s %s" % (q["id"], q["question"]))
            for i, e in enumerate(hits, 1):
                print("  %d. [%s | %s] %s #%s -- %s" % (
                    i, e.get("date") or "undated", "+".join(sorted(e.get("arms", []))),
                    e["path"], e["n"], (e.get("heading") or "")[:80]))
            print("  expected: %r" % (q.get("expected_quote") or "")[:100])
            if q.get("stale_quote"):
                print("  stale:    %r" % q["stale_quote"][:100])
    print()
    for rid, kind, verdict, question in rows:
        print("%-4s %-10s %-32s %s" % (rid, kind, verdict, question))
    print("\nfacts: expected quote in top %d for %d of %d" % (args.k, quote_hits, facts))
    print("superseded: current ranked above stale for %d of %d" % (sup_pass, sups))
    print("END -- nothing written")


if __name__ == "__main__":
    main()
