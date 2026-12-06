# ukb

A local memory store for agents. It keeps its own copy of everything your agents write down, in one folder of plain text files, so any agent can hand memory in and any agent can ask for it. One SQLite file is built from that folder for search, and it can be deleted at any time. Python standard library only: no server, no model download, nothing sent anywhere.

## What it gives an agent

| Need | How |
|---|---|
| One place for every agent's memory | `ukb sync` copies new and changed files from each agent's own folder into the store |
| Nothing is lost | a changed note keeps its older version, and a note removed at its source is retired, never deleted |
| Recall | `ukb search` returns the best sections in their own words, each as `path:line` |
| Recall with no file access | `ukb search --full` prints each section whole |
| A map to load at the start of a session | `ukb index` writes `INDEX.md`, kept under the size an agent loads |
| Writing a fact down | `ukb remember` writes one checked record and never overwrites |
| Knowing when nothing fits | search says `weak match` and names the words that are in no file |
| Keeping the store clean | `ukb lint` |

## What is shared and what is yours

| Shared (this repository) | Yours (`local/`, ignored by git) |
|---|---|
| `ukb/`: the code | `ukb.toml`: the folders to copy from |
| `tests/`: the checks | `store/`: the current copy of every record |
| `eval/run.py`: scores retrieval on your own questions | `history/`: older versions, and notes removed at their source |
| `docs/DESIGN.md`: why it is built this way | `ukb.sqlite`: the index |
| `skill/SKILL.md`: instructions for an agent | `INDEX.md` and `index/`: the generated map |
| | `questions.json`: your test questions |

Nothing in the shared part holds a note, a name or a path of yours. To keep your data somewhere else, set `UKB_HOME` to a folder.

## Start

    python3 -m ukb init
    python3 -m ukb build
    python3 -m ukb search "why are our pull requests slow to merge"

It needs Python 3.11 or newer. `pip install -e .` gives the short command `ukb`.

`init` writes `local/ukb.toml`. List the folders your agents write in. Their files are copied into the store, and the folders themselves are never changed:

    [[root]]
    name = "notes"                # the origin: shown in results, and the folder name under store/
    path = "~/Documents/notes"
    glob = "**/*.md"              # the default
    agent = "my-agent"            # who writes there
    type = "reference"            # for files that have no header block

    [[root]]                      # a * gives one origin per matching folder, named after what the * matched
    path = "~/.claude/projects/*/memory"
    agent = "claude-code"

    [[root]]
    name = "notes-2024"
    path = "~/Documents/old-notes"
    status = "superseded"         # an old copy: kept, and left out of search unless asked for

Every command that reads the store runs a sync first, so an answer is never older than the folders this machine can read.

## How copies work

- **One way.** Files are copied from a root into `store/<origin>/`. An agent keeps writing in its own folder, and `ukb` never edits a copy.
- **A changed note keeps its past.** The copy it replaces moves to `history/`, named by the time it was written. One version is kept per record per day, the last one.
- **A removed note is retired.** When a file is gone from its root, its copy moves to `history/` and leaves search. `--all` still finds it.
- **A missing folder retires nothing.** If a root cannot be read, its copies stay as they are.
- **The file time is kept**, since it dates each version. Dot files are skipped. A file matched by two roots is copied for the first one only.
- **`ukb history NAME`** lists every kept version of a record, with the path of each.

## Records

A record is one text file. Each has a type, and the types fall into six tiers:

| Tier | Types | What it holds |
|---|---|---|
| profile | `user`, `feedback` | who the user is, and standing rules |
| knowledge | `project`, `reference`, `learning` | facts about the work, and lessons from it |
| procedure | `procedure` | how to do a thing, step by step |
| episode | `session` | what happened in one session, call or day |
| page | `page` | one compiled page per subject |
| source | `source` | raw text kept word for word: transcripts, logs, documents |

A curated record starts with a header block. One fact per file works best:

    ---
    name: short-slug
    description: one line that says when to read this record
    type: feedback
    source: where it came from (a person and a date, a link, a measurement)
    date: 2026-01-31
    status: live
    ---

- `status` is `live`, `superseded`, `removed` or `expired`. Only a live record is searched. `removed` is set by a sync, for a note that is gone from its root.
- `superseded_by` names the record that replaced it.
- Claude Code's own memory notes are read as they are: `type` under `metadata:` is found, and `modified` is used as the date.
- A file with no header takes its type and status from its root in `ukb.toml`, its date from its path or its file time, and its first heading as its description.
- A `source` record needs no header. Lines that a live transcriber resent are dropped in the index, never in a file.
- Link records with `[[name]]`. A link resolves inside its own origin.

## Commands

    ukb sync
    ukb build
    ukb search "words" [-k N] [--type T | --tier T] [--root R] [--since 2026-01-31] [--until D] [--all] [--full]
    ukb links NAME
    ukb history NAME
    ukb remember --type T --name N --description D --source S [--date D] [--file F]
    ukb retire NAME [--by OTHER]
    ukb index
    ukb lint

- `sync` copies what changed and says how many files were new, changed or removed at each origin. `build` does a sync and then rebuilds the index.
- `search` prints each hit as `score  path:line  [agent/origin] heading  (type, date)  found of asked words`, then a snippet. `--full` prints the whole section. `--all` includes records that were retired or removed.
- `links` shows what a record links to and what links to it. `history` lists its versions.
- `remember` reads the text from `--file` or standard input, writes `store/own/<type>/<name>.md`, and then lists the nearest existing records so a double can be caught. It refuses a name that exists.
- `retire` marks a record written by `remember` as replaced (`--by`) or as no longer true. A copied record is corrected in the folder it came from, and the next sync brings the correction in.
- `index` writes `INDEX.md` and one file per group under `index/`. The profile tier is shown in full while it fits; everything else is one line per group.
- `lint` reports roots with no folder, hand kept indexes (`MEMORY.md`) that drifted from their folder, links to records that are missing or were removed, and bad headers. It exits with 1 when it finds any. It also notes records with no description or source.

## Using it from an agent

1. Give the agent the home folder to read, or let it run `ukb`. Every hit points into that one folder. An agent that can open no file uses `ukb search --full`.
2. Load the map at the start of every session. In Claude Code, add one line to `CLAUDE.md`: `@/full/path/to/local/INDEX.md`.
3. Tell the agent when to search. `skill/SKILL.md` is a ready set of instructions: read the map first, search when no line fits, read the text itself, and write back with `remember` or by correcting the note where it lives.
4. Run `ukb index` after records change, for example from a hook at the end of a session.

## Check retrieval on your own questions

Copy `eval/questions.example.json` to `local/questions.json`, write 20 to 30 questions from your own history with the record that answers each, add a few questions that nothing in your store answers, then:

    python3 eval/run.py

It prints how often the right record lands in the top five for a plain keyword count and for search, how many retired records would have shown up, and how often search says so when the store has no answer.

## Tests

    python3 -m unittest discover -s tests
    python3 tests/break_one_line.py

Each test names the mistake it would catch. The second command proves it: it puts each mistake into a copy of the code, one at a time, and confirms that its test fails.

## What it does not do

| Left out | Why | Add it when |
|---|---|---|
| Taking memory from an agent on another machine | The store is one user's folder on one machine, and a sync reads folders, not the network | an agent that cannot be read has memory worth keeping: a `push` command, then an export per agent |
| Hiding records from one agent | Every reader of the home folder sees everything in it | before a second agent is given the store |
| Merging notes that say similar things | A rule that guesses loses facts; lint lists what an agent or the user should decide | never by rule; a compile step belongs in the agent |
| Vectors | On a store of 187 files they found nothing that the map and search missed, and they need a model download | the store is large, or your own questions show misses on reworded questions |
| An LLM that writes or rewrites memories | The agent that uses the store writes the record; the text stays the user's own and can be corrected | never inside the store |
| Several search legs fused together | One ranking scored higher than two or four fused legs on our test | a second kind of search, such as vectors, is added |
| A graph database | Links are one table; walking them from a hit found little and added many files | links carry a meaning such as "replaces" or "depends on" |
| Changed files only | A full sync and rebuild takes about 0.3 s for 240 records and their history | a rebuild takes more than a few seconds |
