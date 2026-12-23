<p align="center"><picture><source media="(max-width: 600px)" srcset="docs/banner-phone.png"><img src="docs/banner.png" width="100%" alt="ESTATE MEMORY. Did we settle on a printer? In a wall of drawers one has come out, and the card standing in it says: NO. March 3. The name on the drawer is the file it came from, decisions.md. Two more questions wait on keys: Spare key, and Backups."></picture></p>

**One memory for all my AI tools. It names the file it read.**

Every new chat forgot what we decided. So I built one place all my AI tools can ask. They get the passage with the file it came from. I set what goes in, what never does, and who can't change it. AI agents wrote the code. This is a copy you can run, with made-up notes in it.

[Try it in a minute](#try-it-in-a-minute) · [Setup guide](SETUP.md) · [All my builds](https://swaglordprime.github.io)

<a href="#try-it-in-a-minute"><picture><source media="(max-width: 600px)" srcset="docs/proof-phone.png"><img src="docs/proof.png" width="100%" alt="Estate Memory 42 of 42"></picture></a>

42 tests, and none needs a database. All pass, re-run December 23, 2026. What they can't show: this copy has [never run with a real model](#what-hasnt-been-tested).

## How it works

<picture><source media="(max-width: 600px)" srcset="docs/how-it-works-phone.png"><img src="docs/how-it-works.png" width="100%" alt="How it works. Notes: Plain Markdown files. Some folders never go in. Passages: Short. Each keeps its headings. Numbers: Made by an open model. Postgres: Finds by meaning and by word. One run can only delete so much. AI tool: Gets it with its file. Can't change the notes. The three rules in red are mine: some folders never go in, one run can only delete so much, the AI tool can't change the notes."></picture>

The words in red are my rules.

- **Some folders never go in.** [One file](memory-exclude.txt) lists them. Without it, the indexer and the server refuse to run.
- **Deletes are capped.** If more than five notes or 10% of the index vanish at once, whichever is larger, it says so and deletes nothing.
- **AI tools can read it, not change it.** They sign in to the database with a read-only role.
- **Two searches at once.** Meaning and keywords count together, and recent notes get a small push. If the model is off, it still finds by keyword.
- **Three tools for any AI app:** search, read a document, and stats. They're served over MCP, the standard plug for this.

## Try it in a minute

You need Git and Python 3.10 or newer. This part installs nothing and needs no database.

```bash
git clone https://github.com/SwagLordPrime/estate-memory
cd estate-memory
python3 tests/run_offline.py
python3 show_passages.py sample_corpus/notes/decisions.md
```

The third line runs the 42 tests, with the network blocked before any project code loads. The last one cuts a note into passages the way the indexer does. Here are three of them:

```text
[2026-03-03 Label printer > Decision]
No. We settled it: no label printer. The paper labels stay.

[2026-06-01 Early backup arrangement > Retention]
Backups stay for 7 days. Then they are gone.

[2026-09-01 Updated backup arrangement > Retention]
Backups stay for 14 days. Then they are gone.
```

7 days or 14? Only the headings say which one is current, so every passage carries them.

To search for real you also need Docker and a local model through Ollama. The [setup guide](SETUP.md) has every step.

## What hasn't been tested

This copy has never run with a real model or from a real AI app. The rest of the chain last ran on December 23, 2026: the indexer, a real Postgres and the server with a test client, with a [stand-in](tests/stand_in_model.py) for the model. It left out the note it should, and the right passage came first for all three sample questions: “Did we settle on a printer?”, “Where's the spare key?” and “How long do backups stay?” The [setup guide](SETUP.md#what-has-been-checked) lists what's still open.

## How it was made

About 1,400 lines of Python. Only the server needs a package installed.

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

## What went wrong

For four nights in October it never finished reading my notes. One setting pointed at a folder it couldn't open. Fixed. That was in my private original.

## About this copy

My addresses and folders became settings you fill in, and the notes are made up. One test for a private piece was left out. Refusing to run without the list of folders to leave out was added here.
