"""The command line.

  ukb init                      make the home folder and a starter ukb.toml
  ukb sync                      copy new and changed files from every root into the store
  ukb build                     sync, then rebuild the index
  ukb search "words" [-k N] [--type T | --tier T] [--root R] [--since D] [--until D] [--all] [--full]
  ukb links NAME                what a record links to, and what links to it
  ukb history NAME              every kept version of a record, newest first
  ukb remember --type T --name N --description D --source S [--date D] [--file F]
  ukb retire NAME [--by OTHER]  mark a record written by remember as replaced, or as no longer true
  ukb index                     write INDEX.md, the file an agent loads first
  ukb lint                      dead links, bad headers, hand kept indexes that drifted
"""
import argparse
import sys
from pathlib import Path

from . import index, lint, search, store, sync, tree


def show(db, q, hits, notices=True, full=False):
    gone, per_hit = search.strength(q, hits, db)
    if notices and search.weak(per_hit):
        print("weak match: no section holds half of what the question asks")
    if notices and gone:
        print("in no file:", ", ".join(gone))
    for hit, (found, asked, _) in zip(hits, per_hit):
        state = "" if hit.status == "live" else f", {hit.status}" + (f" by {hit.superseded_by}" if hit.superseded_by else "")
        origin = f"{hit.agent}/{hit.root}" if hit.agent else hit.root
        print(f"{-hit.score:5.1f}  {hit.path}:{hit.line}  [{origin}] {hit.heading}  "
              f"({hit.type}, {hit.date}{state})  {found} of {asked} words")
        print(hit.body + "\n" if full else "       " + " ".join(hit.snippet.split()))


def links(db, name):
    records = db.execute("""SELECT id, root, name, type, date, path FROM doc
                            WHERE ? IN (name, stem) AND status = 'live'""", (name,)).fetchall()
    if not records:
        raise ValueError(f"no live record named {name}")
    for doc, root, record, type, date, path in records:
        print(f"[{root}] {record}  ({type}, {date})  {path}")
        for target, status, text in db.execute(
                """SELECT link.target, d.status, CASE WHEN d.description = '' THEN d.title ELSE d.description END
                   FROM link LEFT JOIN doc d ON d.id = link.dst WHERE link.src = ? ORDER BY 1""", (doc,)):
            note = "(no such record)" if status is None else text[:100] if status == "live" else f"({status}; a copy is kept)"
            print(f"  links to     {target}: {note}")
        for source, text in db.execute(
                """SELECT d.name, CASE WHEN d.description = '' THEN d.title ELSE d.description END
                   FROM link JOIN doc d ON d.id = link.src WHERE link.dst = ? ORDER BY 1""", (doc,)):
            print(f"  linked from  {source}: {text[:100]}")


def history(db, name):
    rows = db.execute("""SELECT root, name, status, date, bytes, path FROM doc WHERE ? IN (name, stem)
                         ORDER BY root, status != 'live', path DESC""", (name,)).fetchall()
    if not rows:
        raise ValueError(f"no record named {name}")
    for root, record, status, date, size, path in rows:
        print(f"[{root}] {record}  {status:10}  {date}  {size:>7} bytes  {path}")


def copied(report):
    for origin, (new, changed, removed) in report.items():
        print(f"{origin}: {new} new, {changed} changed, {removed} removed at the source")
    print(f"copied into {store.HOME / 'store'}" if report else "nothing new to copy")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ukb", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("init", "sync", "build", "index", "lint"):
        sub.add_parser(name)
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("-k", type=int, default=5)
    s.add_argument("--type", help="a built in record type, or any type word your own notes use")
    s.add_argument("--tier", choices=store.TIERS)
    s.add_argument("--root")
    s.add_argument("--since", help="a date like 2026-01-31")
    s.add_argument("--until")
    s.add_argument("--all", action="store_true", help="include records that were retired or removed")
    s.add_argument("--full", action="store_true", help="print each section whole, for an agent that cannot open files")
    for name in ("links", "history"):
        sub.add_parser(name).add_argument("name")
    r = sub.add_parser("remember")
    for flag in ("--type", "--name", "--description", "--source"):
        r.add_argument(flag, required=True)
    r.add_argument("--date")
    r.add_argument("--file", help="the text of the record; standard input when left out")
    t = sub.add_parser("retire")
    t.add_argument("name")
    t.add_argument("--by", help="the record that replaces it")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "init":
            print(f"home is {store.HOME}; list the folders to copy from in {store.init()}")
        elif a.cmd == "sync":
            copied(sync.sync())
        elif a.cmd == "build":
            copied(sync.sync())
            print(index.build())
        elif a.cmd == "search":
            db = index.connect()
            hits = search.search(a.query, a.k, a.type, a.tier, a.root, a.since, a.until, a.all, db=db)
            show(db, a.query, hits, full=a.full)
        elif a.cmd == "links":
            links(index.connect(), a.name)
        elif a.cmd == "history":
            history(index.connect(), a.name)
        elif a.cmd == "remember":
            if not a.file and sys.stdin.isatty():
                raise ValueError("give the text with --file, or on standard input")
            body = Path(a.file).read_text() if a.file else sys.stdin.read()
            path = store.remember(a.type, a.name, a.description, a.source, body, a.date)
            print(f"wrote {path}")
            db = index.connect()
            near = [h for h in search.search(a.description, 4, per_doc=1, db=db) if h.path != str(path)]
            shares = [share for _, _, share in search.strength(a.description, near, db)[1]]
            near = [h for h, share in zip(near, shares) if share >= search.WEAK][:3]
            if near:
                print("check these for overlap; correct or retire one if it says the same thing:")
                show(db, a.description, near, notices=False)
        elif a.cmd == "retire":
            if a.by and not index.connect().execute("SELECT 1 FROM doc WHERE ? IN (name, stem)", (a.by,)).fetchone():
                raise ValueError(f"no record named {a.by}")
            print(f"retired {store.retire(a.name, a.by)}")
        elif a.cmd == "index":
            file, lines, size, groups = tree.write()
            print(f"wrote {file}: {lines} lines, {size} bytes, {groups} groups "
                  f"(an agent loads the first {tree.CAP_LINES} lines or {tree.CAP_BYTES} bytes)")
        elif a.cmd == "lint":
            sys.exit(1 if lint.lint() else 0)
    except ValueError as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
