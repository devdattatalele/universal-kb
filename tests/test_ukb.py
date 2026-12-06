"""Each test names the mistake it would catch. Run: python3 -m unittest discover -s tests"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ukb import cli, index, lint, search, store, sync, tree  # noqa: E402


def numbered(text):
    return list(enumerate(text.split("\n"), 1))


class Format(unittest.TestCase):
    def test_header_reads_nested_and_quoted_fields(self):
        """Claude Code nests type under metadata. Reading only top level keys files every note as the default type."""
        fm, skip = store.front('---\nname: a-note\ndescription: "say \\"when\\" to read"\nmetadata:\n'
                               "  node_type: memory\n  type: feedback\n---\nbody")
        self.assertEqual((fm["name"], fm["type"], fm["description"], skip), ("a-note", "feedback", 'say "when" to read', 7))
        self.assertEqual(store.front("no header here"), ({}, 0))

    def test_sections_keep_every_line(self):
        """A cut that falls mid line, or drops the line it cuts at, loses text that search can then never find."""
        secs = list(store.sections(numbered("intro\n# One\nfirst\n## Two\nsecond")))
        self.assertEqual([(h, n) for h, n, _ in secs], [("", 1), ("One", 2), ("Two", 4)])
        long = "\n".join(f"line {i} " + "x" * 200 for i in range(30))
        cut = list(store.sections(numbered(long)))
        self.assertGreater(len(cut), 1)
        self.assertEqual("\n".join(body for _, _, body in cut), long)

    def test_comment_in_a_code_fence_is_not_a_heading(self):
        """A shell comment inside a fence starts with #. Read as a heading, it mislabels every section after it."""
        secs = list(store.sections(numbered("# Real\n```sh\n# not a heading\nls\n```\nafter")))
        self.assertEqual([h for h, _, _ in secs], ["Real"])

    def test_resent_transcript_lines_collapse(self):
        """A live transcriber resends a growing line. Indexing every version buries the call under copies of itself."""
        log = numbered("[0:01] me: Hello.\n[0:02] me: Hello. Hi there.\n> a card\n[0:03] them: Start.\n"
                       "[0:04] me: Hello. Hi there. Ready.\n[0:09] me: New thought.")
        self.assertEqual([line for _, line in store.squash(log)],
                         ["[0:04] me: Hello. Hi there. Ready.", "> a card", "[0:03] them: Start.", "[0:09] me: New thought."])

    def test_query_is_any_of_the_content_words(self):
        """Requiring every word to match returns nothing for a question asked in other words than the note."""
        self.assertEqual(search.match_expr("What is the why of generated_joins_small, and Tokio?"),
                         '"generated_joins_small" OR "tokio"')
        self.assertEqual(search.match_expr("the of and"), "")


EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
DAY = 86_400
START = 20_600 * DAY  # midnight UTC, so that `at=1.5` is noon of day one


class Store(unittest.TestCase):
    """A home folder and one outside folder to copy from, made fresh for every test. Nothing of the real user is read."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, store, "HOME", store.HOME)
        self.base = Path(tmp.name).resolve()
        store.HOME = self.base / "home"
        (store.HOME / "store").mkdir(parents=True)
        self.notes = self.base / "notes"
        self.notes.mkdir()
        self.roots('[[root]]\nname = "notes"\npath = "{notes}"\n')

    def roots(self, toml):
        (store.HOME / "ukb.toml").write_text(toml.format(notes=self.notes, base=self.base))

    def note(self, name, body="text", desc="a note", type="reference", folder=None, extra="", at=None):
        """Write a note at its source. `at` sets its file time, in days from START."""
        path = (folder or self.notes) / f"{name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nname: {name}\ndescription: {desc}\n{extra}metadata:\n  type: {type}\n---\n{body}\n")
        if at is not None:
            os.utime(path, (START + at * DAY, START + at * DAY))
        return path

    def kept(self, name, origin="notes"):
        """The text of every history version of a record, oldest first."""
        folder = store.HOME / "history" / origin / f"{name}.md"
        return [p.read_text().split("---\n")[-1].strip() for p in sorted(folder.glob("*"))] if folder.is_dir() else []


class Copies(Store):
    def test_sync_copies_the_file_with_its_time_and_never_touches_the_source(self):
        """A copy that loses the file time cannot date its versions, and a sync that writes to a source breaks the one way rule."""
        source = self.note("lock", "Take the lock.", at=1)
        before = (source.read_bytes(), source.stat().st_mtime_ns)
        self.assertEqual(sync.sync(), {"notes": (1, 0, 0)})
        copy = store.HOME / "store" / "notes" / "lock.md"
        self.assertEqual((copy.read_bytes(), copy.stat().st_mtime_ns), before)
        self.assertEqual((source.read_bytes(), source.stat().st_mtime_ns), before)
        self.assertEqual(sync.sync(), {})  # nothing changed, so nothing is copied and no version is made
        os.utime(source, (START + 2 * DAY, START + 2 * DAY))  # touched, with the same text: still no version
        self.assertEqual((sync.sync(), self.kept("lock")), ({}, []))
        self.assertEqual(copy.stat().st_mtime_ns, source.stat().st_mtime_ns)

    def test_a_changed_note_keeps_its_old_version_out_of_search(self):
        """Overwriting the copy loses what the note said before; searching old versions returns stale text beside the fix."""
        self.note("port", "The dashboard runs on port 3000.", at=1)
        sync.sync()
        self.note("port", "The dashboard runs on port 3001.", at=2)
        self.assertEqual(sync.sync(), {"notes": (0, 1, 0)})
        self.assertEqual(self.kept("port"), ["The dashboard runs on port 3000."])
        hits = search.search("dashboard", retired=True)
        self.assertEqual([(h.status, h.body.strip()) for h in hits], [("live", "The dashboard runs on port 3001.")])
        rows = index.connect().execute("SELECT status FROM doc WHERE name = 'port' ORDER BY 1").fetchall()
        self.assertEqual(rows, [("live",), ("superseded",)])

    def test_one_version_is_kept_per_day(self):
        """Keeping every draft of a file rewritten all day fills the disk; keeping none loses the day."""
        for text, at in (("A", 1.1), ("B", 1.2), ("C", 1.3), ("D", 2.1)):
            self.note("state", text, at=at)
            sync.sync()
        self.assertEqual(self.kept("state"), ["C"])  # the last text of day one; D is the current copy
        self.note("state", "E", at=3.1)
        sync.sync()
        self.assertEqual(self.kept("state"), ["C", "D"])

    def test_a_note_removed_at_its_source_is_retired_and_never_deleted(self):
        """Deleting the copy with the source loses the memory; leaving it live keeps returning a note its agent dropped."""
        source = self.note("target", "The target is the billing team.", at=1)
        self.note("other", "Unrelated.", at=1)
        sync.sync()
        source.unlink()
        self.assertEqual(sync.sync(), {"notes": (0, 0, 1)})
        self.assertEqual(self.kept("target"), ["The target is the billing team."])
        self.assertEqual(search.search("target billing"), [])
        self.assertEqual([(h.name, h.status) for h in search.search("target billing", retired=True)], [("target", "removed")])
        self.note("target", "The target is the search team.", at=5)  # the agent writes the note again
        self.assertEqual([(h.status, h.body.strip()) for h in search.search("target", retired=True)],
                         [("live", "The target is the search team.")])
        self.assertEqual(self.kept("target"), ["The target is the billing team."])

    def test_a_missing_folder_retires_nothing(self):
        """An unplugged drive, or a typo in ukb.toml, would otherwise retire every record of that origin."""
        self.note("lock", "Take the lock.")
        sync.sync()
        self.notes.rename(self.base / "moved")
        self.assertEqual(sync.sync(), {})
        self.assertEqual([h.name for h in search.search("lock")], ["lock"])

    def test_dot_files_are_not_records(self):
        """Finder's ._ files and dot folders would be stored, and searched, as notes."""
        self.note("lock", "Take the lock.")
        self.note("._lock", "junk about the lock")
        self.note("x", "more about the lock", folder=self.notes / ".git")
        self.assertEqual(sync.sync(), {"notes": (1, 0, 0)})
        self.assertEqual([h.name for h in search.search("lock")], ["lock"])

    def test_search_brings_in_a_change_a_rename_and_an_edit_that_keeps_its_time(self):
        """A search that answers from the last copy returns what the note said before the agent corrected it."""
        path = self.note("a", "first text", at=1)
        self.assertEqual(search.search("first")[0].stem, "a")
        moved = path.rename(self.notes / "b.md")
        self.assertEqual([h.stem for h in search.search("first")], ["b"])
        before = moved.stat()
        moved.write_text(moved.read_text() + "more\n")
        os.utime(moved, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(search.search("more")[0].stem, "b")
        for hour, text in enumerate(("alpha", "beta", "gamma")):  # the third rewrite of a day leaves the file count as it was
            self.note("c", text, at=3 + hour / 24)
            self.assertEqual([h.body.strip() for h in search.search(text)], [text])

    def test_the_first_root_keeps_a_file_matched_twice(self):
        """Two roots over one folder would copy every file twice and return each result twice."""
        (self.notes / "sub").mkdir()
        (self.notes / "sub" / "raw.md").write_text("the lock rule\n")
        self.roots('[[root]]\nname = "sub"\npath = "{notes}/sub"\ntype = "session"\nagent = "wing"\n'
                   '[[root]]\nname = "notes"\npath = "{notes}"\n')
        self.assertEqual([(h.root, h.type, h.agent) for h in search.search("lock rule")], [("sub", "session", "wing")])

    def test_a_star_in_a_root_path_gives_one_origin_per_folder(self):
        """Without it every project folder needs its own block in ukb.toml, and a new project goes unread."""
        for project in ("alpha", "beta", "-tmp-scratch"):  # Claude Code names a folder outside home with a leading dash
            self.note("n", f"the lock rule in {project}", folder=self.base / "projects" / project / "memory")
        self.roots('[[root]]\npath = "{base}/projects/*/memory"\n')
        self.assertEqual(sorted(h.root for h in search.search("lock rule")), ["alpha", "beta", "tmp-scratch"])
        for bad in ('name = "own"\npath = "{notes}"', 'name = "../up"\npath = "{notes}"', 'name = "nowhere"',
                    'name = "x"\npath = "{notes}"\n[[root]]\nname = "x"\npath = "{base}"'):
            self.roots("[[root]]\n" + bad + "\n")
            with self.assertRaises(ValueError, msg=bad):  # own is kept for ukb remember; a name is one folder name
                store.roots()

    def test_a_relative_root_starts_at_the_home_folder(self):
        """Taken from wherever the command happens to run, a relative path reads another folder, or none."""
        self.note("lock", "the lock rule")
        self.roots('[[root]]\nname = "notes"\npath = "../notes"\n')
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.base.parent)
        self.assertEqual([h.name for h in search.search("lock rule")], ["lock"])

    def test_the_examples_work_as_the_readme_says(self):
        """A README whose first commands fail is worse than none, and nobody would notice the examples break."""
        shutil.copytree(EXAMPLES, self.base / "examples")
        shutil.copy(EXAMPLES / "ukb.toml", store.HOME / "ukb.toml")
        found = lambda q, **kw: [f"{h.root}/{h.stem}" for h in search.search(q, k=2, per_doc=1, **kw)]
        self.assertEqual(found("which port does the dashboard run on")[0], "agent-memory/project_dashboard")
        self.assertEqual(found("operations"), ["wiki/backups"])              # a tag, from a header in other words
        self.assertEqual(found("failed upload retried")[0], "wiki/uploads")  # and not the wiki's own index page
        self.assertEqual(found("ship on a Friday")[0], "rules/AGENTS")
        self.assertEqual(found("export weekly disk")[0], "logs/2026-01-15-standup")
        self.assertEqual(found("backup", type="concept"), ["wiki/backups"])
        call = search.search("move the export to Sunday", type="source")[0]
        self.assertEqual(call.body.count("me:"), 1)  # the line the transcriber resent twice is kept once
        self.assertEqual(lint.lint(lambda line: None), 0)

    def test_init_is_safe_to_run_twice(self):
        """A second init that rewrites ukb.toml would drop the roots the user listed."""
        config = store.init()
        config.write_text("# mine\n")
        self.assertEqual(store.init().read_text(), "# mine\n")


class Recall(Store):
    def test_search_returns_the_original_text_and_its_line(self):
        """A result that is a rewrite, or that points at the wrong line, cannot be checked against the file."""
        source = self.note("backup", "intro\n\n## Rule\nTake a backup before any schema change.")
        hit = search.search("schema backup")[0]
        self.assertIn("Take a backup before any schema change.", hit.body)
        self.assertEqual(Path(hit.path).read_bytes(), source.read_bytes())
        self.assertIn(store.HOME / "store", Path(hit.path).parents)  # the hit is the copy, which one permission covers
        self.assertEqual(Path(hit.path).read_text().split("\n")[hit.line - 1], "## Rule")
        self.assertEqual((hit.root, hit.name, hit.type, hit.heading), ("notes", "backup", "reference", "Rule"))

    def test_a_file_with_no_header_is_known_by_its_first_heading(self):
        """Without a header a file would be listed by its file name alone, and its title words would find nothing."""
        (self.notes / "r1.md").write_text("# Door report\n\nintro\n\n## Numbers\n23 forms were sent\n")
        self.assertIn("Numbers", [h.heading for h in search.search("door report")])
        tree.write()
        self.assertIn("[r1](", (store.HOME / "index" / "notes-knowledge.md").read_text())
        self.assertIn(": Door report", (store.HOME / "index" / "notes-knowledge.md").read_text())

    def test_a_header_in_another_tool_s_words_is_understood(self):
        """Notes kept by another tool say title, summary, updated and tags. Read only in this project's own
        words, they get no description, today's date, and tags that no search can find."""
        (self.notes / "backups.md").write_text(
            "---\ntitle: Backups\ntags: [operations, database]\nsummary: When a backup is taken\n"
            "created: 2026-01-05\nupdated: 2026-02-01\n---\nBefore any schema change.\n")
        (self.notes / "ports.md").write_text("---\ntitle: Ports in use\ntags:\n  - network\n  - staging\n---\nThe dashboard is on 3001.\n")
        hit = search.search("operations")[0]
        self.assertEqual((hit.name, hit.date), ("backups", "2026-02-01"))
        self.assertEqual([h.name for h in search.search("staging network")], ["ports"])
        tree.write()
        lines = (store.HOME / "index" / "notes-knowledge.md").read_text()
        self.assertIn(", 2026-02-01: When a backup is taken", lines)
        self.assertIn(": Ports in use", lines)

    def test_one_file_cannot_fill_the_results(self):
        """A long file with many matching sections would push every other record out of the top results."""
        self.note("long", "\n".join(f"## Lock rule {i}\nthe lock rule, the lock rule" for i in range(6)))
        self.note("short", "one mention of the lock rule, in a longer run of other words that say nothing about it")
        self.assertEqual([h.name for h in search.search("lock rule", k=3)], ["long", "long", "short"])

    def test_a_retired_record_leaves_search(self):
        """If a replaced fact still comes back beside its fix, the reader cannot tell which one is true."""
        self.note("port-old", "The dashboard runs on port 3000 in staging.", extra="status: superseded\nsuperseded_by: port\n")
        self.note("port", "The dashboard runs on port 3001 in staging.")
        self.note("port", "The dashboard runs on port 8080 in staging.", folder=self.base / "old")
        self.roots('[[root]]\nname = "notes"\npath = "{notes}"\n'
                   '[[root]]\nname = "old"\npath = "{base}/old"\nstatus = "superseded"\n')
        self.assertEqual([(h.root, h.name) for h in search.search("dashboard port staging")], [("notes", "port")])
        everything = {(h.root, h.name, h.status) for h in search.search("dashboard port staging", retired=True)}
        self.assertEqual(everything, {("notes", "port", "live"), ("notes", "port-old", "superseded"),
                                      ("old", "port", "superseded")})

    def test_a_weak_match_is_said(self):
        """A search that always returns its best gives no sign when nothing in the store answers the question."""
        self.note("backup", "Take a backup before any schema change.")
        gone, per_hit = search.strength("schema backup", search.search("schema backup"))
        self.assertEqual((gone, search.weak(per_hit)), ([], False))
        q = "What temperature should sourdough bread be baked before a backup?"
        hits = search.search(q)
        gone, per_hit = search.strength(q, hits)
        self.assertEqual(len(hits), 1)  # two words match, so a section still comes back
        self.assertEqual(gone, ["temperature", "sourdough", "bread", "baked"])
        self.assertTrue(search.weak(per_hit))
        self.assertTrue(search.weak([]))

    def test_one_missing_word_is_not_a_weak_match_in_a_small_store(self):
        """Weighing words by rarity alone lets one word that is in no file outweigh four that match, in a new store."""
        self.note("retries", "Allow 3 retries for a failed upload.", desc="how many retries a failed upload gets")
        self.note("counting", "Never count many retries of a failed upload as one.", desc="when to count")
        q = "How many retries per failed upload?"
        gone, per_hit = search.strength(q, search.search(q))
        self.assertEqual((gone, per_hit[0][:2], search.weak(per_hit)), (["per"], (4, 5), False))

    def test_dates_and_the_since_filter(self):
        """A date taken from the wrong place files an old call as new, and --since then returns it."""
        self.note("2026-01-05_call", "the lock question came up", extra="date: 2026-03-01\n")
        self.note("2026-02-07_call", "the lock question came up again")
        self.assertEqual({h.name: h.date for h in search.search("lock question")},
                         {"2026-01-05_call": "2026-03-01", "2026-02-07_call": "2026-02-07"})
        self.assertEqual([h.name for h in search.search("lock question", since="2026-02-15")], ["2026-01-05_call"])
        self.assertEqual([h.name for h in search.search("lock question", until="2026-02-15")], ["2026-02-07_call"])
        with self.assertRaises(ValueError):  # compared as text, "yesterday" would return every record
            search.search("lock question", since="yesterday")

    def test_tier_and_type_filters(self):
        """A filter that is ignored returns notes when only raw sources were asked for."""
        self.note("rule", "the lock rule", type="feedback")
        (self.notes / "call.md").write_text("[0:01] them: what is the lock rule\n")
        self.roots('[[root]]\nname = "notes"\npath = "{notes}"\ntype = "source"\n')
        self.assertEqual([h.name for h in search.search("lock rule", tier="source")], ["call"])
        self.assertEqual([h.name for h in search.search("lock rule", tier="profile")], ["rule"])
        self.assertEqual([h.name for h in search.search("lock rule", type="feedback")], ["rule"])
        with self.assertRaises(ValueError):
            search.search("lock rule", tier="nonsense")
        self.note("idea", "a thought about the lock rule", type="concept")  # a type word from somebody else's notes
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["search", "lock rule", "--type", "concept"])
        self.assertEqual([line.split(":")[0].split("/")[-1] for line in out.getvalue().split("\n") if "[notes]" in line],
                         ["idea.md"])

    def test_a_raw_source_is_cleaned_in_the_index_and_never_in_a_file(self):
        """Cleaning the file itself would change a record that must stay word for word."""
        log = "[0:01] me: The plan.\n[0:02] me: The plan. It is a weekly plan.\n"
        (self.notes / "call.md").write_text(log)
        self.roots('[[root]]\nname = "notes"\npath = "{notes}"\ntype = "source"\n')
        hit = search.search("weekly plan")[0]
        self.assertEqual((hit.body.strip(), hit.line), ("[0:02] me: The plan. It is a weekly plan.", 2))
        self.assertEqual(((self.notes / "call.md").read_text(), Path(hit.path).read_text()), (log, log))

    def test_a_root_can_name_its_own_index_file(self):
        """A wiki's index page lists every other page. Searched, it comes back for almost any question in place of the page."""
        wiki = self.base / "wiki"
        self.note("uploads", "A failed upload is retried three times.", folder=wiki)
        (wiki / "index.md").write_text("# Index\n- [Uploads](uploads.md): how failed uploads are retried\n- [Old](gone.md): dropped\n")
        self.roots('[[root]]\nname = "wiki"\npath = "{base}/wiki"\nindex = "index.md"\n')
        self.assertEqual([h.name for h in search.search("failed uploads retried")], ["uploads"])
        out = []
        self.assertEqual(lint.lint(out.append), 1)
        self.assertIn("wiki: the index points at a file that is gone: gone.md", "\n".join(out))
        tree.write()
        self.assertNotIn("[index](", (store.HOME / "index" / "wiki-knowledge.md").read_text())

    def test_links_resolve_inside_one_origin(self):
        """A link must not resolve to a note of the same name in another project, and a nested list is not a link."""
        self.note("a_note", "see [[b-note]] and [[missing]] and [[b-note|the other]]; data [[1, 2], [3]]")
        self.note("b_note", "plain")
        self.note("missing", "elsewhere", folder=self.base / "other")
        self.roots('[[root]]\nname = "notes"\npath = "{notes}"\n[[root]]\nname = "other"\npath = "{base}/other"\n')
        got = index.connect().execute(
            "SELECT link.target, d.name FROM link LEFT JOIN doc d ON d.id = link.dst ORDER BY 1").fetchall()
        self.assertEqual(got, [("b-note", "b_note"), ("missing", None)])

    def test_an_agent_with_no_file_access_can_read_the_text_and_the_versions(self):
        """With only a path and a snippet, an agent that cannot open files finds a memory and cannot read it."""
        self.note("backup", "## Rule\nTake a backup first.\nKeep the last three backups.", at=1)
        sync.sync()
        self.note("backup", "## Rule\nTake a backup first.\nKeep the last three backups.\nTest a restore each month.", at=2)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["search", "backup first", "--full"])
            cli.main(["history", "backup"])
        text = out.getvalue()
        self.assertIn("Keep the last three backups.\nTest a restore each month.", text)
        self.assertEqual([line.split()[2] for line in text.split("\n") if line.startswith("[notes] backup")],
                         ["live", "superseded"])


class Write(Store):
    def test_remember_never_overwrites_and_checks_the_header(self):
        """An agent that writes a second note under an old name would silently destroy the first."""
        store.remember("feedback", "units", 'Always state the unit: "ms", never a bare number', "the user, 2026-01-15",
                       "State the unit with every number.")
        hit = search.search("unit number")[0]
        self.assertEqual((hit.root, hit.type, hit.name), ("own", "feedback", "units"))
        self.assertEqual(store.front(Path(hit.path).read_text())[0]["description"],
                         'Always state the unit: "ms", never a bare number')
        for bad in (dict(name="units"), dict(type="rule"), dict(name="../escape"), dict(description="two\nlines"),
                    dict(source=" "), dict(body=" "), dict(date="yesterday")):
            args = dict(type="project", name="other", description="d", source="s", body="b") | bad
            with self.assertRaises(ValueError, msg=bad):
                store.remember(**args)
        self.assertEqual(len(list((store.HOME / "store").rglob("*.md"))), 1)

    def test_retire_keeps_the_text_and_takes_the_record_out_of_search(self):
        """Deleting a replaced fact loses the history; leaving it live returns it beside its fix."""
        store.remember("project", "port-v1", "old port", "the user", "The dashboard runs on port 3000.")
        store.remember("project", "port-v2", "new port", "the user", "The dashboard runs on port 3001.")
        path = store.retire("port-v1", by="port-v2")
        fm, _ = store.front(path.read_text())
        self.assertEqual((fm["status"], fm["superseded_by"], fm["name"]), ("superseded", "port-v2", "port-v1"))
        self.assertIn("The dashboard runs on port 3000.", path.read_text())
        self.assertEqual([h.name for h in search.search("dashboard")], ["port-v2"])
        store.retire("port-v1")  # a second call replaces the field where it stands
        self.assertEqual(path.read_text().count("status:"), 1)
        self.assertEqual(store.front(path.read_text())[0]["status"], "expired")
        self.note("copied", "A note an agent wrote in its own folder.")
        sync.sync()
        (store.HOME / "store" / "own" / "project" / "bare.md").write_text("a file somebody dropped in, with no header\n")
        for name in ("not-here", "copied", "bare"):  # a copy is corrected where it came from, never here
            with self.assertRaises(ValueError, msg=name):
                store.retire(name)


class Tree(Store):
    def test_root_index_stays_under_the_cap_and_reaches_every_live_record(self):
        """An index past the size an agent loads is cut without notice, and the records below the cut are never seen."""
        for i in range(150):
            self.note(f"rule-{i:03}", desc="a standing rule " + "that goes on " * 20, type="feedback")
        self.note("fact", type="project")
        self.note("gone", extra="status: expired\n")
        text = tree.write()[0].read_text()
        self.assertLessEqual(text.count("\n"), tree.CAP_LINES)
        self.assertLessEqual(len(text.encode()), tree.CAP_BYTES)
        groups = list((store.HOME / "index").glob("*.md"))
        reachable = text + "".join(p.read_text() for p in groups)
        for name in ["fact"] + [f"rule-{i:03}" for i in range(150)]:
            self.assertIn(f"[{name}](", reachable)
        self.assertNotIn("[gone](", reachable)
        for group in groups:
            self.assertIn(str(group), text)  # every group file is linked from the root

    def test_profile_is_shown_in_full_while_it_fits(self):
        """The standing rules are the lines every session must see. Behind a link, they go unread."""
        self.note("units", desc="always state the unit", type="feedback")
        self.note("fact", type="project")
        text = tree.write()[0].read_text()
        self.assertIn("[units](", text)
        self.assertNotIn("[fact](", text)


class Lint(Store):
    def test_lint_counts_what_is_broken(self):
        """A lint that passes a dead link or a made up type lets the store rot with nobody seeing it."""
        self.note("ok", "see [[ok]] and [[dropped]]")
        self.note("dropped", "a note the agent will drop", at=1)
        self.assertEqual(lint.lint(lambda line: None), 0)
        dropped = self.note("dropped", "a note the agent will drop, in its second version", at=2)
        self.assertEqual(lint.lint(lambda line: None), 0)  # a record with an older version still resolves to the live one
        dropped.unlink()  # the link now points at a record that was removed: the copy is kept, the link is dead
        self.note("bad", "see [[nowhere]]", type="rule", extra="superseded_by: nobody\n")
        (self.notes / "MEMORY.md").write_text("- [Ok](ok.md) one\n- [Old](deleted.md) two\n")
        out = []
        self.assertEqual(lint.lint(out.append), 5)  # a type word of the user's own is noted, and is not a fault
        text = "\n".join(out)
        for expected in ("[[nowhere]]", "[[dropped]] in ok (the record was removed; a copy is kept)", "notes: rule 1", "'nobody'",
                         "deleted.md", "bad.md"):
            self.assertIn(expected, text)


if __name__ == "__main__":
    unittest.main()
