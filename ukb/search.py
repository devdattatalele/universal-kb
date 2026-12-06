"""Search: the best sections for a question, in their own words, with a note when the match is weak."""
import math
import re
from collections import namedtuple

from . import index, store

STOP = set(
    "a about an and are as at be been but by can could did do does for from had has have how i "
    "if in into is it its me my not of on or our should so than that the their them then there "
    "these they this to was we were what when where which who why will with would you your".split()
)
# Below this share of the question's weight in the best section, the result is called weak.
# Set on 42 questions over one store: move it if your own questions say otherwise.
WEAK = 0.5

Hit = namedtuple("Hit", "rowid root agent stem name type status superseded_by date path line heading snippet body score")


def words(q):
    """The words of a question that carry meaning, in order, once each."""
    return list(dict.fromkeys(w for w in re.findall(r"\w+", q.lower()) if w not in STOP and len(w) > 1))


def match_expr(q):
    """Any of the words may match; BM25 then ranks the sections that hold more and rarer ones first."""
    return " OR ".join(f'"{w}"' for w in words(q))


def search(q, k=5, type=None, tier=None, root=None, since=None, until=None, retired=False, per_doc=2, db=None):
    """The k best sections, best first. Records that were retired stay out unless retired is set."""
    expr = match_expr(q)
    if not expr:
        return []
    if tier and tier not in store.TIERS:
        raise ValueError(f"tier must be one of: {', '.join(store.TIERS)}")
    where, args = ["sec MATCH ?"], [expr]
    if not retired:
        where.append("d.status = 'live'")
    if types := [type] if type else list(store.TIERS[tier]) if tier else []:
        where.append(f"d.type IN ({','.join('?' * len(types))})")
        args += types
    if any(day and not store.DATE.fullmatch(day) for day in (since, until)):
        raise ValueError("since and until must look like 2026-01-31")
    for clause, value in (("d.root = ?", root), ("d.date >= ?", since), ("d.date <= ?", until)):
        if value:
            where.append(clause)
            args.append(value)
    rows = (db or index.connect()).execute(
        f"""SELECT sec.rowid, d.root, d.agent, d.stem, d.name, d.type, d.status, d.superseded_by, d.date, d.path,
                   sec.line, sec.heading, snippet(sec, 2, '[', ']', ' ... ', 30), sec.body,
                   bm25(sec, 3.0, 2.0, 1.0) AS score
            FROM sec JOIN doc d ON d.id = sec.doc
            WHERE {' AND '.join(where)} ORDER BY score""",
        args,
    )
    out, seen = [], {}
    for hit in map(Hit._make, rows):
        seen[hit.path] = seen.get(hit.path, 0) + 1
        if seen[hit.path] <= per_doc:  # at most per_doc sections of one file
            out.append(hit)
        if len(out) == k:
            break
    return out


def strength(q, hits, db=None):
    """How much of the question the hits hold: (words that are in no file, [(found, asked, share) per hit]).

    share is the part of the question's weight found in that section. Every word counts for one, and a
    rare word for more, so one missing word cannot outweigh the rest in a store of a few records.
    """
    db = db or index.connect()
    asked = words(q)
    total = db.execute("SELECT count(*) FROM sec").fetchone()[0]
    df = {w: db.execute("SELECT count(*) FROM sec WHERE sec MATCH ?", (f'"{w}"',)).fetchone()[0] for w in asked}
    weight = {w: 1 + math.log((total - n + 0.5) / (n + 0.5) + 1) for w, n in df.items()}
    whole = sum(weight.values()) or 1
    per_hit = []
    for hit in hits:
        found = [w for w in asked
                 if db.execute("SELECT 1 FROM sec WHERE sec MATCH ? AND rowid = ?", (f'"{w}"', hit.rowid)).fetchone()]
        per_hit.append((len(found), len(asked), sum(weight[w] for w in found) / whole))
    return [w for w in asked if not df[w]], per_hit


def weak(per_hit):
    """True when no returned section holds enough of the question to trust the result."""
    return not per_hit or max(share for _, _, share in per_hit) < WEAK
