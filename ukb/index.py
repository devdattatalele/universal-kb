"""The derived index: one SQLite file built from the records. It can be deleted at any time."""
import hashlib
import os
import re
import sqlite3

from . import store

VERSION = 1  # raise it when the tables change, so an old index is rebuilt
SCHEMA = f"""
CREATE TABLE doc(id INTEGER PRIMARY KEY, root, path UNIQUE, stem, name, title, type, status, superseded_by,
                 description, source, date, bytes, mtime, sha);
CREATE TABLE link(src INTEGER, target, dst INTEGER);
CREATE TABLE meta(roots);
CREATE VIRTUAL TABLE sec USING fts5(title, heading, body, doc UNINDEXED, line UNINDEXED,
                                    tokenize='porter unicode61');
PRAGMA user_version = {VERSION};
"""
LINK = re.compile(r"\[\[(\w[\w .-]*?)(?:[|#][^\]]*)?\]\]")  # [[name]], [[name|label]], [[name#part]]


def path():
    return store.HOME / "ukb.sqlite"


def build():
    """Rebuild the whole index from the files and return a short report."""
    store.HOME.mkdir(parents=True, exist_ok=True)
    tmp = path().with_suffix(f".{os.getpid()}.tmp")  # built aside, then swapped in: a reader never sees half an index
    tmp.unlink(missing_ok=True)
    try:
        db = sqlite3.connect(tmp)
        db.executescript(SCHEMA)
        db.execute("INSERT INTO meta VALUES (?)", (repr(store.roots()),))
        resent_before = resent_after = 0
        for root, folder, file, defaults in store.files():
            raw = file.read_bytes()
            text = raw.decode("utf8", "replace").replace("\r\n", "\n")
            rec, skip = store.describe(root, folder, file, defaults, text)
            doc = db.execute(
                "INSERT INTO doc VALUES (NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (rec["root"], rec["path"], rec["stem"], rec["name"], rec["title"], rec["type"], rec["status"],
                 rec["superseded_by"], rec["description"], rec["source"], rec["date"], len(raw),
                 file.stat().st_mtime_ns, hashlib.sha1(raw).hexdigest()),
            ).lastrowid
            db.executemany("INSERT INTO link VALUES (?,?,NULL)", [(doc, t.strip()) for t in set(LINK.findall(text))])
            if file.name == store.HAND_INDEX:
                continue
            lines = list(enumerate(text.split("\n"), 1))[skip:]
            if rec["type"] == "source":
                resent_before += sum(len(line) for _, line in lines)
                lines = store.squash(lines)
                resent_after += sum(len(line) for _, line in lines)
            title = f"{rec['name']} {rec['description'] or rec['title']}"
            db.executemany("INSERT INTO sec VALUES (?,?,?,?,?)",
                           [(title, h, body, doc, n) for h, n, body in store.sections(lines)])
        # A [[link]] resolves inside its own root, by record name or file name; _ and - are equal.
        db.execute("""
            UPDATE link SET dst = (
              SELECT d.id FROM doc d JOIN doc s ON s.id = link.src
              WHERE d.root = s.root
                AND replace(lower(link.target), '_', '-')
                    IN (replace(lower(d.name), '_', '-'), replace(lower(d.stem), '_', '-'))
              LIMIT 1)""")
        db.commit()
        docs, secs = (db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("doc", "sec"))
        per_root = db.execute("SELECT root, count(*), sum(status != 'live') FROM doc GROUP BY root ORDER BY root").fetchall()
        db.close()
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, path())
    report = [f"{docs} files, {secs} sections, {path().stat().st_size // 1024} KB index at {path()}"]
    report += [f"  {root}: {n} files" + (f" ({retired} retired)" if retired else "") for root, n, retired in per_root]
    if resent_before > resent_after:
        report.append(f"  raw sources: {resent_before // 1024} KB of text, {resent_after // 1024} KB "
                      "after dropping lines a live transcriber resent")
    return "\n".join(report)


def stale():
    """True when the index does not match the files: one was added, removed, renamed or changed, or the roots were edited."""
    if not path().exists():
        return True
    try:
        db = sqlite3.connect(path())
        if db.execute("PRAGMA user_version").fetchone()[0] != VERSION:
            return True
        if db.execute("SELECT roots FROM meta").fetchone()[0] != repr(store.roots()):
            return True
        known = set(db.execute("SELECT path, bytes, mtime FROM doc"))
        db.close()
    except sqlite3.Error:  # not an index we can read: build a new one
        return True
    now = set()
    for _, _, file, _ in store.files():
        st = file.stat()
        now.add((str(file), st.st_size, st.st_mtime_ns))
    return now != known


def connect():
    """The index, rebuilt first if it no longer matches the files. Search and lint never answer from an old one."""
    if stale():
        build()
    return sqlite3.connect(path())
