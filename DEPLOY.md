---
title: Deploying the example package
updated: 2026-12-22
tags: [documentation, operations]
---
# Deploying the example package

This document describes operator setup for an isolated installation. For this copy no container was started, no real model called, no service installed and no real AI app connected. Check those yourself before you rely on it.

## Configuration reference

Settings are read from process environment variables. Importing pure helpers does not require running services. Missing required settings fail when the corresponding operation needs them.

| Setting | Behavior |
|---|---|
| OLLAMA_URL | Required for embedding or generation; no remote fallback address. |
| EMBED_MODEL | Required for embedding. Must return the fixed dimension documented in SETUP.md. |
| MEMORY_CORPUS | Required for indexer and source-path operations; absolute main collection path. |
| MEMORY_CANON | Optional second root; empty disables it. Supplied roots must be available. |
| MEMORY_EXCLUDE_FILE | Required. The list of folders and files to leave out. If it is missing, unreadable or empty, the indexer and the server refuse to run. One line that reads NOTHING leaves nothing out, on purpose. |
| MEMORY_RUN_MARKER | Required by indexer and index-status checks; absolute writable path with an existing parent directory. |
| MEMORY_DB_NAME | Default memory. The example SQL/Compose files assume this name; adapt them together if changing it. |
| MEMORY_DB_USER | Indexer default memory; readers default memory_ro. Set each process explicitly when using shared settings. |
| MEMORY_PSQL_CMD | Optional JSON argument array ending with the psql executable. Default invokes the example Compose service with an absolute Compose path and explicit project name. Flags for user, database and output are appended. No shell evaluation. |
| MEMORY_GEN_MODEL | Required only for ask.py --answer. The model must already be available. |
| MEMORY_WAKE_CMD | Optional nonempty JSON argument array, used only after an MCP embedding failure when wake=True. Empty means no hook and no wake retry. |
| MEMORY_MCP_HOST | Direct HTTP launcher defaults to loopback and rejects non-loopback addresses. |
| MEMORY_MCP_PORT | Default 8765. Choose an unused local port. |
| MEMORY_MCP_PUBLIC_HOST | Optional exact proxy hostname; schemes, ports and wildcards are rejected. It adds explicit Host and HTTPS Origin allowances. Leave empty for local use. It does not provide authentication. |
| MEMORY_DB_PORT | Compose defaults to 5433, bound only to loopback. |
| POSTGRES_PASSWORD | User-supplied credential for the isolated database's owner. The example value is a placeholder. |
| MEMORY_INDEXER | Optional absolute indexer path for the status script; defaults to its sibling file. |
| MEMORY_ASK | Optional absolute ask.py path for recall checks; defaults to its sibling file. |

The sample .env.example is a reference, not an automatic Python loader. Keep real connection settings private. The quickstart exports settings directly and does not write credentials into the repository.

For a host-installed psql, an example command setting is:

```bash
export MEMORY_PSQL_CMD='["psql","-h","127.0.0.1","-p","5433"]'
```

Supply authentication through the operator's existing PostgreSQL mechanism. A command array is operator configuration, not an input for an untrusted tool caller. Quote each argument inside the JSON array, including paths with spaces.

## Database and role assumptions

The example uses pgvector/pgvector:pg16 and a separate Compose project with a named data volume. The image tag is not a digest pin; resolve and record a digest for a reproducible deployment.

The supplied role SQL assumes database and owner memory. Apply it after schema creation, once. It grants SELECT to memory_ro on current tables and the owner's future tables. The example reaches psql through the container's local socket. It does not configure a remote login credential for memory_ro.

Run memory_ro_check.sql as the reader and require a permission-denied error on DELETE. Review role inheritance and any existing grants when adapting an established database. The source read role constrains its database connection; access to the Docker daemon itself grants substantial host control and is not confined by that role.

Do not point the example project at an existing production volume. Use `docker compose stop db` to stop the example without deleting its stored data.

## Service examples

The systemd directory contains replaceable examples, not installed services. Paths under /opt/estate-memory and /etc/estate-memory/settings, and the memory-service account, are placeholders for an operator-managed deployment.

Create the account and its required access deliberately. Both services need read access to the corpus and exclusion policy. The indexer also needs a writable run-marker parent and database write privileges. If using Docker-based psql, establish the account's Docker access explicitly; this package does not create users or grant it.

EnvironmentFile uses systemd assignment syntax, not a shell script. Put KEY=value entries there, with appropriate systemd quoting; do not use export statements. The reader service overrides the database user to memory_ro; the indexer overrides it to memory.

The example timer runs at **21:00** in the host's local time and catches missed activations with Persistent=true. Confirm the host timezone before using that schedule. The status script prints database times in UTC and file times in the machine's local time; do not confuse the two.

## Transport and timeout choices

The direct Python launcher uses Streamable HTTP, stateless responses and explicit loopback security settings. With `--stdio` it talks over standard input and output instead, which is how a desktop app starts it.

An embedding request can wait up to **600 seconds**. A configured hook may add **130 seconds**, followed by another embedding attempt. The Codex timeout example in SETUP.md covers one long request but not every possible hook/retry path. For normal operation, prefer a reliably available local model and no hook, or choose a client timeout based on a measured startup/request budget.

A proxy Host allowance is not authentication. Remote use needs a separately reviewed authenticated transport. A cloud-hosted client cannot reach a loopback URL on the operator's machine without an explicit connectivity arrangement.

## Updates and diagnostics

The indexer stores source modification times and skips unchanged files. A schema or embedding-context change can require --full. Back up a real database and corpus before an operator-approved upgrade.

The run marker distinguishes a started run from a finished one. memory_index_check.py reports files changed after the last run separately from files missed by that run. A best-effort marker write failure is printed; inspect it.

The status script uses **26 hours** as its completed-run age threshold and **one hour** for a started-but-unfinished run. These are inherited defaults, not measured service-level objectives.

recall_check.py matches a normalized quote fragment and reports whether current material outranks an older answer. Its fictional fixture is for learning and regression inspection. It does not validate private corpora, production relevance or business accuracy.

## Before you rely on it

Run the offline tests, then run them again with `--sdk`. Then, on a test setup, check that:

- the database starts and the index counts match your notes
- the model returns 4,096 numbers per passage
- the read-only role can't write
- a few real questions find the right notes, and their source files open
- the folders you left out are refused
- search still answers by keyword with the model off
- a real AI app can call all three tools

Have someone other than the builder do the last round. These example files promise nothing about uptime, speed or accuracy.
