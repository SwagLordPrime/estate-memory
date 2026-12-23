---
title: Component history
updated: 2026-12-23
tags: [documentation, history]
---
# Component history

Dates and version identifiers below come from the original scripts' revision comments. They describe code history, not deployment proof or continuous operation. Each component retains its own version identifier.

## December 23, 2026: sample notes with questions a person would ask

The made-up notes now answer three plain questions, the same three the demo on the website asks: did we settle on a printer (no, March 3), where is the spare key (hook 3), how long do backups stay (14 days, and an older note still says 7). `notes/keys.md` took the place of `services/catalog.md`. No code changed. All 42 tests pass, with and without MCP 2.2.0. The whole chain ran again with the stand-in model, and the right file came first for each question.

## December 22, 2026: no run without the list of folders to leave out

A missing list used to mean that everything went in. Now the indexer (2.3.2) and the server (2.3) stop with one plain line if the list is missing, unreadable or empty, before anything is read or changed. An empty list is allowed only if it says so: one line that reads NOTHING. Both read it through the same code, and `memory_stats` no longer names a note that is left out. The status script prints database times in UTC.

`memory_mcp.py --stdio` serves a desktop app that starts the server itself. The setup guide used the SDK's own `mcp` launcher for that, which skips the server's start-up checks. Without it, the `cli` extra is no longer installed. `tests/stand_in_model.py` answers in place of a model. The offline suite has 42 tests, and all pass with and without MCP 2.2.0.

## September 9, 2026: packaged for the public

Replaced installation-specific addresses, paths, tool descriptions and command defaults with process configuration. Added optional-root handling, a restricted reader-role default, an optional argument-array wake hook, fictional data, offline checks and deployment examples.

The original breadcrumb assertions are retained; their header was made portable. A canon-generation test was omitted because the generator and its corpus-dependent fixtures are not part of this package.

Diagnostic clock labels show the machine's own offset rather than assuming one time zone. Ranking, keyword fallback, chunking, date interpretation and purge thresholds retain their source behavior. The test harness uses a clearly labeled SDK double by default; actual SDK validation is a separate mode. The separate real-SDK mode passed all **37 tests** with **MCP 2.2.0** during packaging.

## Indexer

- **2.3.1, September 9, 2026:** atomic best-effort run marker with start, completion, revision and counts.
- **2.3, September 9, 2026:** ancestor-heading breadcrumbs and fenced-code awareness; embedding context changes require a full reindex.
- **2.2, September 9, 2026:** shared exclusion behavior, canonical paths, and guarded removal of vanished sources.
- **2.1, September 8, 2026:** COPY handling for empty headings and recovery of documents left without chunks.
- **schema v2:** contextual embeddings, keyword-search fields and document dates.

## Reader and diagnostics

- **MCP reader 2.2-boundary-r3-loopback:** canonical reads, exclusions and loopback/Host checks. Earlier comments attribute indexed-document reads and keyword degradation to September 8, 2026.
- **ask.py 2.1-or-fallback, September 9, 2026:** retry sparse keyword results with OR-joined terms.
- **memory_index_check.py 1.1, September 9, 2026:** run-marker-aware freshness reporting.
- **recall_check.py 1.0, September 9, 2026:** quote recall and current-versus-stale ranking diagnostics.

## Evidence limits

The source describes earlier operational use and failures. This package makes no uninterrupted-nightly-operation or capacity-multiplier claim. See SETUP.md for the measured public-package checks and the integration work still pending.
