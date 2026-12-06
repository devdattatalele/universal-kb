"""Lint: what has gone wrong in the store that a search would never show."""
import re
from pathlib import Path

from . import index, store, tree


def lint(out=print):
    """Print what needs fixing and return the number of problems. The notes at the end are not counted."""
    db = index.connect()
    rows = lambda sql, *args: db.execute(sql, args).fetchall()
    problems = 0

    def report(title, found, counted=True):
        nonlocal problems
        out(f"{title}: {len(found)}")
        for line in found:
            out("  " + line)
        problems += len(found) if counted else 0

    report("ROOTS WITH NO FOLDER (their copies are kept, and nothing is retired)",
           [f"{origin}: nothing at {folder}" for origin, folder, *_ in store.roots() if not folder.is_dir()])

    found = []
    for root, path in rows("SELECT root, path FROM doc WHERE type = 'index' AND status = 'live' ORDER BY 1"):
        folder, text = Path(path).parent, Path(path).read_text(errors="replace")
        used = max(text.count("\n") / tree.CAP_LINES, len(text.encode()) / tree.CAP_BYTES)
        if used > 1:
            found.append(f"{root}: the index is {used:.0%} of the size that gets loaded; the rest is cut")
        notes = {p.name for p in folder.glob("*.md")} - {Path(path).name}
        found += [f"{root}: the index points at a file that is gone: {name}"
                  for name in sorted(set(re.findall(r"\]\(([^)]+\.md)\)", text)) - notes)]
        found += [f"{root}: a record is not in the index: {name}" for name in sorted(notes) if name not in text]
    report("HAND KEPT INDEXES", found)

    report("DEAD [[LINKS]] (no live record with that name in the same origin)", [
        f"{root}: [[{target}]] in {stems}" + (f" (the record was {status}; a copy is kept)" if status else "")
        for root, target, stems, status in rows(
            """SELECT s.root, link.target, group_concat(s.stem, ', '), d.status
               FROM link JOIN doc s ON s.id = link.src LEFT JOIN doc d ON d.id = link.dst
               WHERE s.status = 'live' AND (link.dst IS NULL OR d.status != 'live') GROUP BY 1, 2 ORDER BY 1, 2""")])

    found = [f"{root}/{stem}: status {status!r} is not one of {', '.join(store.STATUSES)}"
              for root, stem, status in rows(
                  f"SELECT root, stem, status FROM doc WHERE status NOT IN ({','.join('?' * len(store.STATUSES))})",
                  *store.STATUSES)]
    found += [f"{root}/{stem}: superseded_by names {by!r}, and no record has that name"
              for root, stem, by in rows(
                  """SELECT root, stem, superseded_by FROM doc d WHERE superseded_by != '' AND NOT EXISTS
                     (SELECT 1 FROM doc x WHERE d.superseded_by IN (x.name, x.stem))""")]
    found += [f"{root}: {n} live records are named {name}"
              for root, name, n in rows("""SELECT root, name, count(*) FROM doc WHERE status = 'live'
                                           GROUP BY root, name HAVING count(*) > 1""")]
    report("HEADERS", found)

    curated = "status = 'live' AND type NOT IN ('source', 'index')"
    for title, field, some in (("NO DESCRIPTION", "description", ""),
                               ("NO SOURCE, WHERE OTHERS HAVE ONE", "source", " AND sum(source = '') < count(*)")):
        found = []
        for root, missing, total, names in rows(
                f"""SELECT root, sum({field} = ''), count(*), group_concat(CASE WHEN {field} = '' THEN stem END, ', ')
                    FROM doc WHERE {curated} GROUP BY root HAVING sum({field} = '') > 0{some}"""):
            found.append(f"{root}: {missing} of {total}" + (f" ({names})" if missing <= 8 else ""))
        report(f"NOTE, CURATED RECORDS WITH {title} (origins)", found, counted=False)

    same = rows("""SELECT group_concat(root || '/' || stem, '  =  ') FROM doc WHERE status = 'live'
                   GROUP BY sha HAVING count(*) > 1 ORDER BY 1""")
    report("NOTE, THE SAME LIVE FILE IN TWO PLACES", [names for (names,) in same[:10]] +
           ([f"and {len(same) - 10} more"] if len(same) > 10 else []), counted=False)
    marks = ",".join("?" * len(store.TYPES))
    own = {}  # notes kept another way use their own type words: they are searched and filtered like any other
    for root, type, n in rows(f"""SELECT root, type, count(*) FROM doc WHERE status = 'live'
                                  AND type NOT IN ({marks}, 'index') GROUP BY 1, 2 ORDER BY 1, 2""", *store.TYPES):
        own.setdefault(root, []).append(f"{type} {n}")
    report("NOTE, TYPE WORDS OUTSIDE THE BUILT IN ONES (they count as knowledge in the index)",
           [f"{root}: {', '.join(types)}" for root, types in own.items()], counted=False)
    listed = {origin for origin, *_ in store.roots()} | {store.OWN}
    held = {origin for origin, *_ in store.files()}
    report("NOTE, ORIGINS IN THE STORE THAT NO ROOT COPIES FROM ANY MORE", sorted(held - listed), counted=False)
    return problems
