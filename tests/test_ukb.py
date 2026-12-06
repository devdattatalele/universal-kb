"""Each test names the mistake it would catch. Run: python3 -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ukb import index, lint, search, store, tree  # noqa: E402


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


class Store(unittest.TestCase):
    """A home folder and one outside root, made fresh for every test. Nothing of the real user is read."""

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

    def note(self, name, body="text", desc="a note", type="reference", folder=None, extra=""):
        path = (folder or self.notes) / f"{name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nname: {name}\ndescription: {desc}\n{extra}metadata:\n  type: {type}\n---\n{body}\n")
        return path


class Recall(Store):
    def test_search_returns_the_original_text_and_its_line(self):
        """A result that is a rewrite, or that points at the wrong line, cannot be checked against the file."""
        path = self.note("lock", "intro\n\n## Rule\nTake the mkdir lock before any regress run.")
        hit = search.search("regress lock")[0]
        self.assertIn("Take the mkdir lock before any regress run.", hit.body)
        self.assertEqual(path.read_text().split("\n")[hit.line - 1], "## Rule")
        self.assertEqual((hit.root, hit.name, hit.type, hit.heading), ("notes", "lock", "reference", "Rule"))

    def test_a_file_with_no_header_is_known_by_its_first_heading(self):
        """Without a header a file would be listed by its file name alone, and its title words would find nothing."""
        (self.notes / "r1.md").write_text("# Door report\n\nintro\n\n## Numbers\n23 forms were sent\n")
        self.assertIn("Numbers", [h.heading for h in search.search("door report")])
        tree.write()
        self.assertIn("[r1](", (store.HOME / "index" / "notes-knowledge.md").read_text())
        self.assertIn(": Door report", (store.HOME / "index" / "notes-knowledge.md").read_text())

    def test_one_file_cannot_fill_the_results(self):
        """A long file with many matching sections would push every other record out of the top results."""
        self.note("long", "\n".join(f"## Lock rule {i}\nthe lock rule, the lock rule" for i in range(6)))
        self.note("short", "one mention of the lock rule, in a longer run of other words that say nothing about it")
        self.assertEqual([h.name for h in search.search("lock rule", k=3)], ["long", "long", "short"])

    def test_a_retired_record_leaves_search(self):
        """If a replaced fact still comes back beside its fix, the reader cannot tell which one is true."""
        self.note("commits-old", "Use 8 to 12 commits per pull request.", extra="status: superseded\nsuperseded_by: commits\n")
        self.note("commits", "Use 6 to 8 commits per pull request.")
        self.note("commits", "Use one commit per pull request.", folder=self.base / "old")
        self.roots('[[root]]\nname = "notes"\npath = "{notes}"\n'
                   '[[root]]\nname = "old"\npath = "{base}/old"\nstatus = "superseded"\n')
        self.assertEqual([(h.root, h.name) for h in search.search("commits per pull request")], [("notes", "commits")])
        everything = {(h.root, h.name, h.status) for h in search.search("commits per pull request", retired=True)}
        self.assertEqual(everything, {("notes", "commits", "live"), ("notes", "commits-old", "superseded"),
                                      ("old", "commits", "superseded")})

    def test_a_weak_match_is_said(self):
        """A search that always returns its best gives no sign when nothing in the store answers the question."""
        self.note("lock", "Take the mkdir lock before any regress run.")
        gone, per_hit = search.strength("regress lock", search.search("regress lock"))
        self.assertEqual((gone, search.weak(per_hit)), ([], False))
        q = "What temperature should sourdough bread be baked before a regress?"
        hits = search.search(q)
        gone, per_hit = search.strength(q, hits)
        self.assertEqual(len(hits), 1)  # two words match, so a section still comes back
        self.assertEqual(gone, ["temperature", "sourdough", "bread", "baked"])
        self.assertTrue(search.weak(per_hit))
        self.assertTrue(search.weak([]))

    def test_one_missing_word_is_not_a_weak_match_in_a_small_store(self):
        """Weighing words by rarity alone lets one word that is in no file outweigh four that match, in a new store."""
        self.note("commits", "Use 6 to 8 commits for a pull request.", desc="how many commits a pull request gets")
        self.note("squash", "Never squash many commits of a pull request into one.", desc="when to squash")
        q = "How many commits per pull request?"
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


class Index(Store):
    def test_index_notices_a_rename_and_an_edit_that_keeps_its_time(self):
        """Counting files and looking for newer ones misses a rename, and a restore that keeps the old time."""
        path = self.note("a", "first text")
        index.build()
        self.assertFalse(index.stale())
        moved = path.rename(self.notes / "b.md")
        self.assertTrue(index.stale())
        index.build()
        before = moved.stat()
        moved.write_text(moved.read_text() + "more\n")
        os.utime(moved, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertTrue(index.stale())
        self.assertEqual(search.search("more")[0].stem, "b")  # search rebuilt the index by itself

    def test_a_raw_source_is_cleaned_in_the_index_and_never_in_the_file(self):
        """Cleaning the file itself would change a record that must stay word for word."""
        log = "[0:01] me: The lock.\n[0:02] me: The lock. It is a mkdir lock.\n"
        (self.notes / "call.md").write_text(log)
        self.roots('[[root]]\nname = "notes"\npath = "{notes}"\ntype = "source"\n')
        hit = search.search("mkdir lock")[0]
        self.assertEqual((hit.body.strip(), hit.line), ("[0:02] me: The lock. It is a mkdir lock.", 2))
        self.assertEqual((self.notes / "call.md").read_text(), log)

    def test_the_first_root_keeps_a_file_matched_twice(self):
        """Two roots over one folder would index every file twice and return each result twice."""
        (self.notes / "sub").mkdir()
        (self.notes / "sub" / "raw.md").write_text("the lock rule\n")
        self.roots('[[root]]\nname = "sub"\npath = "{notes}/sub"\ntype = "session"\n'
                   '[[root]]\nname = "notes"\npath = "{notes}"\n')
        self.assertEqual([(h.root, h.type) for h in search.search("lock rule")], [("sub", "session")])

    def test_a_star_in_a_root_path_gives_one_root_per_folder(self):
        """Without it every project folder needs its own block in ukb.toml, and a new project goes unread."""
        for project in ("alpha", "beta"):
            self.note("n", f"the lock rule in {project}", folder=self.base / "projects" / project / "memory")
        self.roots('[[root]]\npath = "{base}/projects/*/memory"\n')
        self.assertEqual(sorted(h.root for h in search.search("lock rule")), ["alpha", "beta"])
        self.roots('[[root]]\nname = "store"\npath = "{notes}"\n')
        with self.assertRaises(ValueError):  # a root may not take the name of the owned folder
            store.roots()
        self.roots('[[root]]\nname = "nowhere"\n')
        with self.assertRaises(ValueError):
            store.roots()

    def test_links_resolve_inside_one_root(self):
        """A link must not resolve to a note of the same name in another project, and a nested list is not a link."""
        self.note("a_note", "see [[b-note]] and [[missing]] and [[b-note|the other]]; data [[1, 2], [3]]")
        self.note("b_note", "plain")
        self.note("missing", "elsewhere", folder=self.base / "other")
        self.roots('[[root]]\nname = "notes"\npath = "{notes}"\n[[root]]\nname = "other"\npath = "{base}/other"\n')
        got = index.connect().execute(
            "SELECT link.target, d.name FROM link LEFT JOIN doc d ON d.id = link.dst ORDER BY 1").fetchall()
        self.assertEqual(got, [("b-note", "b_note"), ("missing", None)])

    def test_init_is_safe_to_run_twice(self):
        """A second init that rewrites ukb.toml would drop the roots the user listed."""
        config = store.init()
        config.write_text("# mine\n")
        self.assertEqual(store.init().read_text(), "# mine\n")


class Write(Store):
    def test_remember_never_overwrites_and_checks_the_header(self):
        """An agent that writes a second note under an old name would silently destroy the first."""
        store.remember("feedback", "no-dashes", 'Never use a dash: "ever"', "the user, 2026-07-30", "No dashes in prose.")
        hit = search.search("dashes prose")[0]
        self.assertEqual((hit.root, hit.type, hit.name), ("store", "feedback", "no-dashes"))
        self.assertEqual(store.front(Path(hit.path).read_text())[0]["description"], 'Never use a dash: "ever"')
        for bad in (dict(name="no-dashes"), dict(type="rule"), dict(name="../escape"), dict(description="two\nlines"),
                    dict(source=" "), dict(body=" "), dict(date="yesterday")):
            args = dict(type="project", name="other", description="d", source="s", body="b") | bad
            with self.assertRaises(ValueError, msg=bad):
                store.remember(**args)
        self.assertEqual(len(list((store.HOME / "store").rglob("*.md"))), 1)

    def test_retire_keeps_the_text_and_takes_the_record_out_of_search(self):
        """Deleting a replaced fact loses the history; leaving it live returns it beside its fix."""
        store.remember("feedback", "commits-v1", "old rule", "the user", "Use 8 to 12 commits.")
        store.remember("feedback", "commits-v2", "new rule", "the user", "Use 6 to 8 commits.")
        path = store.retire("commits-v1", by="commits-v2")
        fm, _ = store.front(path.read_text())
        self.assertEqual((fm["status"], fm["superseded_by"], fm["name"]), ("superseded", "commits-v2", "commits-v1"))
        self.assertIn("Use 8 to 12 commits.", path.read_text())
        self.assertEqual([h.name for h in search.search("commits")], ["commits-v2"])
        store.retire("commits-v1")  # a second call replaces the field where it stands
        self.assertEqual(path.read_text().count("status:"), 1)
        self.assertEqual(store.front(path.read_text())[0]["status"], "expired")
        with self.assertRaises(ValueError):
            store.retire("not-here")
        (store.HOME / "store" / "feedback" / "bare.md").write_text("a file somebody dropped in, with no header\n")
        with self.assertRaises(ValueError):
            store.retire("bare")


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
        self.note("no-dashes", desc="never use a dash", type="feedback")
        self.note("fact", type="project")
        text = tree.write()[0].read_text()
        self.assertIn("[no-dashes](", text)
        self.assertNotIn("[fact](", text)


class Lint(Store):
    def test_lint_counts_what_is_broken(self):
        """A lint that passes a dead link or a made up type lets the store rot with nobody seeing it."""
        self.note("ok", "see [[ok]]")
        self.assertEqual(lint.lint(lambda line: None), 0)
        self.note("bad", "see [[nowhere]]", type="rule", extra="superseded_by: nobody\n")
        (self.notes / "MEMORY.md").write_text("- [Ok](ok.md) one\n- [Old](deleted.md) two\n")
        out = []
        self.assertEqual(lint.lint(out.append), 5)
        text = "\n".join(out)
        for expected in ("[[nowhere]]", "'rule'", "'nobody'", "deleted.md", "bad.md"):
            self.assertIn(expected, text)


if __name__ == "__main__":
    unittest.main()
