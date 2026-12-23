"""A stand-in for the embedding model, to try the whole chain without one.

    python3 tests/stand_in_model.py 11434

It answers like Ollama's /api/embed, but it only matches words: each word lands on
one of the 4,096 numbers. Good enough to see notes go in and answers come out, not
to judge the search. It listens on this machine only.
"""
import hashlib
import json
import math
import re
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

DIM = 4096


def embed(text):
    numbers = [0.0] * DIM
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        numbers[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM] += 1
    length = math.sqrt(sum(n * n for n in numbers)) or 1
    return [n / length for n in numbers]


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        body = json.dumps({"embeddings": [embed(text) for text in asked["input"]]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 11434
    print("Stand-in model on http://127.0.0.1:%d. Stop it with Ctrl+C." % port, flush=True)
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
