---
issue: 117
title: Describe what a promotion PR ships, add upgrade and breaking sections, stop /release pushing a placeholder
date: 2026-12-02
---

# Promotion-aware release notes and a safe /release — Implementation Plan

> Written with the implementation, to record what was built and why.

**Goal:** A production release describes every PR it ships, whether staging was promoted by squash or by merge commit, and tells upgraders what they must do. `/release` never publishes a placeholder.

**Problem:** #97 described each PR with its own `## Release note`, which works only while every PR is its own line in the release. A product repo promoted staging with one squash of 463 commits (67 PRs): the notes listed two entries, one of them the promotion PR with its description cut mid-sentence. Five PRs that had been on staging for three days were in the production build but not in the promotion's description or in the release body written from it. Breaking changes nobody labelled never reached the notes, and `/release` committed and pushed a `_(fill in before pushing)_` placeholder to `main` in one script.

**Out of scope:**
- AI-written summaries (same decision as #97).
- Replacing the `release.yml` of projects already set up.
- Requiring merge-commit promotions. The squash is read through instead.
- A per-repo `template` setting (`technical` or `storytelling`) and the section-name setting: open questions in #117.
- A CI warning when a release body omits a PR that is inside the promotion, and listing the files that differ between production and staging.
- Letting `/release` fill the changelog section from `release_notes.py`.

## Branch 1: feat/promotion-release-notes

### Task 1.1: Notes builder

**Files:**
- Modify: `scripts/release_notes.py`
- Modify: `tests/test_release_notes.py`

**Acceptance:**
- [x] A promotion PR (head `staging` into a production branch, or 30+ commits holding at least two PRs) is opened; the PRs inside are described instead of the one-line promotion
- [x] Above 250 commits the range is read through the compare API; a range that cannot be read completely is said so in the notes
- [x] Commits that belong to no PR are listed separately
- [x] Descriptions are cut at a sentence end, never inside a word
- [x] `## Upgrade note` lines become an **Upgrade notes** section
- [x] `type!:` or a `BREAKING CHANGE:` footer line is a confirmed breaking change; text such as "no longer accepts" or "used to return" goes to a separate **Possible breaking changes (review before publishing)** section
- [x] Emoji markers are off by default (Unicode characters, never shortcodes); `--emoji on|off` beats `.github/release-notes.json`
- [x] `--compare-with BRANCH` lists the PRs that are on that branch and not in the release
- [x] A transient network error is retried; a promotion that cannot be opened keeps its own line and a warning
- [x] `Feat/...` and `Fix/...` titles group like `feat:` and `fix:`
- [x] PRs that add no feature and only clean the repo up are left out: typed `docs`, `ci`, `chore`, `test`, `style`, `build` or `refactor`, a release note of `None`, or an untyped PR that changes only docs, tests or CI files. A breaking PR, or one with a written `## Release note` or an `## Upgrade note`, stays. The notes end with a "Not listed: N" line and the CI log names each PR left out
- [x] A `chore`, `build`, `refactor` or `ci` PR whose title says it removes or replaces something (or mentions ports, nginx or routes) goes to the review list instead, unless its changed files are only docs, tests or CI; `docs`, `test` and `style` never do

### Task 1.2: /release

**Files:**
- Create: `scripts/bump_release.py`
- Create: `tests/test_bump_release.py`
- Modify: `commands/release.md`
- Modify: `README.md`
- Modify: `.github/workflows/skills-tests.yml`

**Acceptance:**
- [x] `prepare` bumps both manifests and adds a changelog section without a commit or a push
- [x] `commit` refuses while the placeholder is there, commits only the three files, adds no trailer, and pushes only with `--push`, only the current branch
- [x] The README says what `/release` does and where product release notes come from
- [x] The new test file runs in CI

### Task 1.3: Authoring and docs

**Files:**
- Modify: `.github/pull_request_template.md`
- Modify: `skills/pr/SKILL.md` and its three mirrors (`codex/`, `hermes/`, `hermes/plugin/`)
- Modify: `docs/WORKFLOWS.md`
- Modify: `README.md`

**Acceptance:**
- [x] The PR template and every copy of the `pr` skill ask for `## Upgrade note`
- [x] The squash edge case in `docs/WORKFLOWS.md` describes the new behaviour and the settings file

## Decisions

- **The squash is read through, not trusted.** The README told teams to promote with a merge commit; the evidence is that a promotion's description can leave out PRs, so the PRs inside have to be read either way.
- **Expansion never fails a release.** If a promotion cannot be opened, its own line is kept with a warning, and transient network errors are retried first.
- **Breaking-change heuristics are labelled, not trusted.** They only fill a separate review section.
- **Per-repo settings, one run per repo.** A backend and a frontend repo each run the script with their own `.github/release-notes.json`, so their notes can differ.
- **Clean-up PRs are left out, and counted.** They add no feature, and in a real promotion they were roughly half of "Other changes". A count line keeps the notes honest about what is not listed. The author can always make one matter with a release note or an upgrade note. A `feat` or `fix` is kept unless its release note says `None`, and the files rule never overrides a `feat`, `fix` or `perf` type. A clean-up PR that removes or replaces something is not dropped: in real promotions this kept a deployment image swap, a removed Redis stream, and two port or route changes (and one test clean-up that also touched a schema file, for a human look), all of which a type-only rule would have hidden from upgraders. It is judged by its title, because descriptions are long and full of ordinary prose.
- **Workflows are unchanged.** Expansion is on by default inside the script; `--compare-with` and `--emoji` exist but are not wired into `release.yml`.

## Verified on real data (2026-12-02)

| Run | Before | After |
|---|---|---|
| A private product repo, backend, squash promotion of 463 commits (67 PRs) | 2 entries | 56 entries listed, 11 clean-up PRs not listed and counted; the five PRs missing from the hand-written body are present; 6 under possible breaking (3 of them clean-up PRs kept for review); 3 PRs listed as on staging and not in the release |
| The same product, frontend, squash of 358 commits (51 PRs) | 2 entries | 44 entries listed, 7 not listed and counted; 2 clean-up PRs kept for review |
| This repo, `v2.14.1-prod` (not a promotion) | 1 entry | 1 entry, unchanged |

The first backend run hit a GitHub timeout on the very first request. The script kept the promotion's line and warned, which is the fallback working, and that run is what led to the retry.
