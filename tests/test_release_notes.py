#!/usr/bin/env python3
"""scripts/release_notes.py: descriptive notes built from merged PR descriptions.

Run: python tests/test_release_notes.py
No network: GitHub is replaced by a fake fetcher.
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import release_notes as rn  # noqa: E402

URL = "https://github.com/o/r/pull/"
COMPARE = "**Full Changelog**: https://github.com/o/r/compare/v1.0.0-prod...v1.1.0-prod"


def generated(*prs):
    """A body shaped like GitHub's generated release notes."""
    lines = ["## What's Changed"]
    lines += [f"* {title} by @{who} in {URL}{n}" for n, title, who in prs]
    lines += ["", "## New Contributors", f"* @new made their first contribution in {URL}999"]
    return "\n".join(lines + ["", "", COMPARE])


def build(prs, bodies):
    return rn.build_notes(generated(*prs), lambda n: bodies[n])


class Describe(unittest.TestCase):
    def test_release_note_section_wins_and_keeps_all_paragraphs(self):
        body = "## Summary\nInternal detail.\n\n## Release note\nFirst.\n\nSecond.\n\n## Test plan\n- x"
        self.assertEqual(rn.describe(body), ["First.", "Second."])

    def test_untouched_template_comment_falls_back_to_summary(self):
        body = "## Summary\nAdds login.\r\n\r\n## Release note\n<!-- one to three\nsentences -->\n"
        self.assertEqual(rn.describe(body), ["Adds login."])

    def test_release_note_none_means_no_description(self):
        self.assertEqual(rn.describe("## Summary\nRefactor.\n\n## Release note\nNone\n"), [])

    def test_bulleted_summary_is_kept_as_bullets(self):
        body = "## Summary\n- Adds login\n- Adds logout\n\n## Test Plan\n- [ ] run"
        self.assertEqual(rn.describe(body), ["- Adds login", "- Adds logout"])

    def test_body_without_headings_uses_first_paragraph_without_footer(self):
        body = "Follow-up to #78.\nIgnored paths.\n\n\U0001F916 Generated with Claude Code"
        self.assertEqual(rn.describe(body), ["Follow-up to #78. Ignored paths."])

    def test_empty_body_and_docs_lines_give_nothing(self):
        self.assertEqual(rn.describe(None), [])
        self.assertEqual(rn.describe("## Summary\n\nDocs: no impact — x\n"), [])

    def test_long_fallback_text_is_truncated(self):
        (line,) = rn.describe("word " * 500)
        self.assertLessEqual(len(line), rn.MAX_FALLBACK_CHARS + 1)
        self.assertTrue(line.endswith("…"))


class BuildNotes(unittest.TestCase):
    def test_groups_by_type_and_describes_each_change(self):
        notes = build(
            [(1, "fix(auth): stop logout loop", "a"), (2, "feat: add export", "b"),
             (3, "refactor!: drop v1 API", "c"), (4, "Tidy the first-run page", "d")],
            {1: "Loop fixed.", 2: "CSV export.", 3: "v1 is gone.", 4: ""},
        )
        headings = [line for line in notes.splitlines() if line.startswith("## ")]
        self.assertEqual(headings, ["## Breaking changes", "## Features", "## Fixes", "## Other changes"])
        self.assertIn("- **auth:** stop logout loop (#1, by `@a`)\n  Loop fixed.", notes)
        self.assertIn("- add export (#2, by `@b`)\n  CSV export.", notes)
        self.assertTrue(notes.rstrip().endswith(COMPARE))
        self.assertNotIn("#999", notes)

    def test_release_and_sync_prs_are_left_out(self):
        notes = build(
            [(1, "chore(release): promote staging to master", "a"),
             (2, "chore(staging): sync staging with master [skip ci]", "a")],
            {},
        )
        self.assertNotIn("#1", notes)
        self.assertIn("No user-facing changes", notes)
        self.assertIn(COMPARE, notes)

    def test_mentions_in_descriptions_do_not_notify_anyone(self):
        notes = build([(1, "fix: bump @types/node", "a")], {1: "Thanks @octocat, mail a@b.com"})
        self.assertIn("`@types/node`", notes)
        self.assertIn("Thanks `@octocat`, mail a@b.com", notes)

    def test_unreadable_pr_keeps_its_title(self):
        def boom(number):
            raise RuntimeError("403")

        notes = rn.build_notes(generated((1, "fix: a thing", "a")), boom)
        self.assertIn("- a thing (#1, by `@a`)", notes)


class Truncation(unittest.TestCase):
    def test_long_text_is_cut_at_a_sentence_end(self):
        (line,) = rn.describe("This sentence ends here. " * 30)
        self.assertTrue(line.endswith("."), line[-30:])
        self.assertFalse(line.endswith("…"))
        self.assertLessEqual(len(line), rn.MAX_FALLBACK_CHARS)

    def test_without_a_sentence_end_it_cuts_between_words_and_says_so(self):
        (line,) = rn.describe("alpha beta gamma delta " * 40)
        self.assertTrue(line.endswith("…"))
        self.assertIn(line[:-1].split()[-1], {"alpha", "beta", "gamma", "delta"})


class UpgradeNotes(unittest.TestCase):
    def test_upgrade_note_lines_get_their_own_section_with_the_pr(self):
        notes = build(
            [(1, "feat: x", "a"), (2, "fix: y", "b")],
            {1: "## Release note\nX.\n\n## Upgrade note\nOpen UDP 8189.\n- Run the migrations.",
             2: "## Release note\nY.\n\n## Upgrade note\nNone"},
        )
        section = notes.split("## Upgrade notes")[1]
        self.assertIn("- Open UDP 8189. (#1)", section)
        self.assertIn("- Run the migrations. (#1)", section)
        self.assertNotIn("(#2)", section)

    def test_no_section_when_nobody_wrote_one(self):
        self.assertNotIn("Upgrade notes", build([(1, "fix: y", "a")], {1: "Y."}))

    def test_upgrade_note_is_not_part_of_the_release_note(self):
        self.assertEqual(rn.describe("## Release note\nX.\n\n## Upgrade note\nDo this.\n"), ["X."])


class Breaking(unittest.TestCase):
    def test_a_breaking_change_footer_goes_to_breaking_changes(self):
        notes = build([(1, "feat: new login", "a")], {1: "## Release note\nLogin changed.\n\nBREAKING CHANGE: sessions are reset."})
        self.assertIn("## Breaking changes", notes)

    def test_the_words_in_prose_are_not_a_footer(self):
        notes = build([(1, "fix: x", "a")], {1: "This is not a BREAKING CHANGE for anyone."})
        self.assertNotIn("## Breaking changes", notes)

    def test_unlabelled_breaking_text_gets_a_separate_review_section(self):
        notes = build(
            [(1, "fix(api): header only", "a"), (2, "fix: other", "b")],
            {1: "`/orders` no longer accepts `?token=`.", 2: "Fixes a typo."},
        )
        headings = [line for line in notes.splitlines() if line.startswith("## ")]
        self.assertEqual(headings[0], "## Possible breaking changes (review before publishing)")
        self.assertNotIn("header only", notes.split("## Fixes")[1])
        self.assertIn("no longer accepts", notes.split("## Fixes")[0])

    def test_used_to_return_is_flagged_too(self):
        notes = build([(1, "fix: ready", "a")], {1: "It returns 503 now (it used to return 200)."})
        self.assertIn("## Possible breaking changes", notes)

    def test_a_bang_in_the_title_stays_a_confirmed_breaking_change(self):
        notes = build([(1, "feat!: drop v1", "a")], {1: "It is removed."})
        self.assertIn("## Breaking changes", notes)
        self.assertNotIn("Possible breaking", notes)

    def test_extra_phrases_from_the_repo_settings_are_flagged(self):
        notes = rn.build_notes(generated((1, "fix: x", "a")), lambda n: "Sessions are reset.", extra_breaking=["sessions are reset"])
        self.assertIn("## Possible breaking changes", notes)

    def test_an_ordinary_fix_is_not_flagged(self):
        self.assertNotIn("Possible breaking", build([(1, "fix: x", "a")], {1: "Fixes a crash on empty input."}))


class Emoji(unittest.TestCase):
    PRS = [(1, "feat: a", "a"), (2, "fix: b", "b")]
    BODIES = {1: "A.", 2: "B."}

    def test_the_default_is_plain_text(self):
        notes = build(self.PRS, self.BODIES)
        self.assertTrue(all(ord(c) < 128 for c in notes), notes)

    def test_on_adds_unicode_markers_never_shortcodes(self):
        notes = rn.build_notes(generated(*self.PRS), lambda n: self.BODIES[n], emoji=True)
        self.assertIn(f"## {rn.ICONS['Features']} Features", notes)
        self.assertIn(f"## {rn.ICONS['Fixes']} Fixes", notes)
        self.assertNotIn(":sparkles:", notes)

    def test_a_flag_beats_the_repo_setting(self):
        self.assertIs(rn.resolve_emoji("off", True), False)
        self.assertIs(rn.resolve_emoji("on", False), True)
        self.assertIs(rn.resolve_emoji(None, True), True)
        self.assertIs(rn.resolve_emoji(None, False), False)


class Settings(unittest.TestCase):
    def write(self, text):
        import tempfile
        path = Path(tempfile.mkdtemp()) / "release-notes.json"
        path.write_text(text, encoding="utf-8")
        return path

    def test_defaults_when_there_is_no_file(self):
        s = rn.load_settings(None)
        self.assertEqual((s["emoji"], s["breaking_phrases"], s["staging_branch"]), (False, [], "staging"))

    def test_values_from_the_file(self):
        s = rn.load_settings(self.write('{"emoji": true, "breaking_phrases": ["sessions are reset"], "staging_branch": "dev"}'))
        self.assertEqual((s["emoji"], s["breaking_phrases"], s["staging_branch"]), (True, ["sessions are reset"], "dev"))

    def test_bad_json_or_wrong_types_fall_back_to_defaults(self):
        self.assertIs(rn.load_settings(self.write("{nope"))["emoji"], False)
        s = rn.load_settings(self.write('{"emoji": "yes", "breaking_phrases": "x", "staging_branch": 5}'))
        self.assertEqual((s["emoji"], s["breaking_phrases"], s["staging_branch"]), (False, [], "staging"))


def meta(**kw):
    d = dict(number=40, title="Pushing v1.4.0 (Staging) to Prod", head={"ref": "staging", "sha": "h" * 40},
             base={"ref": "master", "sha": "b" * 40}, commits=463)
    d.update(kw)
    return d


class PromotionDetection(unittest.TestCase):
    def test_staging_into_a_production_branch_is_a_promotion(self):
        self.assertTrue(rn.is_promotion(meta()))
        self.assertTrue(rn.is_promotion(meta(base={"ref": "prod"}, commits=3)))

    def test_an_ordinary_pr_that_mentions_prod_is_not(self):
        self.assertFalse(rn.is_promotion(meta(title="fix(release): suffix every release -stg/-prod", head={"ref": "fix/suffix"}, base={"ref": "staging"}, commits=2)))

    def test_a_title_alone_is_not_enough_without_the_staging_head(self):
        self.assertFalse(rn.is_promotion(meta(title="Promote to prod", head={"ref": "feat/x"}, commits=4)))

    def test_a_very_large_pr_is_a_candidate(self):
        self.assertTrue(rn.is_promotion(meta(head={"ref": "feat/x"}, base={"ref": "staging"}, commits=45)))

    def test_the_staging_branch_name_is_configurable(self):
        self.assertTrue(rn.is_promotion(meta(head={"ref": "develop"}), staging="develop"))


def commit_rows(n, offset=0):
    return [{"sha": f"{i:040x}", "commit": {"message": f"fix: c{i} (#{i})\n\nbody"}} for i in range(offset, offset + n)]


class ReadCommits(unittest.TestCase):
    def fake_gh(self, total, compare_total=None, log=None):
        compare_total = total if compare_total is None else compare_total

        def gh_json(path):
            if log is not None:
                log.append(path.split("?")[0])
            per, page = map(int, re.search(r"per_page=(\d+)&page=(\d+)", path).groups())
            if "/compare/" in path:
                rows, key = commit_rows(compare_total), "commits"
            else:
                rows, key = commit_rows(min(total, 250)), None     # GitHub stops at 250 here
            part = rows[(page - 1) * per: page * per]
            return {"commits": part} if key else part

        return gh_json

    def test_a_small_pr_uses_only_its_own_commit_list(self):
        log = []
        rows = rn.read_commits(self.fake_gh(40, log=log), "o/r", meta(commits=40), [])
        self.assertEqual(len(rows), 40)
        self.assertTrue(all("/compare/" not in p for p in log))

    def test_above_250_commits_it_reads_the_range_through_compare(self):
        rows = rn.read_commits(self.fake_gh(463), "o/r", meta(commits=463), [])
        self.assertEqual(len(rows), 463)
        self.assertEqual(rows[0], (f"{0:040x}", "fix: c0 (#0)"))

    def test_a_range_that_cannot_be_read_completely_is_reported(self):
        warnings = []
        rows = rn.read_commits(self.fake_gh(463, compare_total=300), "o/r", meta(commits=463), warnings)
        self.assertEqual(len(rows), 300)
        self.assertTrue(any("463" in w and "300" in w for w in warnings), warnings)


class PrsInCommits(unittest.TestCase):
    def call(self, rows, known=(), owners=None):
        owners = owners or {}
        return rn.prs_in_commits(rows, lambda n: {"number": n} if n in known else None, lambda sha: owners.get(sha, []))

    def test_a_trailing_pr_number_names_the_pr(self):
        nums, direct = self.call([("a1", "fix: x (#10)"), ("a2", "feat: y (#11)")], known={10, 11})
        self.assertEqual((nums, direct), ([10, 11], []))

    def test_a_number_that_is_an_issue_falls_back_to_the_commit_lookup(self):
        nums, direct = self.call([("a1", "fix: z (#7)")], known={12}, owners={"a1": [12]})
        self.assertEqual((nums, direct), ([12], []))

    def test_a_bare_commit_asks_which_pr_owns_it(self):
        nums, direct = self.call([("a1", "refactor: tidy")], known={20}, owners={"a1": [20]})
        self.assertEqual(nums, [20])

    def test_a_commit_that_belongs_to_no_pr_is_listed_as_direct(self):
        nums, direct = self.call([("abcdef012", "docs: loose")], known=set())
        self.assertEqual((nums, direct), ([], [("abcdef0", "docs: loose")]))

    def test_merge_commit_subjects_name_the_pr(self):
        nums, _ = self.call([("a1", "Merge pull request #31 from o/feat-x")], known={31})
        self.assertEqual(nums, [31])

    def test_order_is_kept_and_a_pr_appears_once(self):
        nums, _ = self.call([("a1", "fix: a (#5)"), ("a2", "fix: b (#4)"), ("a3", "fix: a again"), ("a4", "x (#5)")], known={4, 5}, owners={"a3": [5]})
        self.assertEqual(nums, [5, 4])

    def test_a_merge_commit_that_only_syncs_is_not_a_direct_commit(self):
        nums, direct = self.call([("a1", "Merge branch 'master' into staging")], known=set())
        self.assertEqual(direct, [])


class Expansion(unittest.TestCase):
    INNER = [{"number": 10, "title": "feat: a", "user": "x", "body": "A."},
             {"number": 11, "title": "fix: b", "user": "y", "body": "B."}]

    def expand_with(self, **kw):
        def expand(n):
            return rn.Expansion(prs=self.INNER, **kw) if n == 40 else None
        return expand

    def notes(self, expand, prs=None):
        prs = prs or [(12, "fix: gate", "a"), (40, "Pushing v1.4.0 (Staging) to Prod", "e")]
        return rn.build_notes(generated(*prs), lambda n: "Gate.", expand=expand)

    def test_the_promotion_is_replaced_by_the_prs_inside_it(self):
        notes = self.notes(self.expand_with())
        self.assertNotIn("Pushing v1.4.0", notes)
        self.assertIn("- a (#10, by `@x`)\n  A.", notes)
        self.assertIn("- b (#11, by `@y`)\n  B.", notes)
        self.assertIn("#40", notes)
        self.assertIn("## Features", notes)
        self.assertIn("## Fixes", notes)

    def test_every_pr_inside_has_its_own_entry_whatever_the_count(self):
        many = [{"number": 100 + i, "title": f"fix: change {i}", "user": "x", "body": f"Change {i}."} for i in range(30)]
        notes = rn.build_notes(generated((40, "Pushing", "e")), lambda n: "", expand=lambda n: rn.Expansion(prs=many))
        self.assertEqual(sum(1 for line in notes.splitlines() if line.startswith("- change ")), 30)

    def test_a_pr_listed_directly_and_inside_appears_once(self):
        inner = self.INNER + [{"number": 12, "title": "fix: gate", "user": "a", "body": "Gate."}]
        notes = rn.build_notes(generated((12, "fix: gate", "a"), (40, "Pushing", "e")), lambda n: "Gate.", expand=lambda n: rn.Expansion(prs=inner) if n == 40 else None)
        self.assertEqual(notes.count("(#12,"), 1)

    def test_commits_that_belong_to_no_pr_are_listed(self):
        notes = self.notes(self.expand_with(direct=[("abc1234", "fix: loose change")]))
        self.assertIn("## Direct commits (no pull request)", notes)
        self.assertIn("- `abc1234` fix: loose change", notes)

    def test_a_range_that_could_not_be_read_completely_says_so(self):
        notes = self.notes(self.expand_with(warnings=["PR #40 has 463 commits but only 300 could be read"]))
        self.assertIn("463 commits but only 300 could be read", notes)

    def test_not_a_promotion_leaves_the_pr_alone(self):
        notes = self.notes(lambda n: None)
        self.assertIn("- Pushing v1.4.0 (Staging) to Prod (#40, by `@e`)", notes)

    def test_a_failing_expansion_keeps_the_promotion_line(self):
        def boom(n):
            raise RuntimeError("rate limited")
        notes = self.notes(boom)
        self.assertIn("(#40, by `@e`)", notes)


class OpeningAPromotion(unittest.TestCase):
    """The glue between GitHub's answers and the Expansion, with a fake GitHub."""

    def gh(self, pr_meta, commits):
        def gh_json(path):
            if path.endswith("/pulls/40"):
                return pr_meta
            if "/pulls/40/commits" in path:
                page = int(re.search(r"&page=(\d+)", path).group(1))
                return commits if page == 1 else []
            raise AssertionError(path)
        return gh_json

    def info(self, n):
        return {"number": n, "title": f"fix: change {n}", "user": "x", "body": f"Change {n}."} if n in (10, 11, 12) else None

    def commits(self, *subjects):
        return [{"sha": f"{i:040x}", "commit": {"message": s}} for i, s in enumerate(subjects)]

    def test_a_promotion_yields_the_prs_inside_and_the_direct_commits(self):
        meta = dict(number=40, title="Pushing v2 (Staging) to Prod", head={"ref": "staging", "sha": "h" * 40}, base={"ref": "master", "sha": "b" * 40}, commits=3)
        gh = self.gh(meta, self.commits("fix: a (#10)", "fix: b (#11)", "docs: loose note"))
        got = rn.promotion_expansion(gh, "o/r", 40, "staging", self.info, lambda sha: [])
        self.assertEqual([p["number"] for p in got.prs], [10, 11])
        self.assertEqual(got.direct, [(f"{2:040x}"[:7], "docs: loose note")])
        self.assertEqual(got.warnings, [])

    def test_an_ordinary_pr_is_left_alone(self):
        meta = dict(number=40, title="fix: a thing", head={"ref": "fix/x", "sha": "h" * 40}, base={"ref": "staging", "sha": "b" * 40}, commits=2)
        gh = self.gh(meta, self.commits("fix: a (#10)", "fix: b (#11)"))
        self.assertIsNone(rn.promotion_expansion(gh, "o/r", 40, "staging", self.info, lambda sha: []))

    def test_a_promotion_with_fewer_than_two_prs_inside_is_not_opened(self):
        meta = dict(number=40, title="Pushing", head={"ref": "staging", "sha": "h" * 40}, base={"ref": "master", "sha": "b" * 40}, commits=1)
        gh = self.gh(meta, self.commits("fix: a (#10)"))
        self.assertIsNone(rn.promotion_expansion(gh, "o/r", 40, "staging", self.info, lambda sha: []))

    def test_the_promotion_itself_is_never_counted_among_its_own_prs(self):
        meta = dict(number=40, title="Pushing", head={"ref": "staging", "sha": "h" * 40}, base={"ref": "master", "sha": "b" * 40}, commits=3)
        gh = self.gh(meta, self.commits("fix: a (#10)", "fix: b (#11)", "Pushing (#40)"))
        got = rn.promotion_expansion(gh, "o/r", 40, "staging", lambda n: self.info(n) or {"number": n, "title": "Pushing", "user": "e", "body": ""}, lambda sha: [])
        self.assertEqual([p["number"] for p in got.prs], [10, 11])


class IgnoreCleanup(unittest.TestCase):
    """PRs that add no feature and only clean the repo up (docs, CI, chores, tests) are left out of the notes."""

    CLEANUP = [(1, "docs: tidy", "a"), (2, "ci: gate", "b"), (3, "chore(deps): bump", "c"), (4, "test: cover x", "d"),
               (5, "style: format", "e"), (6, "build: base image", "f"), (7, "refactor: split module", "g")]

    def test_cleanup_types_are_not_listed_and_a_fix_is(self):
        notes = build(self.CLEANUP + [(8, "fix: a real bug", "h")], {n: "Detail." for n in range(1, 9)})
        for n in range(1, 8):
            self.assertNotIn(f"(#{n},", notes)
        self.assertIn("- a real bug (#8, by `@h`)", notes)

    def test_the_notes_say_how_many_were_left_out(self):
        notes = build(self.CLEANUP + [(8, "fix: a real bug", "h")], {})
        self.assertIn("Not listed: 7 documentation, CI and clean-up changes.", notes)

    def test_nothing_to_say_is_still_said_with_the_count(self):
        notes = build(self.CLEANUP[:3], {})
        self.assertIn("No user-facing changes.", notes)
        self.assertIn("Not listed: 3", notes)

    def test_the_count_can_be_switched_off(self):
        notes = rn.build_notes(generated(*self.CLEANUP), lambda n: "", show_ignored=False)
        self.assertNotIn("Not listed", notes)

    def test_a_written_release_note_keeps_a_cleanup_pr(self):
        notes = build([(1, "chore(storage): replace the image", "a")], {1: "## Release note\nThe object store image is replaced."})
        self.assertIn("(#1, by `@a`)", notes)

    def test_an_upgrade_note_keeps_a_cleanup_pr(self):
        notes = build([(1, "chore: replace the image", "a")], {1: "## Upgrade note\nPull the new image."})
        self.assertIn("- replace the image (#1", notes)
        self.assertIn("- Pull the new image. (#1)", notes)

    def test_a_breaking_cleanup_pr_is_kept(self):
        self.assertIn("## Breaking changes", build([(1, "refactor!: drop v1", "a")], {}))
        self.assertIn("## Breaking changes", build([(1, "chore: tidy", "a")], {1: "BREAKING CHANGE: sessions are reset."}))

    def test_a_release_note_of_none_is_not_listed_whatever_the_type(self):
        notes = build([(1, "fix: tiny typo", "a"), (2, "feat: real", "b")], {1: "## Release note\nNone", 2: "## Release note\nReal."})
        self.assertNotIn("(#1,", notes)
        self.assertIn("(#2,", notes)

    def test_none_does_not_hide_a_breaking_change(self):
        notes = build([(1, "fix!: x", "a")], {1: "## Release note\nNone"})
        self.assertIn("(#1,", notes)

    def test_prs_inside_a_promotion_are_filtered_too(self):
        inner = [{"number": 10, "title": "docs: runbook", "user": "x", "body": ""}, {"number": 11, "title": "fix: real", "user": "y", "body": "Real."}]
        notes = rn.build_notes(generated((40, "Pushing", "e")), lambda n: "", expand=lambda n: rn.Expansion(prs=inner))
        self.assertNotIn("(#10,", notes)
        self.assertIn("(#11,", notes)
        self.assertIn("Not listed: 1", notes)

    def test_direct_commits_of_cleanup_types_are_not_listed(self):
        exp = rn.Expansion(prs=[{"number": 11, "title": "fix: real", "user": "y", "body": "Real."}],
                           direct=[("a1b2c3d", "docs: loose note"), ("e4f5a6b", "fix: loose fix")])
        notes = rn.build_notes(generated((40, "Pushing", "e")), lambda n: "", expand=lambda n: exp)
        self.assertNotIn("docs: loose note", notes)
        self.assertIn("- `e4f5a6b` fix: loose fix", notes)
        self.assertIn("Not listed: 1", notes)

    def test_an_untyped_title_that_only_touches_docs_files_is_not_listed(self):
        files = {1: ["docs/guide.md", "README.md"], 2: ["src/app.py", "docs/guide.md"], 3: None}
        notes = rn.build_notes(generated((1, "Update the guide", "a"), (2, "Rework the importer", "b"), (3, "Rename things", "c")),
                               lambda n: "", files_of=lambda n: files[n])
        self.assertNotIn("(#1,", notes)
        self.assertIn("(#2,", notes)
        self.assertIn("(#3,", notes)          # files unknown: kept

    def test_a_typed_feature_is_kept_even_when_its_files_look_like_docs(self):
        notes = rn.build_notes(generated((1, "feat: docs site search", "a")), lambda n: "", files_of=lambda n: ["docs/search.md"])
        self.assertIn("(#1,", notes)

    def test_the_files_rule_can_be_turned_off(self):
        notes = rn.build_notes(generated((1, "Update the guide", "a")), lambda n: "", files_of=lambda n: ["docs/guide.md"], ignore_by_files=False)
        self.assertIn("(#1,", notes)

    def test_a_repo_can_choose_which_types_are_left_out(self):
        notes = rn.build_notes(generated((1, "docs: tidy", "a"), (2, "chore: bump", "b")), lambda n: "", ignore_types=["chore"])
        self.assertIn("(#1,", notes)
        self.assertNotIn("(#2,", notes)
        self.assertIn("(#1,", rn.build_notes(generated((1, "docs: tidy", "a")), lambda n: "", ignore_types=[]))

    def test_which_files_are_cleanup(self):
        yes = [["docs/a.md"], ["README.md", "docs/b.md"], [".github/workflows/ci.yml"], ["tests/test_a.py"], ["LICENSE"], ["web/e2e/login.spec.ts"], [".gitignore"]]
        no = [["src/app.py"], ["requirements.txt"], ["docker-compose.yml"], ["package.json"], ["docs/a.md", "src/app.py"], []]
        for files in yes:
            self.assertTrue(rn.is_cleanup_files(files), files)
        for files in no:
            self.assertFalse(rn.is_cleanup_files(files), files)

    def test_release_note_state(self):
        self.assertEqual(rn.release_note_state("## Release note\nNone"), "none")
        self.assertEqual(rn.release_note_state("## Release note\nn/a"), "none")
        self.assertEqual(rn.release_note_state("## Release note\nUsers get X."), "written")
        self.assertEqual(rn.release_note_state("## Summary\nOnly this."), "absent")
        self.assertEqual(rn.release_note_state("## Release note\n<!-- fill in -->\n"), "absent")
        self.assertEqual(rn.release_note_state(None), "absent")


class ReviewCleanup(unittest.TestCase):
    """A clean-up PR that removes or replaces something may still matter to an upgrader: it goes to the review list, not the bin."""

    REVIEW = "## Possible breaking changes (review before publishing)"

    def notes(self, prs, bodies=None, files=None, **kw):
        return rn.build_notes(generated(*prs), lambda n: (bodies or {}).get(n, ""),
                              files_of=(lambda n: files.get(n)) if files is not None else None, **kw)

    def test_a_chore_that_removes_something_goes_to_the_review_list(self):
        notes = self.notes([(1, "chore(deepstream): remove unused cv:events stream", "a")])
        self.assertIn(self.REVIEW, notes)
        self.assertIn("(#1,", notes)
        self.assertNotIn("Not listed", notes)

    def test_replacing_a_deprecated_image_goes_to_the_review_list(self):
        self.assertIn(self.REVIEW, self.notes([(1, "chore(storage): replace deprecated image with another", "a")]))

    def test_ports_and_nginx_routes_go_to_the_review_list(self):
        notes = self.notes([(1, "chore: dev-proxy defaults follow the plugins' new ports", "a"), (2, "chore(docker): mount the plugin routes dir into nginx", "b")])
        self.assertIn("(#1,", notes.split(self.REVIEW)[1])
        self.assertIn("(#2,", notes.split(self.REVIEW)[1])

    def test_a_plain_chore_is_still_left_out(self):
        notes = self.notes([(1, "chore(deps): bump a library", "a")])
        self.assertNotIn("(#1,", notes)
        self.assertIn("Not listed: 1", notes)

    def test_docs_test_and_style_never_go_to_review(self):
        notes = self.notes([(1, "docs: remove an old page", "a"), (2, "test: remove a flaky test", "b"), (3, "style: rename variables", "c")])
        self.assertNotIn(self.REVIEW, notes)
        self.assertIn("Not listed: 3", notes)

    def test_changed_files_that_are_only_tests_or_docs_settle_it(self):
        pr = [(1, "chore(tests): clean up, rename, flatten", "a")]
        self.assertNotIn("(#1,", self.notes(pr, files={1: ["tests/test_a.py", "tests/conftest.py"]}))
        self.assertIn(self.REVIEW, self.notes(pr, files={1: ["src/app.py"]}))

    def test_a_release_note_of_none_beats_the_review_list(self):
        notes = self.notes([(1, "chore: remove an old flag", "a")], bodies={1: "## Release note\nNone"})
        self.assertNotIn("(#1,", notes)

    def test_a_written_release_note_keeps_it_in_its_normal_group(self):
        notes = self.notes([(1, "chore: remove an old flag", "a")], bodies={1: "## Release note\nThe old flag is gone."})
        self.assertNotIn(self.REVIEW, notes)
        self.assertIn("(#1,", notes.split("## Other changes")[1])

    def test_it_can_be_switched_off(self):
        notes = self.notes([(1, "chore: remove an old flag", "a")], review_cleanup=False)
        self.assertNotIn("(#1,", notes)
        self.assertIn("Not listed: 1", notes)

    def test_without_the_file_check_the_title_still_decides(self):
        notes = self.notes([(1, "chore: remove an old flag", "a")], ignore_by_files=False, files=None)
        self.assertIn(self.REVIEW, notes)


class IgnoreSettings(unittest.TestCase):
    def write(self, text):
        import tempfile
        path = Path(tempfile.mkdtemp()) / "release-notes.json"
        path.write_text(text, encoding="utf-8")
        return path

    def test_defaults(self):
        s = rn.load_settings(None)
        self.assertEqual(s["ignore_types"], ["docs", "ci", "chore", "test", "style", "build", "refactor"])
        self.assertTrue(s["show_ignored_count"])
        self.assertTrue(s["ignore_by_files"])

    def test_values_from_the_file(self):
        s = rn.load_settings(self.write('{"ignore_types": ["docs"], "show_ignored_count": false, "ignore_by_files": false}'))
        self.assertEqual((s["ignore_types"], s["show_ignored_count"], s["ignore_by_files"]), (["docs"], False, False))

    def test_review_cleanup_defaults_on_and_can_be_switched_off(self):
        self.assertTrue(rn.load_settings(None)["review_cleanup"])
        self.assertFalse(rn.load_settings(self.write('{"review_cleanup": false}'))["review_cleanup"])
        self.assertTrue(rn.load_settings(self.write('{"review_cleanup": "no"}'))["review_cleanup"])

    def test_wrong_types_fall_back_to_the_defaults(self):
        s = rn.load_settings(self.write('{"ignore_types": "docs", "show_ignored_count": "no", "ignore_by_files": 0}'))
        self.assertEqual(s["ignore_types"], rn.DEFAULT_SETTINGS["ignore_types"])
        self.assertTrue(s["show_ignored_count"])
        self.assertTrue(s["ignore_by_files"])


class TitleStyles(unittest.TestCase):
    def test_slash_prefixes_group_like_conventional_ones_and_keep_their_title(self):
        notes = build(
            [(1, "Feat/consistent pagination", "a"), (2, "Fix/issue 172 pipeline recovery", "b"), (3, "Role-Based Access Control", "c")],
            {1: "P.", 2: "R.", 3: "R."},
        )
        features = notes.split("## Features")[1].split("\n## ")[0]
        fixes = notes.split("## Fixes")[1].split("\n## ")[0]
        other = notes.split("## Other changes")[1]
        self.assertIn("- Feat/consistent pagination (#1", features)
        self.assertIn("- Fix/issue 172 pipeline recovery (#2", fixes)
        self.assertIn("- Role-Based Access Control (#3", other)


class Retry(unittest.TestCase):
    def flaky(self, failures, message):
        calls = []

        def call():
            calls.append(1)
            if len(calls) <= failures:
                raise RuntimeError(message)
            return "ok"

        return call, calls

    def test_a_transient_network_error_is_retried(self):
        call, calls = self.flaky(2, 'Get "https://api.github.com/x": dial tcp 1.2.3.4:443: i/o timeout')
        waits = []
        self.assertEqual(rn._with_retry(call, attempts=3, sleep=waits.append), "ok")
        self.assertEqual((len(calls), waits), (3, [1, 2]))

    def test_a_real_error_is_not_retried(self):
        call, calls = self.flaky(5, "HTTP 404: Not Found")
        with self.assertRaises(RuntimeError):
            rn._with_retry(call, attempts=3, sleep=lambda s: None)
        self.assertEqual(len(calls), 1)

    def test_it_gives_up_after_the_last_attempt(self):
        call, calls = self.flaky(9, "HTTP 502 Bad Gateway")
        with self.assertRaises(RuntimeError):
            rn._with_retry(call, attempts=3, sleep=lambda s: None)
        self.assertEqual(len(calls), 3)


class OnStaging(unittest.TestCase):
    def test_lists_the_prs_that_are_on_staging_and_not_in_the_release(self):
        pr = {"number": 310, "title": "feat: several camera ids", "user": "x", "body": ""}
        notes = rn.build_notes(generated((1, "fix: a", "a")), lambda n: "A.", ahead=[pr], ahead_branch="staging")
        self.assertIn("## On staging, not in this release", notes)
        self.assertIn("- feat: several camera ids (#310)", notes)

    def test_no_section_without_a_comparison(self):
        self.assertNotIn("On staging", build([(1, "fix: a", "a")], {1: "A."}))

    def test_the_finder_skips_prs_already_in_the_release(self):
        rows = commit_rows(3)

        def gh_json(path):
            return {"commits": rows if "per_page=100&page=1" in path else []}

        known = {0: {"number": 0, "title": "fix: c0", "user": "x", "body": ""},
                 1: {"number": 1, "title": "fix: c1", "user": "x", "body": ""},
                 2: {"number": 2, "title": "fix: c2", "user": "x", "body": ""}}
        got = rn.prs_ahead(gh_json, "o/r", meta(), "staging", lambda n: known.get(n), lambda sha: [], in_release={1})
        self.assertEqual([p["number"] for p in got], [0, 2])


class ExampleInDocs(unittest.TestCase):
    """docs/release-notes-example.md shows what the code generates; this keeps the two equal."""

    URL = "https://github.com/acme/shop/pull/"
    GENERATED = "\n".join([
        "## What's Changed",
        f"* ci: shared workflow gate by @dev in {URL}12",
        f"* Pushing v1.4.0 (Staging) to Prod by @lead in {URL}40",
        "", "**Full Changelog**: https://github.com/acme/shop/compare/v1.3.0-prod...v1.4.0-prod"])
    INNER = [
        dict(number=21, title="feat(cart): save carts between sessions", user="dev", body="## Release note\nCarts are kept when you sign out and in again."),
        dict(number=22, title="feat(search): filter results by size", user="dev", body="## Release note\nSearch results can be filtered by size."),
        dict(number=23, title="fix(api): read the token from the header only", user="dev",
             body="## Release note\nThe orders endpoint no longer accepts `?token=`; send an Authorization header.\n\n## Upgrade note\nUpdate API clients that send the token in the query string."),
        dict(number=24, title="fix(api): readiness checks the database; 503 when it is down", user="dev",
             body="## Release note\n`/health/ready` returns 503 when the database is unreachable (it used to return 200)."),
        dict(number=25, title="fix(checkout): retry payment callbacks after a timeout", user="dev", body="## Release note\nPayment callbacks are retried after a timeout instead of being lost."),
        dict(number=26, title="chore(storage): replace a deprecated image with a maintained one", user="dev", body=""),
        dict(number=27, title="chore(deps): bump a library", user="dev", body=""),
        dict(number=28, title="docs: update the runbook", user="dev", body=""),
        dict(number=29, title="test: cover the cart reducer", user="dev", body=""),
        dict(number=30, title="Add user roles", user="dev", body="## Release note\nAdmins can give users read-only access."),
        dict(number=31, title="feat!: drop the v1 orders API", user="dev",
             body="## Release note\nThe v1 orders API is removed; use v2.\n\nBREAKING CHANGE: v1 endpoints return 404."),
    ]

    def test_the_after_block_in_the_docs_is_what_the_code_generates(self):
        import contextlib
        import io
        bodies = {12: "Adds a reusable workflow that checks plans and docs; a no-op otherwise.", 40: "Promotion."}
        expansion = rn.Expansion(prs=self.INNER, direct=[("a1b2c3d", "fix: correct a typo in the invoice footer"), ("e4f5a6b", "docs: tidy the readme")])
        with contextlib.redirect_stderr(io.StringIO()):
            made = rn.build_notes(self.GENERATED, lambda n: bodies[n], expand=lambda n: expansion if n == 40 else None,
                                  ahead=[dict(number=44, title="feat: gift cards", user="dev", body="")], ahead_branch="staging")
        doc = ROOT.joinpath("docs", "release-notes-example.md").read_text(encoding="utf-8")
        after = re.search(r"## After\n.*?```markdown\n(.*?)\n```", doc, re.S).group(1)
        self.assertEqual(after.strip(), made.strip())

    def test_the_doc_is_linked_from_the_readme_and_the_workflow_docs(self):
        self.assertIn("docs/release-notes-example.md", ROOT.joinpath("README.md").read_text(encoding="utf-8"))
        self.assertIn("release-notes-example.md", ROOT.joinpath("docs", "WORKFLOWS.md").read_text(encoding="utf-8"))


class Wiring(unittest.TestCase):
    def read(self, *parts):
        return ROOT.joinpath(*parts).read_text(encoding="utf-8")

    def test_template_and_pr_skill_ask_for_an_upgrade_note(self):
        self.assertIn("## Upgrade note", self.read(".github", "pull_request_template.md"))
        for tree in ("skills", "codex/skills", "hermes/skills", "hermes/plugin/skills"):
            self.assertIn("## Upgrade note", self.read(*tree.split("/"), "pr", "SKILL.md"), tree)

    def test_the_workflow_docs_say_how_a_squash_promotion_is_handled(self):
        text = self.read("docs", "WORKFLOWS.md")
        self.assertNotIn("Staging promoted by squash → only the promotion PR is listed", text)
        self.assertIn("promotion", text.lower())
        self.assertIn(".github/release-notes.json", text)

    def test_both_release_workflows_use_the_script_with_a_fallback(self):
        for name in ("release.yml", "reusable-release.yml"):
            text = self.read(".github", "workflows", name)
            self.assertIn("release_notes.py", text, name)
            self.assertIn("--notes-file", text, name)
            self.assertIn('--generate-notes ${PREVIOUS:+--notes-start-tag "$PREVIOUS"}', text, name)

    def test_reusable_workflow_inherits_the_callers_permissions(self):
        text = self.read(".github", "workflows", "reusable-release.yml")
        code = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
        self.assertFalse([line for line in code if line.strip() == "permissions:"])

    def test_every_setup_project_copy_calls_the_reusable_workflow(self):
        for tree in ("skills", "codex/skills", "hermes/skills", "hermes/plugin/skills"):
            text = self.read(*tree.split("/"), "setup-project", "SKILL.md")
            self.assertIn("workflows/reusable-release.yml@master", text, tree)
            self.assertIn("pull-requests: read", text, tree)
            self.assertNotIn("gh release create", text, tree)

    def test_setup_project_releases_production_from_master_or_prod(self):
        for tree in ("skills", "codex/skills", "hermes/skills", "hermes/plugin/skills"):
            text = self.read(*tree.split("/"), "setup-project", "SKILL.md")
            self.assertIn("      - master\n", text, tree)
            self.assertIn(
                "(github.ref_name == 'master' || github.ref_name == 'prod') && 'production' || 'staging'",
                text,
                tree,
            )

    def test_reusable_workflow_shares_the_version_script(self):
        text = self.read(".github", "workflows", "reusable-release.yml")
        self.assertIn('bash .tapway-release/scripts/next_version.sh "$ENV"', text)
        self.assertNotIn("BUMP=", text)

    def test_template_and_pr_skill_ask_for_a_release_note(self):
        self.assertIn("## Release note", self.read(".github", "pull_request_template.md"))
        for tree in ("skills", "codex/skills", "hermes/skills", "hermes/plugin/skills"):
            self.assertIn("## Release note", self.read(*tree.split("/"), "pr", "SKILL.md"), tree)


if __name__ == "__main__":
    unittest.main(verbosity=1)
