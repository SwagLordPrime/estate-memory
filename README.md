<h1><img src="docs/banner.png" width="100%" alt="Estate Memory. It always names its source. A round green television shows a magnifying glass over one lit note. A big black cat lies on the name."></h1>

**One searchable memory for my AI tools.** It searches a folder of Markdown notes by meaning and by keyword, and names the source file every time.

Every new chat used to start cold, so settled questions got argued again. I set what goes in, what never does, and who can't write. AI agents wrote the code. This is a portable copy of it, with a made-up set of notes to try.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/how-it-works-dark.svg">
  <img src="docs/how-it-works-light.svg" width="100%" alt="Your notes are cut into passages that keep their headings, turned into numbers by an open model, stored in Postgres, and served through an MCP server to any AI tool, which gets an answer with its source file. Three rules: some folders never go in, readers can't write, and one run can only delete so much.">
</picture>

*The words in red are my rules.*

[Setup guide](SETUP.md) · [My other builds](https://swaglordprime.github.io)

## Try it in a minute

You need Git and Python 3.10 or newer. This part installs nothing and needs no database.

```bash
git clone https://github.com/SwagLordPrime/estate-memory
cd estate-memory
python3 tests/run_offline.py
python3 show_passages.py sample_corpus/notes/decisions.md
```

`run_offline.py` runs 42 tests, with the network blocked before any project code loads. `show_passages.py` cuts one note into passages the way the indexer does. Here are two of them:

```text
[2026-06-01 Early backup arrangement > Retention]
The workshop keeps a backup for seven days before rotation.

[2026-09-01 Updated backup arrangement > Retention]
The workshop keeps a backup for fourteen days before rotation.
```

Seven days or fourteen? Only the headings say which one is current, so every passage carries them.

To search for real you also need Docker and a local model through Ollama. The [setup guide](SETUP.md) has every step.

## What it does

- **Two searches at once.** Meaning and keywords count together, and recent notes get a small push. If the model is off, the server falls back to keywords.
- **Three tools for any AI client:** search, read a document, and stats. They're served over MCP, the standard plug for this.
- **Readers can't write.** They sign in to the database with a read-only role.
- **Some folders never go in.** [One file](memory-exclude.txt) lists them. Without it, the indexer and the server refuse to run.
- **Deletes are capped.** If more than five notes or 10% of the index vanish at once, whichever is larger, it reports that and deletes nothing.

## How it was made

<table>
<tr><th align="left">I set</th><td>What goes in, what never does, and who can't write</td></tr>
<tr><th align="left">Agents wrote</th><td>The indexer, the search and the server: about 1,400 lines of Python. Only the server needs a package installed</td></tr>
<tr><th align="left">Checked by</th><td>42 tests that need no database. All pass, run again 2026-12-22</td></tr>
</table>

## What went wrong

**For four nights in October the index never finished.** In the private original, the model app was pointed at a folder it refused to open. Correcting one setting fixed it.

## What hasn't been tested

This public copy has never run with a real model or from a real AI app. On 2026-12-22 the rest of the chain ran once: the indexer, a real Postgres and the server with a test client, with a [stand-in](tests/stand_in_model.py) for the model. It left out the note it should, and found the right passage for all three sample questions. The [setup guide](SETUP.md#what-has-been-checked) lists what's still open.

## About this copy

My addresses and folders became settings you fill in. The notes are fictional. One test for a private piece was left out. Refusing to run without the list of folders to leave out was added here.

<details>
<summary><b>What's in each file</b></summary>

| File | What it does |
|---|---|
| `memory_indexer.py` | Reads the notes, cuts them up and fills the database |
| `memory_mcp.py` | The server an AI client connects to |
| `ask.py` | The same search from a command line |
| `show_passages.py` | Shows how one note gets cut up. Needs nothing |
| `memory_index_check.py` | Says how fresh the index is |
| `recall_check.py` | Asks known questions and shows whether the right note came back |
| `memory_config.py` | The settings the others share |
| `sql/` | The read-only role, and a check that it can't delete |
| `systemd/`, `docker-compose.yml` | Example service files and a database |
| `sample_corpus/` | Five made-up notes. One is there to be left out |

Settings and service notes are in [DEPLOY.md](DEPLOY.md), history in [CHANGELOG.md](CHANGELOG.md). [MIT license](LICENSE).

</details>
