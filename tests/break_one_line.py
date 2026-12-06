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
    # how a record is read
    ("store.py", [(r'r"^[ \t]*([A-Za-z_]+):[ \t]*(\S.*)$"', r'r"^([A-Za-z_]+):[ \t]*(\S.*)$"')], "test_header_reads_nested_and_quoted_fields"),
    ("store.py", [("value = json.loads(value) if value[0] == '\"' else value[1:-1]", "value = value[1:-1]")], "test_header_reads_nested_and_quoted_fields"),
    ("store.py", [("h = None if fenced else HEAD.match(line)", "h = HEAD.match(line)")], "test_comment_in_a_code_fence_is_not_a_heading"),
    ("store.py", [('            if "".join(buf).strip():\n                yield heading, start, "\\n".join(buf)', '            if "".join(buf).strip():\n                yield heading, start, "\\n".join(buf[:-1])')], "test_sections_keep_every_line"),
    ("store.py", [("if before and said.startswith(before[:40]):", "if False:")], "test_resent_transcript_lines_collapse"),
    ("store.py", [('else fm.get("type") or defaults.get("type") or "reference"),', 'else fm.get("type") or "reference"),')], "test_the_first_root_keeps_a_file_matched_twice"),
    ("store.py", [('"agent": defaults.get("agent", "")', '"agent": ""')], "test_the_first_root_keeps_a_file_matched_twice"),
    ("store.py", [('for key in ("date", "updated", "modified")]', 'for key in ("modified",)]')], "test_dates_and_the_since_filter"),
    ("store.py", [('for key in ("date", "updated", "modified")]', 'for key in ("date", "modified")]')], "test_a_header_in_another_tool_s_words_is_understood"),
    ("store.py", [('fm.get("description") or fm.get("summary", "")', 'fm.get("description", "")')], "test_a_header_in_another_tool_s_words_is_understood"),
    ("store.py", [('"title": fm.get("title") or next(headings, "")', '"title": next(headings, "")')], "test_a_header_in_another_tool_s_words_is_understood"),
    ("store.py", [('fm.setdefault(key.lower(), ", ".join(', 'fm.setdefault("unused", ", ".join(')], "test_a_header_in_another_tool_s_words_is_understood"),
    ("index.py", [("{rec['description'] or rec['title']} {rec['tags']}", "{rec['description'] or rec['title']}")], "test_a_header_in_another_tool_s_words_is_understood"),
    # which folders are copied from
    ("store.py", [("if n == OWN or not ORIGIN.fullmatch(n))", "if False)")], "test_a_star_in_a_root_path_gives_one_origin_per_folder"),
    ("store.py", [('part.removeprefix(slug).removeprefix("Documents-").lstrip("-")', '"same"')], "test_a_star_in_a_root_path_gives_one_origin_per_folder"),
    ("store.py", [('.removeprefix("Documents-").lstrip("-")', '.removeprefix("Documents-")')], "test_a_star_in_a_root_path_gives_one_origin_per_folder"),
    ("store.py", [("names.count(n) > 1", "names.count(n) > 99")], "test_a_star_in_a_root_path_gives_one_origin_per_folder"),
    ("store.py", [("            if not os.path.isabs(pattern):", "            if False:")], "test_a_relative_root_starts_at_the_home_folder"),
    ("store.py", [("    if not config.exists():", "    if True:")], "test_init_is_safe_to_run_twice"),
    ("store.py", [("yield origin.name, (rel if current else rel.parent), file, current", "yield origin.name, rel, file, current")], "test_a_changed_note_keeps_its_old_version_out_of_search"),
    # copying in
    ("sync.py", [("shutil.copy2(source, part)", "shutil.copy(source, part)")], "test_sync_copies_the_file_with_its_time_and_never_touches_the_source"),
    ("sync.py", [("if copy.read_bytes() == source.read_bytes():", "if False:")], "test_sync_copies_the_file_with_its_time_and_never_touches_the_source"),
    ("sync.py", [("                if (have.st_size, have.st_mtime_ns) == (at.st_size, at.st_mtime_ns):", "                if True:")], "test_a_changed_note_keeps_its_old_version_out_of_search"),
    ("sync.py", [("                keep(origin, rel)\n                changed += 1", "                changed += 1")], "test_a_changed_note_keeps_its_old_version_out_of_search"),
    ("sync.py", [("        if same_day.name != name:", "        if False:")], "test_one_version_is_kept_per_day"),
    ("sync.py", [('folder.glob(f"{written:%Y-%m-%d}T*")', 'folder.glob("*")')], "test_one_version_is_kept_per_day"),
    ("sync.py", [("if copy.is_file() and not store.hidden(rel) and rel not in found:", "if False:")], "test_a_note_removed_at_its_source_is_retired_and_never_deleted"),
    ("sync.py", [("        if not folder.is_dir():", "        if False:")], "test_a_missing_folder_retires_nothing"),
    ("sync.py", [("if p.is_file() and not store.hidden(p.relative_to(folder)) and p.resolve() not in taken}", "if p.is_file() and p.resolve() not in taken}")], "test_dot_files_are_not_records"),
    ("sync.py", [("and not store.hidden(p.relative_to(folder)) and p.resolve() not in taken}", "and not store.hidden(p.relative_to(folder))}")], "test_the_first_root_keeps_a_file_matched_twice"),
    # the index
    ("index.py", [("return now != known", "return len(now) != len(known)")], "test_search_brings_in_a_change_a_rename_and_an_edit_that_keeps_its_time"),
    ("index.py", [("    sync.sync()\n    if stale():", "    if stale():")], "test_search_brings_in_a_change_a_rename_and_an_edit_that_keeps_its_time"),
    ("index.py", [('lines = list(enumerate(text.split("\\n"), 1))[skip:]', 'lines = list(enumerate(text.split("\\n")[skip:], 1))')], "test_search_returns_the_original_text_and_its_line"),
    ("index.py", [('if rec["type"] == "source":', "if False:")], "test_a_raw_source_is_cleaned_in_the_index_and_never_in_a_file"),
    ("index.py", [('rec["status"] = "removed" if removed else "superseded"', 'rec["status"] = "superseded"')], "test_a_note_removed_at_its_source_is_retired_and_never_deleted"),
    ("index.py", [('if not (is_current or removed) or rec["type"] == "index":', 'if rec["type"] == "index":')], "test_a_changed_note_keeps_its_old_version_out_of_search"),
    ("index.py", [('if not (is_current or removed) or rec["type"] == "index":', "if not (is_current or removed):")], "test_a_root_can_name_its_own_index_file"),
    ("store.py", [('"index" if rel.name == defaults.get("index", HAND_INDEX)', '"index" if rel.name == HAND_INDEX')], "test_a_root_can_name_its_own_index_file"),
    ("index.py", [("ORDER BY d.status != 'live', d.status != 'removed', d.date DESC LIMIT 1", "LIMIT 1")], "test_lint_counts_what_is_broken"),
    ("index.py", [(r'LINK = re.compile(r"\[\[(\w[\w .-]*?)(?:[|#][^\]]*)?\]\]")', r'LINK = re.compile(r"\[\[([^\]|#]+)")')], "test_links_resolve_inside_one_origin"),
    ("index.py", [("WHERE d.root = s.root\n                AND replace", "WHERE replace")], "test_links_resolve_inside_one_origin"),
    ("index.py", [("{rec['description'] or rec['title']}", "{rec['description']}")], "test_a_file_with_no_header_is_known_by_its_first_heading"),
    # search
    ("search.py", [('" OR ".join', '" AND ".join')], "test_query_is_any_of_the_content_words"),
    ("search.py", [("    if not retired:", "    if False:")], "test_a_retired_record_leaves_search"),
    ("search.py", [("< WEAK", "< 0")], "test_a_weak_match_is_said"),
    ("search.py", [("return [w for w in asked if not df[w]], per_hit", "return [], per_hit")], "test_a_weak_match_is_said"),
    ("search.py", [("weight = {w: 1 + math.log(", "weight = {w: math.log(")], "test_one_missing_word_is_not_a_weak_match_in_a_small_store"),
    ("search.py", [("if seen[hit.path] <= per_doc:", "if True:")], "test_one_file_cannot_fill_the_results"),
    ("search.py", [('("d.date >= ?", since)', '("d.date <= ?", since)')], "test_dates_and_the_since_filter"),
    ("search.py", [("if types := [type] if type else list(store.TIERS[tier]) if tier else []:", "if types := []:")], "test_tier_and_type_filters"),
    # writing and retiring
    ("store.py", [("    if owned(name):\n        raise", "    if False:\n        raise")], "test_remember_never_overwrites_and_checks_the_header"),
    ("store.py", [("    if not SLUG.fullmatch(name):\n        raise", "    if False:\n        raise")], "test_remember_never_overwrites_and_checks_the_header"),
    ("store.py", [("    if type not in TYPES:\n        raise", "    if False:\n        raise")], "test_remember_never_overwrites_and_checks_the_header"),
    ("store.py", [("path.write_text(set_fields(path.read_text(), **fields))", "path.read_text()")], "test_retire_keeps_the_text_and_takes_the_record_out_of_search"),
    ("store.py", [("        if not n:\n            block +=", "        if True:\n            block +=")], "test_retire_keeps_the_text_and_takes_the_record_out_of_search"),
    ("store.py", [('(HOME / "store" / OWN).glob(f"*/{name}.md")', '(HOME / "store").glob(f"*/{name}.md")')], "test_retire_keeps_the_text_and_takes_the_record_out_of_search"),
    # the index an agent loads
    ("tree.py", [("for body in (head + inline + tail, head + tail):", "for body in (head + inline + tail,):")], "test_root_index_stays_under_the_cap_and_reaches_every_live_record"),
    ("tree.py", [("if len(body) <= CAP_LINES and len(text.encode()) <= CAP_BYTES:", "if True:")], "test_root_index_stays_under_the_cap_and_reaches_every_live_record"),
    ("tree.py", [("WHERE status = 'live' AND type != 'index'", "WHERE type != 'index'")], "test_root_index_stays_under_the_cap_and_reaches_every_live_record"),
    ("tree.py", [("WHERE status = 'live' AND type != 'index'", "WHERE status = 'live'")], "test_a_root_can_name_its_own_index_file"),
    ("tree.py", [('        if tier == "profile":', "        if False:")], "test_profile_is_shown_in_full_while_it_fits"),
    ("tree.py", [("CASE WHEN description = '' THEN title ELSE description END", "description")], "test_a_file_with_no_header_is_known_by_its_first_heading"),
    # lint and the command line
    ("lint.py", [("WHERE s.status = 'live' AND (link.dst IS NULL OR d.status != 'live')", "WHERE s.status = 'live' AND link.dst IS NULL")], "test_lint_counts_what_is_broken"),
    ("lint.py", [("problems += len(found) if counted else 0", "problems += 0")], "test_lint_counts_what_is_broken"),
    ("lint.py", [("AND type NOT IN ({marks}, 'index')", "AND 0")], "test_lint_counts_what_is_broken"),
    ("lint.py", [('[f"{root}: {\', \'.join(types)}" for root, types in own.items()], counted=False)', '[f"{root}: {\', \'.join(types)}" for root, types in own.items()])')], "test_lint_counts_what_is_broken"),
    ("cli.py", [('s.add_argument("--type", help="a built in record type, or any type word your own notes use")', 's.add_argument("--type", choices=store.TYPES)')], "test_tier_and_type_filters"),
    ("cli.py", [('print(hit.body + "\\n" if full else', 'print(hit.body + "\\n" if False else')], "test_an_agent_with_no_file_access_can_read_the_text_and_the_versions"),
]
bad = 0
for file, swaps, test in M:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "p"
        shutil.copytree(SRC / "ukb", work / "ukb", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(SRC / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(SRC / "examples", work / "examples")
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
