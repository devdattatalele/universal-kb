#!/usr/bin/env python3
"""Score retrieval on your own questions: does the right record land in the top five.

  python3 eval/run.py              every system
  python3 eval/run.py search       only the systems whose name contains "search"

Questions live in <home>/questions.json (yours, never shared); the format is in
questions.example.json. A question with an empty "gold" list has no answer in the
store: for those the score is how often search says so.
"""
import json
import re
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ukb import index, search, store  # noqa: E402

QUESTIONS = store.HOME / "questions.json"
if not QUESTIONS.exists():
    sys.exit(f"write your own questions to {QUESTIONS} (format: {HERE / 'questions.example.json'})")
EVERY = json.loads(QUESTIONS.read_text())
QS = [q for q in EVERY if q["gold"]]
ABSENT = [q for q in EVERY if not q["gold"]]
DB = index.connect()


def norm(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def key(root, stem):
    return norm(f"{root}/{stem}")


def corpus(where):
    rows = DB.execute(f"SELECT root, stem, path, bytes FROM doc WHERE path NOT LIKE '%/{store.HAND_INDEX}' AND {where}")
    return {key(r, s): (Path(p).read_text(errors="replace").lower(), size) for r, s, p, size in rows}


LIVE = corpus("status = 'live'")
SIZE = {k: size for k, (_, size) in corpus("1").items()}


def keyword_count(q):
    """What a plain grep gives: live files ranked by how many of the question's words they hold."""
    ws = search.words(q["q"])
    return sorted(LIVE, key=lambda k: (-sum(w in LIVE[k][0] for w in ws), LIVE[k][1]))[:5]


def ours(q, **options):
    return [key(h.root, h.stem) for h in search.search(q["q"], k=5, per_doc=1, db=DB, **options)]


def index_reader(q):
    """Picks made by a fresh agent that saw only the generated index (index_picks.json in the home folder)."""
    return [norm(k) for k in PICKS.get(q["id"], [])][:5]


SYSTEMS = {
    "keyword count (grep)": keyword_count,
    "search": ours,
    "search, with the question's filter": lambda q: ours(q, **q.get("filter", {})),
    "search, retired records left in": lambda q: ours(q, retired=True),
}
if (store.HOME / "index_picks.json").exists():
    PICKS = json.loads((store.HOME / "index_picks.json").read_text())
    SYSTEMS = {"index read by a fresh agent": index_reader, **SYSTEMS}

# One column for all questions, then one per value of "kind" and of "where" in the questions file.
SLICES = [("all", lambda q: True)] + [
    (v, lambda q, f=f, v=v: q.get(f) == v) for f in ("kind", "where") for v in dict.fromkeys(q[f] for q in QS if f in q)]


def main():
    only = sys.argv[1:]
    lines = ["| system | top 1 | " + " | ".join(f"{n} ({sum(map(f, QS))})" for n, f in SLICES) + " | median ms |",
             "|---|---|" + "---|" * (len(SLICES) + 1)]
    misses = {}
    for name, system in SYSTEMS.items():
        if only and not any(o in name for o in only):
            continue
        ranks, times = {}, []
        for q in QS:
            t = time.time()
            keys = system(q)
            times.append((time.time() - t) * 1000)
            gold = {norm(g) for g in q["gold"]}
            ranks[q["id"]] = next((i for i, k in enumerate(keys, 1) if k in gold), None)
        cells = [f"{sum(1 for q in QS if f(q) and ranks[q['id']])}" for _, f in SLICES]
        lines.append(f"| {name} | {sum(r == 1 for r in ranks.values())} | " + " | ".join(cells)
                     + f" | {statistics.median(times):.0f} |")
        misses[name] = [i for i, r in ranks.items() if not r]
    table = "\n".join(lines)
    notes = ["Columns after top 1 count questions whose record is in the top five."]
    notes += [f"missed by {name}: {' '.join(ids) or 'none'}" for name, ids in misses.items()]

    # A retired record in the top five is a stale fact shown beside, or in place of, the live one.
    retired = dict(DB.execute("SELECT path, status != 'live' FROM doc"))
    slots = sum(retired[h.path] for q in QS for h in search.search(q["q"], k=5, per_doc=1, retired=True, db=DB))
    notes.append(f"with retired records left in, {slots} of {5 * len(QS)} top five places hold a retired record; "
                 "left out, none do")

    # Does search say so when the store has no answer, and does it stay quiet when it has one?
    def flagged(q):
        hits = search.search(q["q"], k=5, db=DB)
        gone, per_hit = search.strength(q["q"], hits, DB)
        return bool(gone) or search.weak(per_hit)

    found = [q for q in QS if misses.get("search") is not None and q["id"] not in misses["search"]]
    if ABSENT:
        notes.append(f"questions with no answer in the store: search says weak, or names a word in no file, for "
                     f"{sum(map(flagged, ABSENT))} of {len(ABSENT)}; it says so for {sum(map(flagged, found))} of the "
                     f"{len(found)} questions it answers")

    # What an agent has to read: the five returned sections against the whole right file.
    seen = read = whole = 0
    for q in QS:
        hits = search.search(q["q"], k=5, db=DB)
        seen += any(re.search(q["ans"], h.body, re.I) for h in hits)
        read += sum(len(h.body) for h in hits)
        whole += max(SIZE[norm(g)] for g in q["gold"])
    notes.append(f"the answer text is inside the five returned sections for {seen} of {len(QS)}; mean {read // len(QS)} "
                 f"characters returned, against {whole // len(QS)} for the whole right file")
    print(table + "\n\n" + "\n".join(notes))
    if not only:
        (store.HOME / "results.md").write_text(table + "\n\n" + "\n".join(f"- {n}" for n in notes) + "\n")


if __name__ == "__main__":
    main()
