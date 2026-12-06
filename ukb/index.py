"""The derived index: one SQLite file built from the store. It can be deleted at any time."""
import hashlib
import os
import re
import sqlite3

from . import store, sync

VERSION = 3  # raise it when the tables change, so an old index is rebuilt
SCHEMA = f"""
CREATE TABLE doc(id INTEGER PRIMARY KEY, root, agent, path UNIQUE, stem, name, title, type, status, superseded_by,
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
    """Rebuild the whole index from the store and return a short report."""
    store.HOME.mkdir(parents=True, exist_ok=True)
    tmp = path().with_suffix(f".{os.getpid()}.tmp")  # built aside, then swapped in: a reader never sees half an index
    tmp.unlink(missing_ok=True)
    try:
        db = sqlite3.connect(tmp)
        db.executescript(SCHEMA)
        db.execute("INSERT INTO meta VALUES (?)", (repr(store.roots()),))
        defaults = {origin: d for origin, _, _, d in store.roots()}
        held = list(store.files())
        current = {(origin, rel) for origin, rel, _, is_current in held if is_current}
        last = {}  # the newest version of a record that has no current copy: it was removed at its source
        for origin, rel, file, is_current in held:
            if not is_current and (origin, rel) not in current:
                last[origin, rel] = max(last.get((origin, rel), file), file, key=lambda f: f.name)
        resent_before = resent_after = 0
        for origin, rel, file, is_current in held:
            raw = file.read_bytes()
            text = raw.decode("utf8", "replace").replace("\r\n", "\n")
            rec, skip = store.describe(origin, rel, file, defaults.get(origin, {}), text)
            removed = last.get((origin, rel)) == file
            if not is_current:
                rec["status"] = "removed" if removed else "superseded"
            doc = db.execute(
                "INSERT INTO doc VALUES (NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (rec["root"], rec["agent"], rec["path"], rec["stem"], rec["name"], rec["title"], rec["type"],
                 rec["status"], rec["superseded_by"], rec["description"], rec["source"], rec["date"], len(raw),
                 file.stat().st_mtime_ns, hashlib.sha1(raw).hexdigest()),
            ).lastrowid
            if not (is_current or removed) or rec["type"] == "index":
                continue  # an older version is listed by `ukb history`, and a hand kept index is linted: neither is searched
            if is_current:
                db.executemany("INSERT INTO link VALUES (?,?,NULL)",
                               [(doc, t.strip()) for t in set(LINK.findall(text))])
            lines = list(enumerate(text.split("\n"), 1))[skip:]
            if rec["type"] == "source":
                resent_before += sum(len(line) for _, line in lines)
                lines = store.squash(lines)
                resent_after += sum(len(line) for _, line in lines)
            title = f"{rec['name']} {rec['description'] or rec['title']} {rec['tags']}"
            db.executemany("INSERT INTO sec VALUES (?,?,?,?,?)",
                           [(title, h, body, doc, n) for h, n, body in store.sections(lines)])
        # A [[link]] resolves inside its own origin, by record name or file name; _ and - are equal.
        # The live record wins; a link to a record that was removed still finds the copy that was kept.
        db.execute("""
            UPDATE link SET dst = (
              SELECT d.id FROM doc d JOIN doc s ON s.id = link.src
              WHERE d.root = s.root
                AND replace(lower(link.target), '_', '-')
                    IN (replace(lower(d.name), '_', '-'), replace(lower(d.stem), '_', '-'))
              ORDER BY d.status != 'live', d.status != 'removed', d.date DESC LIMIT 1)""")
        db.commit()
        secs = db.execute("SELECT count(*) FROM sec").fetchone()[0]
        per_root = db.execute(
            """SELECT root, sum(status = 'live'), sum(status = 'removed'), sum(status NOT IN ('live', 'removed'))
               FROM doc GROUP BY root ORDER BY root""").fetchall()
        db.close()
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, path())
    report = [f"{sum(n for _, n, _, _ in per_root)} live records, {secs} sections, "
              f"{path().stat().st_size // 1024} KB index at {path()}"]
    for root, live, removed, older in per_root:
        extra = [f"{n} {what}" for n, what in ((removed, "removed at the source"), (older, "older or retired")) if n]
        report.append(f"  {root}: {live} live" + (f" ({', '.join(extra)})" if extra else ""))
    if resent_before // 1024 > resent_after // 1024:
        report.append(f"  raw sources: {resent_before // 1024} KB of text, {resent_after // 1024} KB "
                      "after dropping lines a live transcriber resent")
    return "\n".join(report)


def stale():
    """True when the index does not match the store: a file was added, moved or changed, or ukb.toml was edited."""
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
    """The index, after a sync and a rebuild if anything changed. Search and lint never answer from an old one."""
    sync.sync()
    if stale():
        build()
    return sqlite3.connect(path())
