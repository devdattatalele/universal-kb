# Design

Why `ukb` is built the way it is. Each rule below came from a failure seen in another memory system, or from a measurement on a real store. Outside sources were read on 2 December 2026; check them again before quoting a number.

## The rules

1. **One folder of plain text files is the truth, and `ukb` owns it.** Every agent's memory is copied into it. The index is one SQLite file made from it. Delete the index and nothing is lost.
2. **Nothing is deleted.** A note that changes keeps its older version. A note that is removed where it came from is retired and kept.
3. **Copies flow one way.** An agent keeps writing in its own folder. `ukb` never changes a source and never edits a copy.
4. **A fact can be corrected, and the old one stops coming back.** A correction made at the source replaces the copy at the next sync, and retired or removed records leave search. A store that can only add keeps returning the old fact beside its fix.
5. **Search returns the original words and where they are.** Every hit is a section of a file with `path:line`. Nothing is rewritten on the way in or on the way out, so every hit can be checked.
6. **Search says when it found nothing strong.** A search that always returns its best five gives no sign that the store has no answer.
7. **Raw sources are kept word for word.** Cleaning (dropping lines a live transcriber resent) happens in the index, never in a file.
8. **The part an agent always loads is small and is generated.** One root file under the load limit, one file per group below it. It is written from each record's own description, so it cannot drift from the files.
9. **No model, no server, no install beyond Python.** Each user's store stays on that user's machine. What is shared is this code and the record format.

## Why a copy, and not the agents' own folders

The first version read each agent's folder in place. Three things moved it to a copy.

- **Access.** An agent that uses the store may not be allowed to read the other agents' folders. One folder is one permission, and every hit points inside it.
- **Agents prune their memory.** In the backups of one project's memory folder over eleven weeks, 11 of 84 notes were removed from the live folder, and 5 of those are still linked from live notes.
- **Keeping the past is cheap.** Replaying 22 backups of that folder as syncs took 0.8 s. It left 112 older versions of 58 records in 3.3 MB, beside 1.4 MB of current copies. In all 126 changes the newer text carried the newer file time, so a version can be dated by its file.

What a rule should not do is choose between two different notes. Among 163 notes that agents wrote in 17 project folders, a similarity check on descriptions found 6 pairs, and 2 of them were different notes that only shared words. So versions of one note are settled by time, and doubles between agents are listed for an agent or the user to settle.

## Notes kept another way

The tool was first shaped by one person's notes: a header on every file, a fixed set of type words, and an index page with one name. Other people keep memory differently, so it was tried on four shapes: an agent's memory folder, a wiki with its own index page and other header words, one rules file, and raw logs. Three things fell short, and were changed:

- A header that said `summary`, `title`, `updated` or `tags` was read as a note with no description, today's date, and tags that no search could find. These words are now read.
- A type word outside the built in nine was a lint fault and could not be used as a filter. Any type word is now kept, searched and filtered.
- A wiki's own index page was searched, and came back second for a question about a page it lists. A root can now name its index page, which is then linted and not searched.

The four shapes are in `examples/`, and one test runs them the way the README tells a new user to.

## Tiers

Memory services usually keep several kinds of memory: the raw turns, facts drawn from them, summaries of sessions, a profile of the user, procedures, and compiled pages. `ukb` keeps the same kinds as record types in plain files:

| Kind of memory | In `ukb` | Who writes it |
|---|---|---|
| Raw turns and documents | `source` records | the tool that produced them |
| Facts | `project`, `reference`, `learning` records, one fact per file | the agent, in the session where it learned the fact |
| User profile and standing rules | `user`, `feedback` records, shown in full in `INDEX.md` | the agent, when the user states or corrects something |
| Session summaries | `session` records | the agent, at the end of a session |
| Procedures | `procedure` records | the agent or the user |
| Compiled pages | `page` records | the agent, quoting its sources |

The difference from a service is who does the writing. A service runs a model on every turn to pull out facts. Here the agent that already holds the context writes the record, and the store copies it, checks its header, indexes it and lints it.

## What was measured

Three stores, all one user's real notes. The questions were written by the person who built the tool, knowing the notes, so read the scores as direction. Stores A and B were measured while `ukb` still read each folder in place; the search engine is the same.

**Store A**: 187 files (agent memory notes of 17 projects, and 8 call logs), 30 questions, 14 of them reworded so they share few words with the note.

| Retriever | Right record in the top five | In first place |
|---|---|---|
| Hand kept index lines, read by a fresh agent | 23 | 20 |
| Plain keyword count per file (grep) | 21 | 10 |
| `ukb search` | 24 | 20 |
| Index lines and search together | 29 | |
| A local embedding model | 25 | 17 |
| The same, fused with keyword search | 25 | 14 |
| The same, with query expansion and a reranker (26 s a question) | 25 | 12 |

- Index lines found every curated note question and none of the call log questions, because a call has no index line. Search found all the call log questions. The two cover each other.
- Vectors found nothing that index lines and search together missed.
- Following links one step from the hits reached the missed record for 1 of 6 misses and added a median of 31 files per question.

**Store B**: 190 files (a backup of one project's notes, an older generation of the same notes marked superseded, working notes, write ups of calls, transcripts and raw call logs), 35 questions with an answer and 12 with none.

| Retriever | Right record in the top five | In first place |
|---|---|---|
| The generated index (`INDEX.md` and its group files), read by a fresh agent | 35 | 26 |
| Plain keyword count per file (grep) | 22 | 10 |
| `ukb search` | 29 | 23 |
| `ukb search` with retired records left in | 28 | 20 |
| Two fused legs: curated records, and raw sources with episodes | 28 | 20 |
| Four fused legs: notes, pages, episodes, raw sources | 28 | 16 |

- The agent that read only the generated index named nothing for all 12 questions with no answer, and always named something for a question that had one. It read the root file and the nine group files, about 40 KB, and used about 94,000 tokens for the 47 questions. Its top five score is helped by small groups: there are six calls and it may name five records, so first place is the fairer number.
- With retired records left in, 40 of 175 top five places held a retired record. With them left out, none did.
- For the 12 questions with no answer, search said `weak match` or named a word that is in no file for 9. It also said so for 1 of the 29 questions it answered. On store A the same check flagged 8 of 12 and none of 24.

**Store C, the copied store**: 240 live records from 27 origins (the memory folders of 17 projects, live call logs, working notes and pages), with the history described above. 43 questions with an answer, 12 with none.

| Retriever | Right record in the top five | In first place |
|---|---|---|
| Plain keyword count per file (grep) | 26 | 12 |
| `ukb search` | 35 | 27 |
| `ukb search --all` | 35 | 27 |

- With `--all`, 6 of 215 top five places hold a note that was removed at its source. An older version of a live record is never searched: `ukb history` lists the versions.
- Questions about a project other than the main one: 6 of 8.
- For the 12 questions with no answer, search said so for 7. It also said so for 1 of the 35 it answered.
- All 8 misses are reworded questions. On stores A and B every miss was a reworded question too.
- The five returned sections averaged 6,300 characters, against 72,000 for the whole right file.
- A search with nothing changed takes 0.09 s. A full sync and rebuild takes 0.3 s.
- A score moves with the store. Between two runs a day apart, one long note grew and took first place from the right record for one question; the right record stayed in the top five.
- Every mistake the tests name was put into the code one at a time (68 of them), and the test that names it failed each time.

## Evidence from outside

- **Flat files managed by the agent generalize best.** A study of nine memory systems across five kinds of task found that a harness which keeps evidence in raw text and lets the model search and read it had the best rank across tasks. It scored below long context on one multi session chat benchmark (45.0 against 61.5), and the authors conclude that a built index pays only when answers must be combined across many pieces (arXiv 2606.04315).
- **Keyword ranking holds up against heavier systems.** MemoryAgentBench (arXiv 2507.05257, table 3, overall): BM25 41.5, three embedding retrievers 37.1 to 38.2, long context with the same model 42.2, GraphRAG 23.4, Mem0 21.1, Cognee 20.6.
- **Search plus a wiki beats either alone.** Anthropic, "The components of agent memory" (6 November 2026): 61% with both, 53% with search alone, 48% with the wiki alone. A summarized shared table kept 41 of 57 facts (72%).
- **A graph does not need a graph database.** GitLab's knowledge graph stores nodes and edges as plain tables: "We do not adopt a dedicated graph database." and "The data model matters more than the database." (ADR 000).
- **Add only memory piles up contradictions.** The extraction prompt of mem0's open source version says "Your sole operation is ADD".
- **The strongest service of the other kind costs a model on every write.** Hindsight extracts facts with an LLM on every retain and recalls through four strategies (vectors, keywords, graph, time) merged by reciprocal rank fusion and a cross encoder. It needs Postgres and a model key.
- **Others keep the same shape.** basic-memory and OpenClaw's memory both keep markdown as the truth with a rebuildable SQLite index beside it. Karpathy's LLM wiki note keeps raw sources unmodified and names three operations: ingest, query, lint.

## Limits

- The weak match line is a warning, not a filter. Its threshold (0.5) was set on 47 questions over two stores. It catches a question far from the store's subjects and passes one that only shares words with it, so the text of a hit has to be read.
- Reworded questions are where keyword search misses. The agent should search again in the words the note would use.
- Only `[[name]]` links are resolved and checked. An ordinary markdown link from one note to another is not.
- One version is kept per record per day. Two rewrites inside one day leave the later one.
- A record written by `remember` and then edited by hand keeps no older version. Only copies do.
- The profile tier is shown in full only while it fits the load limit. Across 17 projects it does not, and the root index falls back to one line per group. A profile belongs to one project.
- The index is rebuilt whole. An edit that keeps a file's size and its time to the nanosecond is not noticed.
- Copying raw logs doubles their size on disk.
- Before a second agent is given the store, add a field that marks records that agent must not see.
