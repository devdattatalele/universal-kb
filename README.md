# ukb

A local memory store for agents. Your notes stay plain text files on your machine. One SQLite file is built from them for search, and it can be deleted at any time. Python standard library only: no server, no model download, nothing sent anywhere.

## What it gives an agent

| Need | How |
|---|---|
| Recall | `ukb search` returns the best sections in their own words, each as `path:line` |
| A map to load at the start of a session | `ukb index` writes `INDEX.md`, kept under the size an agent loads |
| Writing a fact down | `ukb remember` writes one checked record and never overwrites |
| Correcting a fact | edit the file in place, or `ukb retire` the old record: it stays on disk and leaves search |
| Knowing when nothing fits | search says `weak match` and names the words that are in no file |
| Keeping the store clean | `ukb lint` |

## What is shared and what is yours

| Shared (this repository) | Yours (`local/`, ignored by git) |
|---|---|
| `ukb/`: the code | `ukb.toml`: the folders to read |
| `tests/`: the checks | `store/`: records written by `ukb remember` |
| `eval/run.py`: scores retrieval on your own questions | `ukb.sqlite`: the index |
| `docs/DESIGN.md`: why it is built this way | `INDEX.md` and `index/`: the generated map |
| `skill/SKILL.md`: instructions for an agent | `questions.json`: your test questions |

Nothing in the shared part holds a note, a name or a path of yours. To keep your data somewhere else, set `UKB_HOME` to a folder.

## Start

    python3 -m ukb init
    python3 -m ukb build
    python3 -m ukb search "why are our pull requests slow to merge"

It needs Python 3.11 or newer. `pip install -e .` gives the short command `ukb`.

`init` writes `local/ukb.toml`. List the folders to read there. They are read in place and never changed:

    [[root]]
    name = "notes"                # shown in results and in the index
    path = "~/Documents/notes"
    glob = "**/*.md"              # the default
    type = "reference"            # for files that have no header block

    [[root]]                      # a * gives one root per matching folder, named after what the * matched
    path = "~/.claude/projects/*/memory"

    [[root]]
    name = "notes-2024"
    path = "~/Documents/old-notes"
    status = "superseded"         # an old copy: kept, and left out of search unless asked for

`search`, `index` and `lint` rebuild the index by themselves when a file or `ukb.toml` has changed, so they never answer from an old one.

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

- `status` is `live`, `superseded` or `expired`. A record that is not live stays on disk and is left out of search.
- `superseded_by` names the record that replaced it.
- Claude Code's own memory notes are read as they are: `type` under `metadata:` is found, and `modified` is used as the date.
- A file with no header takes its type and status from its root in `ukb.toml`, its date from its path or its last change, and its first heading as its description.
- A `source` record needs no header. Lines that a live transcriber resent are dropped in the index, never in the file.
- Link records with `[[name]]`. A link resolves inside its own root.

## Commands

    ukb search "words" [-k N] [--type T | --tier T] [--root R] [--since 2026-01-31] [--until D] [--all]
    ukb links NAME
    ukb remember --type T --name N --description D --source S [--date D] [--file F]
    ukb retire NAME [--by OTHER]
    ukb index
    ukb lint
    ukb build

- `search` prints each hit as `score  path:line  [root] heading  (type, date)  found of asked words`, then a snippet. Open the file at that line for the full text. `--all` includes records that were retired.
- `links` shows what a record links to and what links to it.
- `remember` reads the text from `--file` or standard input, writes `local/store/<type>/<name>.md`, and then lists the nearest existing records so a double can be caught. It refuses a name that exists.
- `retire` marks a record written by `remember` as replaced (`--by`) or as no longer true. Records in other roots are corrected in their own files, by hand or by the agent that owns them.
- `index` writes `local/INDEX.md` and one file per group under `local/index/`. The profile tier is shown in full while it fits; everything else is one line per group.
- `lint` reports roots with no folder, hand kept indexes (`MEMORY.md`) that drifted from their folder, dead links and bad headers, and exits with 1 when it finds any. It also notes records with no description or source.

## Using it from an agent

1. Load the map at the start of every session. In Claude Code, add one line to `CLAUDE.md`: `@/full/path/to/local/INDEX.md`.
2. Tell the agent when to search. `skill/SKILL.md` is a ready set of instructions: read the map first, search when no line fits, open results at `path:line`, and write back with `remember` or by correcting the file.
3. Run `ukb index` after records change, for example from a hook at the end of a session.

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
| Vectors | On a store of 187 files they found nothing that the map and search missed, and they need a model download | the store is large, or your own questions show misses on reworded questions |
| An LLM that writes or rewrites memories | The agent that uses the store writes the record; the text stays the user's own and can be corrected | never inside the store; a compile step belongs in the agent |
| Several search legs fused together | One ranking scored higher than two or four fused legs on our test | a second kind of search, such as vectors, is added |
| A graph database | Links are one table; walking them from a hit found little and added many files | links carry a meaning such as "replaces" or "depends on" |
| A server | It is one user's files on one machine | the store is shared: the same tables fit Postgres full text search |
| Changed files only | A full rebuild takes about 0.2 s for 190 files | a rebuild takes more than a few seconds |
