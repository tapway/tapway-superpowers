#!/usr/bin/env python3
"""Write descriptive release notes from the descriptions of the merged PRs.

    python3 release_notes.py --tag v1.2.0-prod --previous v1.1.0-prod > notes.md
    python3 release_notes.py --tag v1.2.0-prod --previous v1.1.0-prod --emoji on --compare-with staging

GitHub's generated notes decide WHICH pull requests are in the release; each one
is then described by its own "## Release note" section, falling back to
"## Summary", "## Problem" or the first paragraph, cut at a sentence end.
Needs GH_TOKEN and GITHUB_REPOSITORY. Reading PR descriptions in a private repo
needs `pull-requests: read`; without it the notes carry titles only.

A PROMOTION PR (staging into a production branch, however it was merged) is opened:
the notes describe every PR inside it, whether the promotion was squashed or merged,
and list commits that belong to no PR separately. If its commits cannot all be read
the notes say so.

Sections: Breaking changes (a `type!:` title or a `BREAKING CHANGE:` footer line),
Possible breaking changes (to review before publishing; found by wording such as
no longer accepts or used to return), Features, Fixes, Other changes, Upgrade notes (from
each PR's `## Upgrade note`), Direct commits, and with --compare-with BRANCH the PRs
that are on that branch and not in the release.

Settings (optional, .github/release-notes.json, one per repo):
    {"emoji": false, "breaking_phrases": ["sessions are reset"], "staging_branch": "staging"}
Emoji markers are off by default; --emoji on|off beats the file.
"""
import argparse
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

MAX_FALLBACK_CHARS = 400
MAX_BULLETS = 5
BIG_PR_COMMITS = 30
PROD_BRANCHES = ("master", "main", "prod")
PR_LINE = re.compile(r"^\* (.+) by @(\S+) in https://\S+/pull/(\d+)\s*$", re.M)
TITLE = re.compile(r"^(\w+)(?:\(([^)]*)\))?(!)?:\s*(.+)$")
SKIPPED_TITLES = ("chore(release)", "chore(staging)", "chore: sync")
PROMO_TITLE = re.compile(r"\b(push(ing)?|promot(e|ing|ion)|release|deploy)\b.*\b(prod|production|master|main)\b", re.I)
FOOTER = re.compile(r"^BREAKING[ -]CHANGE:", re.M)
POSSIBLE_BREAKING = re.compile(
    r"\b(no longer (accepts?|returns?|supports?|creates?|reads?|writes?|allows?)"
    r"|now (returns?|rejects?|requires?)"
    r"|used to (return|accept|be)"
    r"|removed|renamed|moved (to|from)|clients must|must now|will not start|refuses to start)\b",
    re.I,
)
# Types that add no feature: they clean the repo up. A PR of one of these types is left out of the notes unless it is breaking,
# or carries a written `## Release note` or an `## Upgrade note`.
DEFAULT_IGNORE_TYPES = ["docs", "ci", "chore", "test", "style", "build", "refactor"]
DEFAULT_SETTINGS = {"emoji": False, "breaking_phrases": [], "staging_branch": "staging",
                    "ignore_types": DEFAULT_IGNORE_TYPES, "show_ignored_count": True, "ignore_by_files": True, "review_cleanup": True}
# A clean-up PR of these types whose TITLE says it removes or replaces something may still matter to someone upgrading
# (an image, a port, a route, a stream): it goes to the review list instead of being left out. Docs, tests and style never do.
REVIEW_KINDS = ("chore", "build", "refactor", "ci")
CHANGES_SOMETHING = re.compile(
    r"\b(remov(e|es|ed|ing)|replac(e|es|ed|ing)|deprecat\w*|renam(e|es|ed|ing)|drop(s|ped|ping)?|delet(e|es|ed|ing)|ports?|nginx|routes?)\b", re.I)
# Files that never change what a user sees: docs, tests, CI and repo housekeeping. An untyped PR that touches only these is left out.
_CLEANUP_FILES = [re.compile(p) for p in (
    r"^(docs?|\.github|tests?|e2e)/",
    r"(^|/)(tests?|e2e|__tests__)/",
    r"\.(md|rst)$",
    r"(^|/)(?!requirements)[^/]*\.txt$",
    r"(^|/)(LICENSE|CODEOWNERS)[^/]*$",
    r"(^|/)\.(gitignore|gitattributes|editorconfig|pre-commit-config\.yaml|codemax\.yml)$",
    r"(^|/)test_[^/]*\.py$", r"_test\.py$", r"\.(test|spec)\.[jt]sx?$",
)]
SETTINGS_PATH = ".github/release-notes.json"

BREAKING = "Breaking changes"
POSSIBLE = "Possible breaking changes"
POSSIBLE_HEADING = "Possible breaking changes (review before publishing)"
UPGRADE = "Upgrade notes"
DIRECT = "Direct commits (no pull request)"
AHEAD = "On staging, not in this release"
# Unicode characters, never :shortcodes: (those only render on some sites). Used only with --emoji on.
ICONS = {
    BREAKING: "⚠️",
    POSSIBLE: "\U0001f50d",
    "Features": "✨",
    "Fixes": "\U0001f41b",
    "Other changes": "\U0001f9f9",
    UPGRADE: "\U0001f680",
    "Direct commits": "\U0001f4cc",
    "On staging": "\U0001f552",
}


@dataclass
class Expansion:
    """What a promotion PR holds: the PRs inside it, commits that belong to none, and anything that could not be read."""

    prs: list = field(default_factory=list)       # dicts: number, title, user, body
    direct: list = field(default_factory=list)    # (short sha, subject)
    warnings: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)      # the promotion PR itself


# ---------------------------------------------------------------- describing one PR
def _sections(body):
    parts = re.split(r"^##\s+(.+?)\s*$", body, flags=re.M)
    named = {parts[i].lower().rstrip("s"): parts[i + 1] for i in range(1, len(parts), 2)}
    return parts[0], named


def _blocks(text):
    """Prose paragraphs (joined to one line) and bullets; everything else dropped."""
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    blocks = []
    for para in re.split(r"\n\s*\n", text.strip()):
        lines = [
            line.strip()
            for line in para.split("\n")
            if line.strip() and not line.strip().startswith(("Docs:", "\U0001F916", "|", "#", "- [", "---"))
        ]
        if not lines:
            continue
        if lines[0].startswith(("- ", "* ")):
            blocks += ["- " + line[2:] for line in lines if line.startswith(("- ", "* "))]
        else:
            blocks.append(" ".join(lines))
    return blocks


def _clean(body):
    return re.sub(r"<!--.*?-->", "", (body or "").replace("\r", ""), flags=re.S)


def _cut(text):
    """Cut long text at a sentence end; failing that between words, with an ellipsis. Never inside a word."""
    if len(text) <= MAX_FALLBACK_CHARS:
        return text
    head = text[:MAX_FALLBACK_CHARS]
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s)", head)]
    if ends and ends[-1] >= MAX_FALLBACK_CHARS // 3:
        return head[: ends[-1]].rstrip()
    return head.rsplit(" ", 1)[0] + "…"


def describe(body):
    """The lines that explain one PR to a reader of the release."""
    preamble, named = _sections(_clean(body))

    written = _blocks(named.get("release note", ""))
    if written:
        return [] if written[0].strip(" .").lower() in ("none", "n/a") else written

    for text in (named.get("summary", ""), named.get("problem", ""), preamble):
        blocks = _blocks(text)
        if not blocks:
            continue
        if blocks[0].startswith("- "):
            return [_cut(b) for b in blocks[:MAX_BULLETS] if b.startswith("- ")]
        return [_cut(blocks[0])]
    return []


def upgrade_lines(body):
    """The steps an upgrader must take, from the PR's `## Upgrade note`. None / n/a means there are none."""
    _, named = _sections(_clean(body))
    text = re.sub(r"```.*?```", "", named.get("upgrade note", ""), flags=re.S)
    steps = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "---", "|", "Docs:", "\U0001F916")):
            continue
        steps.append(re.sub(r"^(?:[-*]|\d+[.)])\s+", "", line))      # one line per step; bullets and numbers are dropped
    if not steps or steps[0].strip(" .").lower() in ("none", "n/a"):
        return []
    return [_cut(s) for s in steps]


def release_note_state(body):
    """'written' (a real note), 'none' (the author said users will not notice) or 'absent' (nothing there, or the template comment)."""
    _, named = _sections(_clean(body))
    blocks = _blocks(named.get("release note", ""))
    if not blocks:
        return "absent"
    return "none" if blocks[0].strip(" .").lower() in ("none", "n/a") else "written"


def is_cleanup_files(files):
    """True when every changed file is documentation, a test, CI or repo housekeeping (and there is at least one)."""
    return bool(files) and all(any(p.search(f) for p in _CLEANUP_FILES) for f in files)


def _type_of(subject):
    match = TITLE.match(subject)
    return match.group(1).lower() if match else ""


def _quiet(text):
    """Backtick @names so release notes never notify anyone."""
    return re.sub(r"(?<![\w`/])@([A-Za-z0-9][\w./-]*[\w-]|[A-Za-z0-9])", r"`@\1`", text)


def _possible_breaking(title, lines, extra):
    text = f"{title} {' '.join(lines)}"
    return bool(POSSIBLE_BREAKING.search(text)) or any(p.lower() in text.lower() for p in extra if p)


# ---------------------------------------------------------------- settings
def load_settings(path):
    """Repo settings with safe defaults: a missing file, bad JSON or a value of the wrong type never stops a release."""
    settings = {**DEFAULT_SETTINGS, "breaking_phrases": [], "ignore_types": list(DEFAULT_IGNORE_TYPES)}
    if not path:
        return settings
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return settings
    if not isinstance(data, dict):
        return settings
    if isinstance(data.get("emoji"), bool):
        settings["emoji"] = data["emoji"]
    phrases = data.get("breaking_phrases")
    if isinstance(phrases, list) and all(isinstance(p, str) for p in phrases):
        settings["breaking_phrases"] = phrases
    if isinstance(data.get("staging_branch"), str) and data["staging_branch"]:
        settings["staging_branch"] = data["staging_branch"]
    types = data.get("ignore_types")
    if isinstance(types, list) and all(isinstance(t, str) for t in types):
        settings["ignore_types"] = [t.lower() for t in types]
    for key in ("show_ignored_count", "ignore_by_files", "review_cleanup"):
        if isinstance(data.get(key), bool):
            settings[key] = data[key]
    return settings


def resolve_emoji(flag, setting):
    """--emoji on|off beats the repo's setting; with no flag the setting decides (off by default)."""
    if flag == "on":
        return True
    if flag == "off":
        return False
    return bool(setting)


# ---------------------------------------------------------------- promotion PRs
def is_promotion(meta, staging="staging"):
    """A PR that carries the contents of staging into a production branch. A very large PR is a candidate too:
    opening it decides (it must hold at least two PRs)."""
    head = (meta.get("head") or {}).get("ref", "")
    base = (meta.get("base") or {}).get("ref", "")
    if head == staging and (base in PROD_BRANCHES or PROMO_TITLE.search(meta.get("title") or "")):
        return True
    return int(meta.get("commits") or 0) >= BIG_PR_COMMITS


def _paged(gh_json, path, key=None, per_page=100, max_pages=200):
    out = []
    for page in range(1, max_pages + 1):
        data = gh_json(f"{path}?per_page={per_page}&page={page}")
        items = data.get(key, []) if key else data
        out += items
        if len(items) < per_page:
            break
    return out


def read_commits(gh_json, repo, meta, warnings):
    """[(sha, subject)] of a PR. The pulls/<n>/commits endpoint stops at 250, so a bigger PR is read through compare."""
    number, true_n = meta["number"], int(meta.get("commits") or 0)
    rows = _paged(gh_json, f"repos/{repo}/pulls/{number}/commits")
    if true_n > len(rows):
        more = _paged(gh_json, f"repos/{repo}/compare/{meta['base']['sha']}...{meta['head']['sha']}", key="commits")
        if len(more) > len(rows):
            rows = more
    if len(rows) < true_n:
        warnings.append(f"PR #{number} has {true_n} commits but only {len(rows)} could be read, so the list below may be incomplete")
    return [(c["sha"], c["commit"]["message"].split("\n")[0]) for c in rows]


def _pr_number(subject):
    m = re.search(r"\(#(\d+)\)\s*$", subject) or re.search(r"^Merge pull request #(\d+)", subject)
    return int(m.group(1)) if m else None


def prs_in_commits(rows, pr_info, pulls_for_commit):
    """(PR numbers in order of first appearance, commits that belong to no PR).

    A subject's trailing (#N) names a PR only when N really is one (it may be an issue). Otherwise GitHub is asked which PR
    owns the commit. A commit nothing owns is listed as direct, except a plain merge/sync commit."""
    numbers, seen, direct = [], set(), []
    for sha, subject in rows:
        n = _pr_number(subject)
        if n is None or not pr_info(n):
            owners = pulls_for_commit(sha)
            n = owners[0] if owners else None
        if n is not None:
            if n not in seen:
                seen.add(n)
                numbers.append(n)
        elif not subject.startswith("Merge "):
            direct.append((sha[:7], subject))
    return numbers, direct


def promotion_expansion(gh_json, repo, number, staging, pr_info, pulls_for_commit, warm=None):
    """Open a promotion PR: None when it is not one, else an Expansion holding the PRs inside it.

    warm(rows), when given, is called once with the commits before they are read, so many PRs can be fetched in parallel."""
    meta = gh_json(f"repos/{repo}/pulls/{number}")
    if not is_promotion(meta, staging):
        return None
    warnings = []
    rows = read_commits(gh_json, repo, meta, warnings)
    if warm:
        warm(rows)
    numbers, direct = prs_in_commits(rows, pr_info, pulls_for_commit)
    inside = [info for info in (pr_info(n) for n in numbers if n != number) if info]
    if len(inside) < 2:
        return None
    return Expansion(prs=inside, direct=direct, warnings=warnings, meta=meta)


def prs_ahead(gh_json, repo, promo_meta, branch, pr_info, pulls_for_commit, in_release):
    """PRs that are on `branch` and not in the release (the next release)."""
    commits = _paged(gh_json, f"repos/{repo}/compare/{promo_meta['head']['sha']}...{branch}", key="commits")
    rows = [(c["sha"], c["commit"]["message"].split("\n")[0]) for c in commits]
    numbers, _ = prs_in_commits(rows, pr_info, pulls_for_commit)
    return [info for info in (pr_info(n) for n in numbers if n not in in_release) if info]


# ---------------------------------------------------------------- the notes
def _heading(name, emoji, icon_key=None):
    icon = ICONS.get(icon_key or name)
    return f"## {icon} {name}" if emoji and icon else f"## {name}"


def build_notes(generated, fetch_body, expand=None, emoji=False, extra_breaking=(), ahead=None, ahead_branch="staging",
                ignore_types=None, show_ignored=True, files_of=None, ignore_by_files=True, review_cleanup=True):
    """Turn GitHub's generated notes into grouped, described notes.

    expand(number) opens a promotion PR (returns an Expansion, or None when it is not one).
    PRs that add no feature and only clean the repo up are left out (see DEFAULT_IGNORE_TYPES); files_of(number) returns the
    files a PR changed (or None), so an untyped PR that touches only docs, tests or CI can be left out too."""
    ignore_types = DEFAULT_IGNORE_TYPES if ignore_types is None else ignore_types
    entries, seen, promotions, direct, warnings, ignored = [], set(), [], [], [], 0

    def add(number, title, author, body=None):
        if number in seen or title.startswith(SKIPPED_TITLES):
            return
        seen.add(number)
        entries.append({"number": number, "title": title, "author": author, "body": body})

    for title, author, number in PR_LINE.findall(generated):
        number = int(number)
        if title.startswith(SKIPPED_TITLES):
            continue
        opened = None
        if expand is not None:
            try:
                opened = expand(number)
            except Exception as error:  # one unreadable promotion must not lose the release notes
                print(f"::warning::could not open #{number}: {error}", file=sys.stderr)
        if opened is None:
            add(number, title, author)
            continue
        seen.add(number)
        promotions.append((number, len(opened.prs)))
        direct += opened.direct
        warnings += opened.warnings
        for pr in opened.prs:
            add(pr["number"], pr["title"], pr["user"], pr.get("body") or "")

    groups = {name: [] for name in (BREAKING, POSSIBLE_HEADING, "Features", "Fixes", "Other changes")}
    upgrades = []
    for e in entries:
        match = TITLE.match(e["title"])
        kind, scope, bang, subject = match.groups() if match else ("", None, None, e["title"])
        if not match:                                  # "Feat/consistent pagination", "Fix/issue 172 ..."
            slash = re.match(r"^(feat|fix)[/ ]", e["title"], re.I)
            kind = slash.group(1).lower() if slash else ""
        body, lines = e["body"], []
        try:
            if body is None:
                body = fetch_body(e["number"])
            lines = describe(body)
        except Exception as error:  # one unreadable PR must not lose the release notes
            print(f"::warning::no description for #{e['number']}: {error}", file=sys.stderr)
            body = body or ""

        # A PR that adds no feature and only cleans the repo up is left out, unless the author made it matter:
        # it is breaking, or it carries a written release note or an upgrade note.
        breaking_now = bool(bang or FOOTER.search(_clean(body)))
        steps = upgrade_lines(body)
        note = release_note_state(body)
        why, review = None, False

        def changed_files():
            if not ignore_by_files or files_of is None:
                return None
            try:
                return files_of(e["number"])
            except Exception:       # unknown files: the PR is not judged by them
                return None

        if not (breaking_now or steps or note == "written"):
            if note == "none":
                why = "release note: None"
            elif kind in ignore_types:
                if review_cleanup and kind in REVIEW_KINDS and CHANGES_SOMETHING.search(e["title"]):
                    if is_cleanup_files(changed_files()):
                        why = f"type {kind}, only documentation, test or CI files"
                    else:
                        review = True
                else:
                    why = f"type {kind}"
            elif kind not in ("feat", "fix", "perf") and is_cleanup_files(changed_files()):
                why = "only documentation, test or CI files"
        if why:
            ignored += 1
            print(f"::notice::not listed #{e['number']} ({why}): {e['title']}", file=sys.stderr)
            continue
        if review:
            print(f"::notice::kept for review #{e['number']} ({kind} that removes or replaces something): {e['title']}", file=sys.stderr)

        if breaking_now:
            group = BREAKING
        elif review:
            group = POSSIBLE_HEADING
        elif kind in ("feat", "fix", "perf", "") and _possible_breaking(e["title"], lines, extra_breaking):
            group = POSSIBLE_HEADING
        else:
            group = {"feat": "Features", "fix": "Fixes"}.get(kind, "Other changes")

        heading = f"**{scope}:** {subject}" if scope else subject
        by = "" if e["author"].endswith("[bot]") else f", by `@{e['author']}`"
        item = [f"- {_quiet(heading)} (#{e['number']}{by})"] + ["  " + _quiet(line) for line in lines]
        groups[group].append("\n".join(item))
        upgrades += [f"- {_quiet(line)} (#{e['number']})" for line in steps]

    kept_direct = []
    for sha, subject in direct:
        if _type_of(subject) in ignore_types:
            ignored += 1
        else:
            kept_direct.append((sha, subject))
    direct = kept_direct

    out = [f"Promotion PR #{n} is described by the {k} PRs inside it." for n, k in promotions]
    out += [f"> Note: {w}." for w in warnings]
    for name, items in groups.items():
        if items:
            out.append(_heading(name, emoji, POSSIBLE if name == POSSIBLE_HEADING else None) + "\n\n" + "\n".join(items))
    if upgrades:
        out.append(_heading(UPGRADE, emoji) + "\n\n" + "\n".join(upgrades))
    if direct:
        out.append(_heading(DIRECT, emoji, "Direct commits") + "\n\n" + "\n".join(f"- `{sha}` {_quiet(subject)}" for sha, subject in direct))
    if ahead:
        out.append(_heading(AHEAD, emoji, "On staging") + "\n\n" + "\n".join(f"- {_quiet(p['title'])} (#{p['number']})" for p in ahead))
    if not any(groups.values()) and not upgrades and not direct and not ahead:
        out.append("No user-facing changes.")
    if ignored and show_ignored:
        out.append(f"Not listed: {ignored} documentation, CI and clean-up changes.")
    compare = re.search(r"^\*\*Full Changelog\*\*.*$", generated, flags=re.M)
    if compare:
        out.append(compare.group(0))
    return "\n\n".join(out) + "\n"


# ---------------------------------------------------------------- GitHub
TRANSIENT = re.compile(r"timeout|timed out|temporarily|connection (reset|refused)|\bEOF\b|\b50[234]\b|rate limit", re.I)


def _with_retry(call, attempts=3, sleep=time.sleep):
    """Run call(); retry a transient network error (a timeout, a 502/503/504) with a growing wait. A real error is raised at once."""
    for attempt in range(attempts):
        try:
            return call()
        except RuntimeError as error:
            if attempt == attempts - 1 or not TRANSIENT.search(str(error)):
                raise
            sleep(2 ** attempt)


def _gh_json(*args):
    def call():
        result = subprocess.run(["gh", "api", *args], capture_output=True, encoding="utf-8")
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "gh api failed")
        return json.loads(result.stdout)

    return _with_retry(call)


def _memo(fn):
    cache = {}

    def wrapped(key):
        if key not in cache:
            cache[key] = fn(key)
        return cache[key]

    return wrapped


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--tag", required=True, help="the tag being released")
    parser.add_argument("--previous", help="previous tag of the same stream")
    parser.add_argument("--emoji", choices=["on", "off"], help="section markers; off by default; beats the settings file")
    parser.add_argument("--settings", help=f"settings file (default {SETTINGS_PATH} when it exists)")
    parser.add_argument("--compare-with", metavar="BRANCH", help="also list the PRs that are on BRANCH and not in this release")
    parser.add_argument("--no-expand", action="store_true", help="do not open promotion PRs")
    args = parser.parse_args()
    repo = os.environ["GITHUB_REPOSITORY"]

    settings_path = args.settings or (SETTINGS_PATH if Path(SETTINGS_PATH).is_file() else None)
    settings = load_settings(settings_path)
    emoji = resolve_emoji(args.emoji, settings["emoji"])

    request = [f"repos/{repo}/releases/generate-notes", "-f", f"tag_name={args.tag}"]
    if args.previous:
        request += ["-f", f"previous_tag_name={args.previous}"]
    generated = _gh_json(*request)["body"]

    def gh_json(path):
        return _gh_json(path)

    @_memo
    def pr_info(n):
        try:
            meta = gh_json(f"repos/{repo}/pulls/{n}")
        except Exception:      # an issue number, or a PR that cannot be read
            return None
        if not meta.get("number"):
            return None
        return {"number": meta["number"], "title": meta["title"], "user": meta["user"]["login"], "body": meta.get("body") or ""}

    @_memo
    def pulls_for_commit(sha):
        try:
            return [p["number"] for p in gh_json(f"repos/{repo}/commits/{sha}/pulls") if p.get("merged_at")]
        except Exception:
            return []

    captured = []

    def warm(rows):
        """Ask GitHub about many PRs and commits at once; the sequential pass then reads from the cache."""
        numbers = {n for _, s in rows for n in [_pr_number(s)] if n is not None}
        bare = [sha for sha, s in rows if _pr_number(s) is None]
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(pr_info, numbers))
            list(pool.map(pulls_for_commit, bare))

    @_memo
    def expand(number):     # remembered, so the --compare-with pass does not open the same promotion twice
        opened = promotion_expansion(gh_json, repo, number, settings["staging_branch"], pr_info, pulls_for_commit, warm=warm)
        if opened is not None:
            captured.append(opened)
        return opened

    def fetch_body(n):
        return gh_json(f"repos/{repo}/pulls/{n}")["body"]

    @_memo
    def pr_files(n):
        try:
            return [f["filename"] for f in _paged(gh_json, f"repos/{repo}/pulls/{n}/files")]
        except Exception:      # unknown files: the PR is kept
            return None

    ahead = None
    notes_for = lambda ahead_prs: build_notes(  # noqa: E731
        generated, fetch_body, expand=None if args.no_expand else expand, emoji=emoji,
        extra_breaking=settings["breaking_phrases"], ahead=ahead_prs, ahead_branch=args.compare_with or "staging",
        ignore_types=settings["ignore_types"], show_ignored=settings["show_ignored_count"],
        files_of=pr_files if settings["ignore_by_files"] else None, ignore_by_files=settings["ignore_by_files"],
        review_cleanup=settings["review_cleanup"])
    if args.compare_with:
        with contextlib.redirect_stderr(io.StringIO()):
            notes_for(None)  # the first pass opens the promotions, so we know which PRs are in the release
        in_release = {int(n) for _, _, n in PR_LINE.findall(generated)} | {p["number"] for o in captured for p in o.prs}
        promo = captured[-1].meta if captured else {"head": {"sha": args.tag}}
        ahead = prs_ahead(gh_json, repo, promo, args.compare_with, pr_info, pulls_for_commit, in_release)

    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(notes_for(ahead))


if __name__ == "__main__":
    main()
