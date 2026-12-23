#!/usr/bin/env python3
"""Show how one Markdown note gets cut into passages. No database, model or network.

    python3 show_passages.py sample_corpus/notes/decisions.md

This uses the same code the indexer uses, and prints each passage under the
headings it keeps.
"""
import sys

from memory_indexer import chunk, doc_meta, sections


def main(argv):
    if len(argv) != 2:
        print("Usage: python3 show_passages.py NOTE.md")
        return 2
    try:
        with open(argv[1], encoding="utf-8") as f:
            title, date, body = doc_meta(f.read(), argv[1])
    except (OSError, UnicodeDecodeError) as e:
        print("Can't read %s: %s" % (argv[1], e))
        return 1
    print("%s (%s)" % (title, date))
    for crumb, text in sections(body, title):
        for passage in chunk(text):
            print("\n[%s]\n%s" % (crumb or "before the first heading", passage))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
