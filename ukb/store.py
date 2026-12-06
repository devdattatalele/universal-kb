"""The file store: one directory that holds a copy of every agent's memory, and how one record is written down.

  store/<origin>/...     the current copy of every record; store/own/ holds what `ukb remember` wrote
  history/<origin>/...   every version a change replaced, and every note that was removed at its source

A record is a plain text file. A curated record starts with a short header block;
a raw source is kept word for word and needs none. The index, search and lint are
all derived from these two folders, so they are the only thing that has to be kept.
"""
import datetime
import glob
import json
import os
import re
import tomllib
from pathlib import Path

# Your records and index live here, never in the shared code: UKB_HOME, or local/ beside this package.
HOME = Path(os.environ.get("UKB_HOME") or Path(__file__).resolve().parent.parent / "local")

TIERS = {  # tier: the record types in it
    "profile": ("user", "feedback"),                    # who the user is, and standing rules
    "knowledge": ("project", "reference", "learning"),  # facts about the work, and lessons from it
    "procedure": ("procedure",),                        # how to do a thing, step by step
    "episode": ("session",),                            # what happened in one session, call or day
    "page": ("page",),                                  # one compiled page per subject
    "source": ("source",),                              # raw text, kept word for word
}
TYPES = {t: tier for tier, types in TIERS.items() for t in types}
STATUSES = ("live", "superseded", "removed", "expired")  # removed: the note is gone from the folder it came from
OWN = "own"               # the origin of records written by `ukb remember`
HAND_INDEX = "MEMORY.md"  # an index kept by hand: linted, never searched. A root can name its own with index = "..."
CHUNK = 1500              # characters; a longer section is cut at a line end

HEAD = re.compile(r"#{1,6}\s+(.*)")
SPOKEN = re.compile(r"\[\d+:\d+\] (me|them): (.*)")
DATE = re.compile(r"20\d\d-\d\d-\d\d")
SLUG = re.compile(r"[a-z0-9][a-z0-9_-]*")
ORIGIN = re.compile(r"\w[\w .-]*")

STARTER = """\
# Folders whose files are copied into this store. Nothing in them is ever changed.
# A * in a path gives one origin per matching folder, named after the part the * matched.
#
# [[root]]
# name = "notes"            # the origin: shown in results, and the folder name under store/
# path = "~/Documents/notes"
# glob = "**/*.md"          # the default
# agent = "my-agent"        # who writes there
# type = "reference"        # for files that have no header block
# index = "index.md"        # the file in this folder that lists the others by hand (MEMORY.md when left out)
# status = "superseded"     # an old copy: kept, and left out of search unless asked for
"""


def init():
    """Create the home folder with a starter list of roots. Safe to run twice."""
    (HOME / "store" / OWN).mkdir(parents=True, exist_ok=True)
    config = HOME / "ukb.toml"
    if not config.exists():
        claude = ('\n[[root]]  # Claude Code memory folders, one origin per project\n'
                  'path = "~/.claude/projects/*/memory"\nagent = "claude-code"\n')
        config.write_text(STARTER + (claude if (Path.home() / ".claude/projects").is_dir() else ""))
    return config


def roots():
    """Every folder that memories are copied from, as ukb.toml lists them: (origin, folder, glob, defaults)."""
    out = []
    config = HOME / "ukb.toml"
    if config.exists():
        slug = re.sub(r"[^A-Za-z0-9]", "-", str(Path.home())) + "-"  # how Claude Code names a project folder
        for r in tomllib.loads(config.read_text()).get("root", []):
            if "path" not in r:
                raise ValueError("ukb.toml: every root needs a path")
            defaults = {k: r[k] for k in ("type", "status", "agent", "index") if k in r}
            if defaults.get("type", "reference") not in TYPES or defaults.get("status", "live") not in STATUSES:
                raise ValueError(f"ukb.toml: {defaults} is not a known type or status")
            pattern = os.path.expanduser(r["path"])
            if not os.path.isabs(pattern):  # a path with no / or ~ in front starts at the folder ukb.toml is in
                pattern = os.path.normpath(HOME / pattern)
            if "*" not in pattern:
                if "name" not in r:
                    raise ValueError(f"ukb.toml: the root at {r['path']} needs a name")
                out.append((r["name"], Path(pattern), r.get("glob", "**/*.md"), defaults))
                continue
            fixed = pattern.split("*")[0]
            base = fixed if fixed.endswith(os.sep) else os.path.dirname(fixed)
            for folder in sorted(glob.glob(pattern)):
                part = Path(folder).relative_to(base).parts[0]
                # a project outside the home folder keeps its whole slug, which starts with a dash
                out.append((part.removeprefix(slug).removeprefix("Documents-").lstrip("-"), Path(folder),
                            r.get("glob", "**/*.md"), defaults))
    names = [name for name, *_ in out]
    if bad := sorted(n for n in names if n == OWN or not ORIGIN.fullmatch(n)):
        raise ValueError(f"ukb.toml: {', '.join(bad)} cannot be the name of a root ({OWN} is kept for ukb remember)")
    if clash := sorted({n for n in names if names.count(n) > 1}):
        raise ValueError(f"ukb.toml: two roots are named {', '.join(clash)}")
    return out


def hidden(rel):
    """A dot file or a file in a dot folder is never a record."""
    return any(part.startswith(".") for part in Path(rel).parts)


def files():
    """Every file the store holds: (origin, path inside the origin, file, current).

    A history version comes with current False, and with the path of the record it is a version of.
    """
    for kind, current in (("store", True), ("history", False)):
        base = HOME / kind
        for origin in sorted(p for p in base.glob("*") if p.is_dir() and not hidden(p.name)):
            for file in sorted(origin.rglob("*")):
                rel = file.relative_to(origin)
                if file.is_file() and not hidden(rel):
                    yield origin.name, (rel if current else rel.parent), file, current


def front(text):
    """The header block as a flat dict (nested keys too, the first one wins) and the number of lines it takes."""
    m = re.match(r"---\n(.*?)\n---[ \t]*(?:\n|\Z)", text, re.S)
    if not m:
        return {}, 0
    fm = {}
    for key, value in re.findall(r"^[ \t]*([A-Za-z_]+):[ \t]*(\S.*)$", m.group(1), re.M):
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            try:
                value = json.loads(value) if value[0] == '"' else value[1:-1]
            except ValueError:  # a quoted line that is not valid JSON: take it as written
                value = value[1:-1]
        fm.setdefault(key.lower(), value)
    for key, items in re.findall(r"^([A-Za-z_]+):[ \t]*\n((?:[ \t]+-[ \t]*\S.*(?:\n|$))+)", m.group(1), re.M):
        fm.setdefault(key.lower(), ", ".join(re.findall(r"^[ \t]+-[ \t]*(\S.*)$", items, re.M)))  # a list, one per line
    return fm, m.group(0).rstrip("\n").count("\n") + 1


def describe(origin, rel, file, defaults, text):
    """What the index keeps about one file, and how many header lines to skip.

    Notes kept by other tools use other header words, so summary stands in for description,
    and updated or created for date. A date in the file's path counts before created.
    """
    fm, skip = front(text)
    stem = rel.with_suffix("").as_posix()
    said = [DATE.findall(str(fm.get(key, "")))[:1] for key in ("date", "updated", "modified")]
    dates = next((d for d in said + [DATE.findall(rel.as_posix())[-1:], DATE.findall(str(fm.get("created", "")))[:1]] if d), [])
    headings = (m.group(1).strip() for m in map(HEAD.match, text.split("\n")[skip:]) if m)
    return {
        "root": origin, "agent": defaults.get("agent", ""), "path": str(file), "stem": stem,
        "name": fm.get("name", stem),
        "title": fm.get("title") or next(headings, ""),  # stands in for a description that is missing
        "tags": " ".join(re.findall(r"[\w-]+", str(fm.get("tags", "")))),
        "type": ("index" if rel.name == defaults.get("index", HAND_INDEX)
                 else fm.get("type") or defaults.get("type") or "reference"),
        "status": (fm.get("status") or defaults.get("status") or "live").lower(),
        "superseded_by": fm.get("superseded_by", ""),
        "description": fm.get("description") or fm.get("summary", ""), "source": fm.get("source", ""),
        "date": dates[0] if dates else datetime.date.fromtimestamp(file.stat().st_mtime).isoformat(),
    }, skip


def squash(lines):
    """A live transcriber resends a spoken line as it grows. Keep the last version of each."""
    out, last = [], {}  # last: speaker -> position in out
    for n, line in lines:
        m = SPOKEN.match(line)
        if m:
            who, said = m.groups()
            i = last.get(who)
            before = SPOKEN.match(out[i][1]).group(2) if i is not None else ""
            if before and said.startswith(before[:40]):
                out[i] = (n, line)
                continue
            last[who] = len(out)
        out.append((n, line))
    return out


def sections(lines):
    """Yield (heading, first line number, text): cut at headings, then at CHUNK characters on a line end."""
    heading, buf, start, size, fenced = "", [], None, 0, False
    for n, line in lines:
        if line.lstrip().startswith("```"):
            fenced = not fenced
        h = None if fenced else HEAD.match(line)  # a "# comment" inside a code fence is not a heading
        if h or size >= CHUNK:
            if "".join(buf).strip():
                yield heading, start, "\n".join(buf)
            buf, start, size = [], None, 0
            if h:
                heading = h.group(1).strip()
        if start is None:
            start = n
        buf.append(line)
        size += len(line) + 1
    if "".join(buf).strip():
        yield heading, start, "\n".join(buf)


def set_fields(text, **fields):
    """The same record with these header fields set: replaced where they stand, or added to the end of the block."""
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    if not m:
        raise ValueError("the record has no header block to set fields in")
    block = m.group(1)
    for key, value in fields.items():
        line = f"{key}: {value}"
        block, n = re.subn(rf"^{key}:.*$", lambda _: line, block, flags=re.M)
        if not n:
            block += "\n" + line
    return "---\n" + block + text[m.end(1):]


def owned(name):
    """The file of a record that `ukb remember` wrote, or None."""
    return next(iter(sorted((HOME / "store" / OWN).glob(f"*/{name}.md"))), None) if SLUG.fullmatch(name) else None


def remember(type, name, description, source, body, date=None):
    """Write one new record into the store and return its path. An existing record is never overwritten."""
    date = date or datetime.date.today().isoformat()
    if type not in TYPES:
        raise ValueError(f"type must be one of: {', '.join(TYPES)}")
    if not SLUG.fullmatch(name):
        raise ValueError("name must be lower case letters, digits, - or _")
    for label, value in (("description", description), ("source", source)):
        if not value.strip() or "\n" in value.strip():
            raise ValueError(f"{label} must be one line and not empty")
    if not DATE.fullmatch(date):
        raise ValueError("date must look like 2026-01-31")
    if not body.strip():
        raise ValueError("the record has no text")
    if owned(name):
        raise ValueError(f"a record named {name} exists: correct that file in place, or retire it and use a new name")
    path = HOME / "store" / OWN / type / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    head = {"name": name, "description": json.dumps(description.strip(), ensure_ascii=False), "type": type,
            "source": json.dumps(source.strip(), ensure_ascii=False), "date": date, "status": "live"}
    with open(path, "x") as f:
        f.write("---\n" + "".join(f"{k}: {v}\n" for k, v in head.items()) + "---\n\n" + body.strip() + "\n")
    return path


def retire(name, by=None):
    """Mark a record that `ukb remember` wrote as replaced by another record, or as no longer true. Its text stays."""
    path = owned(name)
    if not path:
        raise ValueError(f"no record named {name} was written by ukb remember: "
                         "a copied record is corrected in the folder it came from")
    fields = {"status": "superseded", "superseded_by": by} if by else {"status": "expired"}
    path.write_text(set_fields(path.read_text(), **fields))
    return path
