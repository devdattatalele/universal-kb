# ukb

**One memory for all your agents.** `ukb` keeps a copy of everything your agents write down, in one folder of plain text files on your own machine. Any agent can ask it a question and get the original words back, with the file and the line they came from. Nothing is rewritten by a model, and nothing is ever deleted.

It is a small Python program with no dependencies: no server, no model download, nothing sent anywhere.

## The core idea

Most agents now keep some kind of memory, and each keeps it in its own place and in its own shape. A coding agent writes notes into a hidden folder per project. Another tool keeps a wiki. A third has one long rules file. A meeting tool saves transcripts. Over time three things go wrong with that:

- **Memory is scattered.** What one agent learned, another cannot see. An agent working in one project often has no permission to read the folder where another project's notes live.
- **Memory gets pruned.** Agents tidy their own notes to stay inside a size limit, and what they drop is gone. In the backups of one project's memory folder over eleven weeks, 11 of 84 notes had been removed, and 5 of those were still linked from notes that remained.
- **There is no one place to ask.** Finding "what did we decide about this" means knowing which agent knew it, and where that agent kept it.

The usual answer is a memory service: a server that runs a language model over every conversation, pulls out facts, and stores its own wording of them. That has costs of its own. A fact can be hard to correct, because the service goes on recalling the old wording beside the new one. What comes back is the service's rewrite, not what was said. And it tends to return its best guesses even when it holds nothing on the subject.

`ukb` takes the other road. It does not try to understand your memory. It keeps it:

- **It copies, it does not rewrite.** Each agent goes on writing where it always did. `ukb` copies those files into one folder that it owns, word for word.
- **It never deletes.** When a note changes, the older version is kept. When an agent removes a note, the copy is retired and stays on disk.
- **It answers with the original text.** A search returns the section of a file that matches, with its path and line, so every answer can be checked.
- **It says when it has nothing.** A weak result is labelled as weak.

The agent that reads a memory decides what it means. The store's job is to make sure the memory is still there, can be found, and is what was written.

## Architecture

There are three layers.

**The sources** are the folders your agents already write in. `ukb` reads them and never changes them. You list them in one small file, `ukb.toml`.

**The store** is one folder that `ukb` owns. `store/` holds the current copy of every record, in a subfolder per origin. `history/` holds every version that a change replaced, and every note that was removed where it came from. These two folders are the truth: back them up and you have everything.

**The index and the map** are derived. `ukb.sqlite` is a full text index built from the store, and `INDEX.md` is a short table of contents that an agent can load at the start of a session. Both can be deleted, and both are rebuilt in well under a second.

```
 where your agents write            what ukb owns                          what an agent asks
 (never changed)

 ~/.claude/projects/*/memory ─┐
 ~/wiki                       ├─ sync ─▶  store/<origin>/...    current copies ─┐
 ~/project/AGENTS.md          │           history/<origin>/...  older copies   ─┼─▶  search, history, lint
 ~/logs                      ─┘                                                 │
                                          ukb.sqlite   the index, rebuilt at will ┘
                                          INDEX.md     the map an agent loads first
```

A record is one file. Records fall into six tiers, by a `type` word in their header:

| Tier | Types | What it holds |
|---|---|---|
| profile | `user`, `feedback` | who the user is, and standing rules |
| knowledge | `project`, `reference`, `learning` | facts about the work, and lessons from it |
| procedure | `procedure` | how to do a thing, step by step |
| episode | `session` | what happened in one session, call or day |
| page | `page` | one compiled page per subject |
| source | `source` | raw text kept word for word: transcripts, logs, documents |

These are the kinds of memory that hosted memory services keep in separate stores. Here they are files in one folder, told apart by one word, and that word is optional.

## Try it in two minutes

The repository comes with four small folders, each kept the way a different tool would keep it: an agent's memory folder with a header on every note, a wiki with its own index page, a single rules file, and raw logs. It needs Python 3.11 or newer.

    git clone https://github.com/devdattatalele/universal-kb
    cd universal-kb
    python3 -m ukb init
    cp examples/ukb.toml local/ukb.toml
    python3 -m ukb build

```
agent-memory: 3 new, 0 changed, 0 removed at the source
wiki: 3 new, 0 changed, 0 removed at the source
rules: 1 new, 0 changed, 0 removed at the source
logs: 2 new, 0 changed, 0 removed at the source
copied into /path/to/universal-kb/local/store
9 live records, 10 sections, 40 KB index at /path/to/universal-kb/local/ukb.sqlite
  agent-memory: 3 live
  logs: 2 live
  rules: 1 live
  wiki: 3 live
```

Ask it something:

    python3 -m ukb search "which port does the dashboard run on" -k 1

```
  8.3  /path/to/universal-kb/local/store/agent-memory/project_dashboard.md:7  [coding-agent/agent-memory]   (project, 2026-12-06)  3 of 3 words
       The [dashboard] [runs] on [port] 3001. **Why:** the API took [port] 3000 in January, and two services on one [port] failed at start. ...
```

Read the first line from left to right: the score, the file and line to open, the agent and origin the record came from, the heading of the section, its type and date, and how many of the question's words the section holds. The second line is a snippet. The answer is in the file.

Ask something the store knows nothing about:

    python3 -m ukb search "what is the capital of France"

```
weak match: no section holds half of what the question asks
in no file: capital, france
```

Now change a note where it lives, the way an agent would. Edit `examples/agent-memory/project_dashboard.md` so that it says port 3002, and search again. The store has the new text, and the old one is kept:

    python3 -m ukb history project-dashboard

```
[agent-memory] project-dashboard  live        2026-12-06      195 bytes  /path/to/universal-kb/local/store/agent-memory/project_dashboard.md
[agent-memory] project-dashboard  superseded  2026-12-06      359 bytes  /path/to/universal-kb/local/history/agent-memory/project_dashboard.md/2026-12-06T085307Z-12f901ee.md
```

Then delete `examples/wiki/uploads.md`, as an agent pruning its notes would. The note leaves search, and nothing is lost:

    python3 -m ukb search "failed upload" --all -k 1

```
  3.5  /path/to/universal-kb/local/history/wiki/uploads.md/2026-12-06T085307Z-68443417.md:1  [wiki-keeper/wiki] Uploads  (reference, 2026-12-06, removed)  2 of 2 words
```

`git checkout examples` puts the two example files back.

## Operations

### Sync

    ukb sync

Sync brings the store up to date with every folder in `ukb.toml`. Every other command that reads the store runs a sync first, so an answer is never older than the folders this machine can read, and you rarely call it yourself.

- **New and changed files are copied**, with their file time. The file time is what dates a version.
- **A changed note keeps its past.** The copy it replaces moves to `history/`, named by the time it was written. One version is kept per record per day, the last one, so a file that is rewritten all day does not fill the disk with drafts.
- **A removed note is retired.** When a file is gone from its folder, its copy moves to `history/` with the status `removed`. It leaves search, and `--all` still finds it.
- **A folder that cannot be read retires nothing.** An unplugged drive or a mistyped path leaves the copies as they are.
- **Copies flow one way.** `ukb` never writes to a source and never edits a copy. To correct a note, correct it where it lives. The next sync brings the correction in and keeps the version it replaces.
- Dot files are skipped. A file matched by two roots is copied for the first one only.

### Search

    ukb search "words" [-k N] [--type T | --tier T] [--root R] [--since 2026-01-31] [--until D] [--all] [--full]

How it finds things:

- Every file is cut into **sections**: at each markdown heading, and then every 1,500 characters at a line end. A hit is a section, not a whole file, so a long file gives back only the part that matters.
- Sections are ranked with **BM25**, the standard keyword ranking, by SQLite's own full text engine. Any word of the question may match. A section that holds more of the words, and rarer ones, ranks higher. Words are stemmed, so `retried` finds `retry`.
- A match in a record's **name, description or tags** counts three times, and a match in a **heading** twice.
- At most two sections of one file come back, so one long file cannot fill the results.
- Only **live** records are searched. A record that was superseded, removed or expired comes back only with `--all`, and says so.

Narrow a search with `--type` (a built in type, or any type word your own notes use), `--tier`, `--root` (one origin), and `--since` or `--until` (a date). `--full` prints each section whole in place of the snippet, for an agent that can run a command and cannot open a file.

**When nothing fits.** Search prints `weak match` when no returned section holds half of what the question asks, where every word counts for one and a rare word for more. It prints `in no file:` with the words of the question that appear nowhere in the store. This is a warning and not a filter. It catches a question far from your subjects, and it passes one that only shares words with your notes. So the text of a hit always has to be read.

### History

    ukb history NAME

Lists every kept version of a record, newest first, with the date, the size and the path of each. Older versions are not searched: they are opened from here.

### The map

    ukb index

Writes `INDEX.md`, a table of contents meant to be loaded at the start of every session, and one file per group under `index/`. From the examples:

```
# Memory index

Generated by `ukb index`. Edits here are lost: change the record and run it again.
8 live records in 6 groups. When no line here fits the question, run `ukb search "words"`.

## Profile: who the user is, and standing rules

- [feedback-units](</path/to/universal-kb/local/store/agent-memory/feedback_units.md>), 2026-12-06: State the unit with every number, after a timeout was read as seconds

## Groups

- [agent-memory, knowledge: 1 record](</path/to/universal-kb/local/index/agent-memory-knowledge.md>)
- [logs, source: 2 records](</path/to/universal-kb/local/index/logs-source.md>)
- [wiki, knowledge: 2 records](</path/to/universal-kb/local/index/wiki-knowledge.md>)
  ...
```

Each line is a record's name, its date, and its own description. Because the map is written from the records, a record cannot be missing from it and it cannot point at a file that is gone. The profile tier is shown in full while the file stays under the size an agent loads (200 lines or 25 KB, the limit Claude Code puts on a memory index). Everything else is one line per group.

An agent that reads a good map often does not need to search at all. In one test a fresh agent that saw only the generated map picked the right record for 35 of 35 questions, and named nothing for all 12 questions that had no answer. If you already keep an index by hand and like it, keep it. The generated map covers what your own index does not.

### Writing back

Most of the time an agent writes in its own folder, and the next sync brings the note in. For an agent that has no folder of its own:

    ukb remember --type project --name backup-retention \
        --description "How long a backup is kept" \
        --source "decided in the ops review, 2026-02-03" --file note.md

```
wrote /path/to/universal-kb/local/store/own/project/backup-retention.md
check these for overlap; correct or retire one if it says the same thing:
  5.6  /path/to/universal-kb/local/store/wiki/backups.md:8  [wiki-keeper/wiki]   (concept, 2026-02-01)  3 of 3 words
```

`remember` checks the header, refuses a name that already exists, and then lists the nearest records already in the store, so a double is caught at the moment it is written. The text comes from `--file` or from standard input.

    ukb retire NAME [--by OTHER]

`retire` marks a record written by `remember` as replaced by another record, or as no longer true. Its text stays on disk and it leaves search. A copied record is not retired here: it is corrected in the folder it came from.

### Lint

    ukb lint

Reports what a search would never show: roots whose folder is missing, an index page kept by hand that has drifted from its folder, `[[links]]` to a record that is missing or was removed, and bad headers. It exits with 1 when it finds any, so it can run in a hook. It also notes, without counting them as faults, records with no description, type words outside the built in ones, and the same file kept in two places.

### Links

    ukb links NAME

Shows what a record links to and what links to it.

## Bring your own structure

Not everyone keeps memory the same way, and `ukb` does not ask you to change how you keep yours. It needs one thing: **text files in a folder**. Everything else is optional, and is used when it is there.

| If a note has | `ukb` uses it as |
|---|---|
| a header block between two `---` lines | the fields below; a note with no header is fine |
| `name` | the record's name; without it, the file name |
| `description` or `summary` | the line shown in the map, and searched at three times the weight |
| `title`, or else the first heading | what stands in when there is no description |
| `tags` | searched at three times the weight |
| `type` (also when nested under `metadata:`) | a filter; the nine built in words also set the tier |
| `date`, `updated` or `modified` | the record's date; without them a date in the file's path, then `created`, then the file time |
| `status`, `superseded_by` | whether the record is searched |

Some things worth knowing when your notes are kept another way:

- **Your own type words work.** A note with `type: meeting` or `type: concept` is searched like any other and can be filtered with `--type meeting`. Only the nine built in words have a tier; any other word counts as knowledge in the map.
- **No header at all is fine.** The root can give a type for the whole folder. The first heading stands in for the description, and the file time for the date.
- **Your own index page.** If a folder has a page that lists the others by hand, name it with `index = "index.md"`. It is then linted against its folder and is not searched, so it does not come back in place of the page it points to. `MEMORY.md` is treated this way without being named.
- **Links.** `[[name]]` links are resolved inside one origin, by record name or by file name, and lint reports the ones that point at nothing. Ordinary markdown links are not checked.
- **Raw logs and transcripts.** Give the folder `type = "source"`. The files are kept word for word. One cleaning is done, in the index only: when a live transcriber has resent a growing line (`[0:09] me: Yes. We can` and then `[0:14] me: Yes. We can move the export.`), the last version is the one that is searched.
- **Other file types.** Any text file can be a record: set `glob`. Sections are cut at markdown headings, so a file with none is cut by size alone. It does not read inside a file that is not text, such as a PDF, so keep those out of the `glob`.
- **One folder per project.** A `*` in a path gives one origin per matching folder.

A few ways to list a folder in `ukb.toml`:

    [[root]]                      # Claude Code memory: one origin per project, each with its MEMORY.md
    path = "~/.claude/projects/*/memory"
    agent = "claude-code"

    [[root]]                      # a wiki or a vault, with links between pages and its own index page
    name = "wiki"
    path = "~/wiki"
    index = "index.md"

    [[root]]                      # one rules file
    name = "rules"
    path = "~/project"
    glob = "AGENTS.md"
    type = "procedure"

    [[root]]                      # call transcripts and other raw logs
    name = "calls"
    path = "~/logs/calls"
    glob = "**/*.txt"
    type = "source"

    [[root]]                      # an old copy of some notes: kept, and left out of search unless asked for
    name = "notes-2024"
    path = "~/Documents/old-notes"
    status = "superseded"

`name` is the origin: it is shown in results and is the folder name under `store/`. `agent` says who writes there and is shown with it. A path that does not start with `/` or `~` is taken from the folder `ukb.toml` is in.

## Using it from an agent

An agent needs one of three things, from most access to least:

1. **Run `ukb` and read files.** The usual case for a coding agent. It searches, then opens the file at the line it is given.
2. **Run `ukb` only.** `ukb search --full` prints the text, so no file has to be opened.
3. **Read one folder.** With no command at all, an agent that can read the home folder can load `INDEX.md` and open the records it lists, once something else has run `ukb index`. Every path points inside that one folder, so one permission covers it.

To set it up for Claude Code:

1. Load the map at the start of every session by adding one line to `CLAUDE.md`: `@/full/path/to/local/INDEX.md`.
2. Tell the agent when to search. `skill/SKILL.md` is a ready set of instructions: read the map first, search when no line fits, read the text itself, and write back in the same session.
3. Run `ukb index` after records change, for example from a hook at the end of a session.

## Why this works

The design follows measurements, and `docs/DESIGN.md` has all of them. The short version:

- **Keyword search over sections finds the right note.** On three stores of one user's real notes, `ukb search` put the right record in the top five for 24 of 30, 29 of 35 and 35 of 43 questions. A plain keyword count per file managed 21, 22 and 26.
- **A map plus search covers almost everything.** On the first store, index lines read by an agent and search together missed 1 question in 30.
- **A model did not help.** A local embedding model found nothing that the map and search together had missed, and a reranker took 26 seconds a question for no gain.
- **More search legs did not help.** Fusing two or four separate rankings scored lower than one ranking.
- **Old copies stay out.** With retired records left in, 40 of 175 top five places held a stale copy. With them left out, none did.
- **Outside results point the same way.** A study of nine memory systems found that an agent managing flat text files had the best rank across five kinds of task (arXiv 2606.04315). MemoryAgentBench scored plain BM25 at 41.5 and two services that extract facts with a model at 21.1 and 20.6 (arXiv 2507.05257).

The questions were written by the person who built the tool, knowing the notes. Read the scores as direction, and score it on your own questions before you trust it.

## What it does not do

| Left out | Why | Add it when |
|---|---|---|
| Taking memory from an agent on another machine | The store is one user's folder on one machine, and a sync reads folders, not the network | an agent that cannot be read has memory worth keeping: a `push` command, then an export per agent |
| Hiding records from one agent | Every reader of the home folder sees everything in it | before a second agent is given the store |
| Merging notes that say similar things | A rule that guesses loses facts; `remember` and lint show what an agent or the user should decide | never by rule; a compile step belongs in the agent |
| Vectors | On a store of 187 files they found nothing that the map and search missed, and they need a model download | the store is large, or your own questions show misses on reworded questions |
| An LLM that writes or rewrites memories | The agent that uses the store writes the record; the text stays the user's own and can be corrected | never inside the store |
| A graph database | Links are one table; walking them from a hit found little and added many files | links carry a meaning such as "replaces" or "depends on" |
| Rebuilding changed files only | A full sync and rebuild takes about 0.3 s for 240 records and their history | a rebuild takes more than a few seconds |

Reworded questions are its weak spot: every miss in the tests was a question asked in words the note does not use. An agent should search again in the words the note would use.

## The repository

| Path | What it is |
|---|---|
| `ukb/` | the code: `store.py` (the file store and the record format), `sync.py` (copying in), `index.py`, `search.py`, `tree.py` (the map), `lint.py`, `cli.py` |
| `examples/` | four small folders kept four ways, and a `ukb.toml` that reads them |
| `tests/` | the checks, and a script that proves they can fail |
| `eval/` | a scorer for retrieval on your own questions |
| `docs/DESIGN.md` | why it is built this way, with every measurement |
| `skill/SKILL.md` | instructions for an agent |
| `local/` | yours, and ignored by git: `ukb.toml`, `store/`, `history/`, the index, the map, your test questions |

Nothing in the shared part holds a note, a name or a path of yours. To keep your data somewhere else, set `UKB_HOME` to a folder. `pip install -e .` gives the short command `ukb`.

**Tests.**

    python3 -m unittest discover -s tests
    python3 tests/break_one_line.py

Each test names the mistake it would catch. The second command proves it: it puts each mistake into a copy of the code, one at a time, and confirms that its test fails.

**Score it on your own questions.** Copy `eval/questions.example.json` to `local/questions.json`, write 20 to 30 questions from your own history with the record that answers each, add a few that nothing in your store answers, then run:

    python3 eval/run.py

It prints how often the right record lands in the top five for a plain keyword count and for search, how many retired records would have shown up, and how often search says so when the store has no answer.
