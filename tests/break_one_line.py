#!/usr/bin/env python3
"""Proof that the tests can fail: put one mistake at a time into a copy of the package
and confirm that the test which names that mistake fails. Run: python3 tests/break_one_line.py

When the code changes, a line below may no longer be found. That prints SETUP: update the line.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
M = [  # (file, [(old, new)], the test that must fail)
    ("store.py", [(r'r"^[ \t]*([A-Za-z_]+):[ \t]*(\S.*)$"', r'r"^([A-Za-z_]+):[ \t]*(\S.*)$"')], "test_header_reads_nested_and_quoted_fields"),
    ("store.py", [("value = json.loads(value) if value[0] == '\"' else value[1:-1]", "value = value[1:-1]")], "test_header_reads_nested_and_quoted_fields"),
    ("store.py", [("h = None if fenced else HEAD.match(line)", "h = HEAD.match(line)")], "test_comment_in_a_code_fence_is_not_a_heading"),
    ("store.py", [('            if "".join(buf).strip():\n                yield heading, start, "\\n".join(buf)', '            if "".join(buf).strip():\n                yield heading, start, "\\n".join(buf[:-1])')], "test_sections_keep_every_line"),
    ("store.py", [("if before and said.startswith(before[:40]):", "if False:")], "test_resent_transcript_lines_collapse"),
    ("search.py", [('" OR ".join', '" AND ".join')], "test_query_is_any_of_the_content_words"),
    ("search.py", [("    if not retired:", "    if False:")], "test_a_retired_record_leaves_search"),
    ("search.py", [("< WEAK", "< 0")], "test_a_weak_match_is_said"),
    ("search.py", [("return [w for w in asked if not df[w]], per_hit", "return [], per_hit")], "test_a_weak_match_is_said"),
    ("search.py", [("if seen[hit.path] <= per_doc:", "if True:")], "test_one_file_cannot_fill_the_results"),
    ("search.py", [('("d.date >= ?", since)', '("d.date <= ?", since)')], "test_dates_and_the_since_filter"),
    ("search.py", [("if types := [type] if type else list(store.TIERS[tier]) if tier else []:", "if types := []:")], "test_tier_and_type_filters"),
    ("index.py", [("return now != known", "return len(now) != len(known)")], "test_index_notices_a_rename_and_an_edit_that_keeps_its_time"),
    ("index.py", [("SELECT path, bytes, mtime FROM doc", "SELECT path, 0, mtime FROM doc"), ("st.st_size, st.st_mtime_ns", "0, st.st_mtime_ns")], "test_index_notices_a_rename_and_an_edit_that_keeps_its_time"),
    ("index.py", [('lines = list(enumerate(text.split("\\n"), 1))[skip:]', 'lines = list(enumerate(text.split("\\n")[skip:], 1))')], "test_search_returns_the_original_text_and_its_line"),
    ("index.py", [('if rec["type"] == "source":', "if False:")], "test_a_raw_source_is_cleaned_in_the_index_and_never_in_the_file"),
    ("index.py", [(r'LINK = re.compile(r"\[\[(\w[\w .-]*?)(?:[|#][^\]]*)?\]\]")', r'LINK = re.compile(r"\[\[([^\]|#]+)")')], "test_links_resolve_inside_one_root"),
    ("index.py", [("WHERE d.root = s.root\n                AND replace", "WHERE replace")], "test_links_resolve_inside_one_root"),
    ("store.py", [("if path.is_file() and real not in seen:", "if path.is_file():")], "test_the_first_root_keeps_a_file_matched_twice"),
    ("store.py", [('"type": fm.get("type") or defaults.get("type") or "reference"', '"type": fm.get("type") or "reference"')], "test_the_first_root_keeps_a_file_matched_twice"),
    ("store.py", [("names.count(n) > 1", "names.count(n) > 99")], "test_a_star_in_a_root_path_gives_one_root_per_folder"),
    ("store.py", [('part.removeprefix(slug).removeprefix("Documents-")', '"same"')], "test_a_star_in_a_root_path_gives_one_root_per_folder"),
    ("store.py", [("    if owned(name):\n        raise", "    if False:\n        raise")], "test_remember_never_overwrites_and_checks_the_header"),
    ("store.py", [("    if not SLUG.fullmatch(name):\n        raise", "    if False:\n        raise")], "test_remember_never_overwrites_and_checks_the_header"),
    ("store.py", [("    if type not in TYPES:\n        raise", "    if False:\n        raise")], "test_remember_never_overwrites_and_checks_the_header"),
    ("store.py", [("path.write_text(set_fields(path.read_text(), **fields))", "path.read_text()")], "test_retire_keeps_the_text_and_takes_the_record_out_of_search"),
    ("store.py", [("        if not n:\n            block +=", "        if True:\n            block +=")], "test_retire_keeps_the_text_and_takes_the_record_out_of_search"),
    ("store.py", [("    if not config.exists():", "    if True:")], "test_init_is_safe_to_run_twice"),
    ("store.py", [('DATE.findall(str(fm.get("date", ""))) or DATE.findall(str(fm.get("modified", "")))\n             or DATE.findall(rel.as_posix())[-1:]', 'DATE.findall(rel.as_posix())[-1:] or DATE.findall(str(fm.get("date", "")))')], "test_dates_and_the_since_filter"),
    ("tree.py", [("for body in (head + inline + tail, head + tail):", "for body in (head + inline + tail,):")], "test_root_index_stays_under_the_cap_and_reaches_every_live_record"),
    ("tree.py", [("if len(body) <= CAP_LINES and len(text.encode()) <= CAP_BYTES:", "if True:")], "test_root_index_stays_under_the_cap_and_reaches_every_live_record"),
    ("tree.py", [("WHERE status = 'live' AND path NOT LIKE ?", "WHERE path NOT LIKE ?")], "test_root_index_stays_under_the_cap_and_reaches_every_live_record"),
    ("tree.py", [('        if tier == "profile":', "        if False:")], "test_profile_is_shown_in_full_while_it_fits"),
    ("lint.py", [("WHERE link.dst IS NULL AND s.status = 'live'", "WHERE link.dst IS NULL AND 0")], "test_lint_counts_what_is_broken"),
    ("lint.py", [("problems += len(found) if counted else 0", "problems += 0")], "test_lint_counts_what_is_broken"),
    ("lint.py", [("WHERE type NOT IN ({marks})", "WHERE 0 AND type NOT IN ({marks})")], "test_lint_counts_what_is_broken"),
    ("index.py", [("{rec['description'] or rec['title']}", "{rec['description']}")], "test_a_file_with_no_header_is_known_by_its_first_heading"),
    ("tree.py", [("CASE WHEN description = '' THEN title ELSE description END", "description")], "test_a_file_with_no_header_is_known_by_its_first_heading"),
    ("search.py", [("weight = {w: 1 + math.log(", "weight = {w: math.log(")], "test_one_missing_word_is_not_a_weak_match_in_a_small_store"),
]
bad = 0
for file, swaps, test in M:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "p"
        shutil.copytree(SRC / "ukb", work / "ukb", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(SRC / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        target = work / "ukb" / file
        text = target.read_text()
        for old, new in swaps:
            if text.count(old) != 1:
                print(f"SETUP  {file}: expected one match of {old[:50]!r}, found {text.count(old)}")
                bad += 1
            text = text.replace(old, new)
        target.write_text(text)
        run = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=work, capture_output=True, text=True)
        failed = [l.split()[1] for l in run.stderr.split("\n") if l.startswith(("FAIL:", "ERROR:"))]
        ok = test in failed
        bad += not ok
        print(f"{'caught ' if ok else 'MISSED '} {file:10} {swaps[0][1][:46]!r:50} -> {', '.join(sorted(set(failed))) or 'all tests passed'}")
print(f"\n{len(M) - bad} of {len(M)} mistakes caught by the test that names them")
sys.exit(1 if bad else 0)
