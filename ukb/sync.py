"""Sync: copy what every agent wrote into the store, keep what a change replaces, and never touch a source.

Copies flow one way. A file that changed at its source replaces the copy, and the copy it
replaces moves to history. A file that is gone from its source moves to history too: it is
retired, never deleted.
"""
import datetime
import hashlib
import os
import shutil
from pathlib import Path

from . import store


def keep(origin, rel):
    """Move the current copy of a record into history, named by the time it was written.

    One version is kept per record per day, the last one: a file that is rewritten ten
    times in a day would otherwise fill history with drafts.
    """
    current = store.HOME / "store" / origin / rel
    try:
        written = datetime.datetime.fromtimestamp(current.stat().st_mtime, datetime.timezone.utc)
        name = f"{written:%Y-%m-%dT%H%M%SZ}-{hashlib.sha1(current.read_bytes()).hexdigest()[:8]}{Path(rel).suffix}"
        folder = store.HOME / "history" / origin / rel  # a folder named like the record, one file per version
        folder.mkdir(parents=True, exist_ok=True)
        os.replace(current, folder / name)
    except FileNotFoundError:  # another run moved it first
        return
    for same_day in folder.glob(f"{written:%Y-%m-%d}T*"):
        if same_day.name != name:
            same_day.unlink()


def sync():
    """Bring the store up to date with every folder in ukb.toml. Returns {origin: (new, changed, removed)}."""
    report, taken = {}, set()  # taken: a file matched by two roots is copied for the first one only
    for origin, folder, pattern, _ in store.roots():
        if not folder.is_dir():  # a folder that is missing or cannot be read retires nothing
            continue
        try:
            found = {p.relative_to(folder): p for p in folder.glob(pattern)
                     if p.is_file() and not store.hidden(p.relative_to(folder)) and p.resolve() not in taken}
        except OSError:
            continue
        taken.update(p.resolve() for p in found.values())
        base = store.HOME / "store" / origin
        new = changed = removed = 0
        for rel, source in found.items():
            copy, at = base / rel, source.stat()
            if copy.exists():
                have = copy.stat()
                if (have.st_size, have.st_mtime_ns) == (at.st_size, at.st_mtime_ns):
                    continue
                if copy.read_bytes() == source.read_bytes():  # the same text with another file time
                    os.utime(copy, ns=(at.st_atime_ns, at.st_mtime_ns))
                    continue
                keep(origin, rel)
                changed += 1
            else:
                new += 1
            copy.parent.mkdir(parents=True, exist_ok=True)
            part = store.HOME / f".sync-{os.getpid()}"  # copied aside, then moved in: no reader sees half a file
            shutil.copy2(source, part)                  # copy2 keeps the file time, which dates the version
            os.replace(part, copy)
        for copy in sorted(base.rglob("*")) if base.is_dir() else ():
            rel = copy.relative_to(base)
            if copy.is_file() and not store.hidden(rel) and rel not in found:
                keep(origin, rel)
                removed += 1
        if new or changed or removed:
            report[origin] = (new, changed, removed)
    return report
