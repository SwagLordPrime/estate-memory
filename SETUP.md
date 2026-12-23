# Setting up Estate Memory

The full guide: what was checked and what wasn't, a real database and model, connecting a client, and the known limits. The [front page](README.md) has the short version.

## What has been checked

- **Run and passed:** the 42 offline tests, with and without the MCP package (2.2.0), on 2026-12-23.
- **Run twice, last on 2026-12-23:** the indexer, Postgres 16, the read-only role, the search, and the server with a test client, all with a [stand-in](tests/stand_in_model.py) for the model.
- **Never run for this copy:** a real model, a real AI app, Docker, the Linux service files.
- **Worth knowing:** the model must return 4,096 numbers per passage. The indexer checks every one.

The server is the only part that needs a package installed: the MCP SDK, pinned in `requirements.txt`. [Official SDK](https://py.sdk.modelcontextprotocol.io/), [pinned release](https://pypi.org/project/mcp/2.2.0/)

## Quickstart on Linux or macOS

Use a new clone and the isolated example database. Install Docker with Compose and Python 3.10 or newer. Install Ollama and a model yourself. None comes with this. To try the rest first, `python3 tests/stand_in_model.py 11434` answers in the model's place, by matching words only.

### Install dependencies and check the code

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python tests/run_offline.py
python tests/run_offline.py --sdk
```

The third line downloads packages. Both test runs block the network before they load any project code. Each one should end in OK, and the second should also print `REAL SDK import: mcp 2.2.0`. The first run uses a stand-in for the MCP package, so it doesn't prove the second.

### Configure this shell

Python does not automatically load .env.example. That file lists the settings; the following explicit exports configure the processes launched by this shell. Run this block from the repository root.

```bash
export OLLAMA_URL=http://127.0.0.1:11434
export EMBED_MODEL=qwen3-embedding:8b
export MEMORY_CORPUS="$PWD/sample_corpus"
export MEMORY_CANON=
export MEMORY_EXCLUDE_FILE="$PWD/memory-exclude.txt"
export MEMORY_RUN_MARKER="$PWD/indexer_run.json"
export MEMORY_DB_NAME=memory
export MEMORY_DB_USER=memory_ro
export MEMORY_DB_PORT=5433
export MEMORY_MCP_HOST=127.0.0.1
export MEMORY_MCP_PORT=8765
# Enter a new value for this isolated local database.
read -r -s -p "Local demo database credential: " POSTGRES_PASSWORD
export POSTGRES_PASSWORD
printf '\n'
```

The model name above is the original project's example setting; verify its output dimension in your installation. Keep the list of folders to leave out: without it the indexer and the server refuse to run. A required setting that is not set stops the script that needs it and names the setting.

For PowerShell, use process environment assignments such as `$env:MEMORY_CORPUS = (Join-Path $PWD 'sample_corpus')` and the equivalent settings above. Activate `.venv\Scripts\Activate.ps1` after creating the environment. Shell redirection examples below use Bash; on Windows, use WSL or pass SQL through a byte-preserving input method.

### Initialize and inspect the sample

```bash
docker compose up -d db
docker compose exec -T db pg_isready -U memory -d memory
MEMORY_DB_USER=memory python memory_indexer.py --full
docker compose exec -T db psql -U memory -d memory -v ON_ERROR_STOP=1 < sql/memory_ro.sql
docker compose exec -T db psql -U memory_ro -d memory -v ON_ERROR_STOP=1 < sql/memory_ro_check.sql
python ask.py "How long do backups stay?"
python memory_index_check.py
python recall_check.py
```

**What you should see** (seen twice, without Docker and with the stand-in model): the database becomes ready; indexing reports **four** allowed documents from **five** fictional files; the excluded note is absent. The role-creation script is a one-time step. The role check must show a count, then a permission-denied error with a nonzero exit. A successful DELETE means the role check failed, even if it matched no rows.

Search should return passages with source paths and breadcrumbs. The first one should come from `runbooks/backups.md` and say 14 days. An older note says 7, and it has to stand below. The recall check asks **three** made-up questions: this one, “Did we settle on a printer?” and “Where's the spare key?” It is a demonstration, not an accuracy benchmark. The two diagnostic scripts print results for a human and do not reliably signal a bad result through their exit code. Inspect the report itself.

Connection refusal, a vector-size mismatch, an unfinished run marker, a missing expected source, or successful restricted writes mean something is wrong.

### Start the MCP reader

Keep the reader environment configured with MEMORY_DB_USER=memory_ro:

```bash
python memory_mcp.py
```

Expected: a Streamable HTTP listener at `http://127.0.0.1:8765/mcp`. If it stops at once, the last line says why; an HTTP response alone is not a successful MCP handshake. Connect a client and exercise all the tools before accepting the integration.

The reader exposes memory_search, memory_read_doc and memory_stats. memory_search combines meaning and keywords, returns source labels, and can fall back to keywords if embeddings are unavailable. memory_read_doc requires an indexed, allowed Markdown path and limits returned text. memory_stats does not need an embedding request.

## Connect a client

These examples follow the official documentation. Only a test client has been connected to this copy, not these apps.

For a Codex client on the same machine, add this table to its configuration:

```toml
[mcp_servers.estate_memory]
url = "http://127.0.0.1:8765/mcp"
tool_timeout_sec = 720
```

The timeout allows the existing long embedding timeout and optional retry behavior to be visible during evaluation. See the runtime timeout discussion in DEPLOY.md before choosing an operational value. Restart the client and inspect its MCP status; then request a sample search. [Official Codex configuration](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)

For Claude Code on the same machine:

```bash
claude mcp add --transport http estate-memory http://127.0.0.1:8765/mcp
claude mcp get estate-memory
```

“Added” only means the setting was saved. Ask Claude Code to search your notes to see that it works. [Official Claude Code instructions](https://code.claude.com/docs/en/mcp)

For Claude Desktop, let the app start its own copy of the server. Replace each example path. It does not use the HTTP listener.

```json
{
  "mcpServers": {
    "estate-memory": {
      "command": "/absolute/path/to/repo/.venv/bin/python",
      "args": ["/absolute/path/to/repo/memory_mcp.py", "--stdio"],
      "env": {
        "OLLAMA_URL": "http://127.0.0.1:11434",
        "EMBED_MODEL": "qwen3-embedding:8b",
        "MEMORY_CORPUS": "/absolute/path/to/repo/sample_corpus",
        "MEMORY_EXCLUDE_FILE": "/absolute/path/to/repo/memory-exclude.txt",
        "MEMORY_DB_NAME": "memory",
        "MEMORY_DB_USER": "memory_ro"
      }
    }
  }
}
```

On Windows, use the full path to `.venv\Scripts\python.exe` and Windows paths. The desktop process does not inherit arbitrary exports from your terminal; pass required settings in its env map. Fully quit and reopen the client after changing its configuration. [Official SDK host configuration](https://py.sdk.modelcontextprotocol.io/get-started/real-host/)

## Boundaries and known limits

- The direct HTTP launcher requires a loopback bind and keeps DNS-rebinding checks enabled. It has no application login layer; use only a trusted local environment unless you separately provide authenticated access.
- A configured optional root is indexed under canon/. Leaving MEMORY_CANON empty disables it. A configured but missing root blocks scanning and purging.
- Rules in the list of folders to leave out can only take things out. If the list is missing, unreadable or empty, the indexer and the server refuse to run, and each of the server's tools refuses too. To leave nothing out, the list has to say so: one line that reads `NOTHING`.
- The MCP reader checks canonical paths and database membership. Its source reads return the current file, which can be newer than indexed passages. The CLI is an operator diagnostic and does not apply the MCP reader's document-path filter; do not expose it as an equivalent access boundary.
- The CLI requires embeddings. Keyword-only degradation belongs to the MCP reader. Both use the existing fusion and recency approach; they are not identical implementations.
- Only a configured MEMORY_WAKE_CMD can perform a wake action, and wake=False forbids it. No hook is supplied.
- A purge is guarded by the larger of **five** documents or **10 percent** of the index per run. A larger disappearance is reported without deletion unless the operator explicitly requests --purge-all.
- Vector retrieval uses an exact distance sort; this package does not add an approximate vector index or claim a capacity multiplier.

Configuration, role assumptions, service examples and upgrade notes are in [DEPLOY.md](DEPLOY.md). Component history is in [CHANGELOG.md](CHANGELOG.md). The [MIT license](LICENSE) covers this package.
