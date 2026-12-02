# Release notes: an example

One invented repo, one promotion. Staging is promoted to production with a **squash**, so GitHub's generated notes list
two PRs: a CI gate and the promotion itself. The promotion holds 11 PRs. The same input goes through two versions of
`scripts/release_notes.py`.

The **After** block below is what `scripts/release_notes.py` generates today. `tests/test_release_notes.py` rebuilds
the fixture and fails if the code and this block ever differ. The **Before** block is the output of the script before
promotion PRs were opened, kept here for comparison.

## Before

The promotion's description is cut mid-sentence, and the 11 PRs inside it are not mentioned.

```markdown
## Other changes

- shared workflow gate (#12, by `@dev`)
  Adds a reusable workflow that checks plans and docs; a no-op otherwise.
- Pushing v1.4.0 (Staging) to Prod (#40, by `@lead`)
  This release adds saved carts, size filters in search, user roles and a retry for payment callbacks. It also hardens the API: the orders endpoint reads its token from the header, readiness now checks the database, and a deprecated storage image is replaced by a maintained one, so a slow database no longer leaves the shop half available while the checkout keeps taking orders from customers who are…

**Full Changelog**: https://github.com/acme/shop/compare/v1.3.0-prod...v1.4.0-prod
```

## After

Run with `--compare-with staging`.

```markdown
Promotion PR #40 is described by the 11 PRs inside it.

## Breaking changes

- drop the v1 orders API (#31, by `@dev`)
  The v1 orders API is removed; use v2.
  BREAKING CHANGE: v1 endpoints return 404.

## Possible breaking changes (review before publishing)

- **api:** read the token from the header only (#23, by `@dev`)
  The orders endpoint no longer accepts `?token=`; send an Authorization header.
- **api:** readiness checks the database; 503 when it is down (#24, by `@dev`)
  `/health/ready` returns 503 when the database is unreachable (it used to return 200).
- **storage:** replace a deprecated image with a maintained one (#26, by `@dev`)

## Features

- **cart:** save carts between sessions (#21, by `@dev`)
  Carts are kept when you sign out and in again.
- **search:** filter results by size (#22, by `@dev`)
  Search results can be filtered by size.

## Fixes

- **checkout:** retry payment callbacks after a timeout (#25, by `@dev`)
  Payment callbacks are retried after a timeout instead of being lost.

## Other changes

- Add user roles (#30, by `@dev`)
  Admins can give users read-only access.

## Upgrade notes

- Update API clients that send the token in the query string. (#23)

## Direct commits (no pull request)

- `a1b2c3d` fix: correct a typo in the invoice footer

## On staging, not in this release

- feat: gift cards (#44)

Not listed: 5 documentation, CI and clean-up changes.

**Full Changelog**: https://github.com/acme/shop/compare/v1.3.0-prod...v1.4.0-prod
```

## How to read it

- **The promotion is opened.** The line `Promotion PR #40 is described by the 11 PRs inside it.` says so, and each PR inside has its own entry. A promotion is a PR from the staging branch into a production branch, or a very large PR that holds at least two PRs.
- **Breaking changes.** A `type!:` title or a `BREAKING CHANGE:` footer line is a confirmed breaking change.
- **Possible breaking changes (review before publishing).** Wording such as "no longer accepts" or "used to return" lands here, and so does a `chore`, `build`, `refactor` or `ci` PR whose title says it removes or replaces something. Someone reads these before the release is published.
- **Upgrade notes.** Each PR's `## Upgrade note` lines are collected here with the PR they came from.
- **Not listed.** Documentation, CI, test, style, build, refactor and chore PRs add no feature and are left out, and the last line counts them. A PR with a written `## Release note` or `## Upgrade note`, or a breaking one, stays.
- **Direct commits.** A commit that belongs to no PR is listed on its own; documentation and CI commits are not.
- **On staging, not in this release.** The PRs that are on the staging branch and not in this release: the next release.

Settings, flags and the rules for what is left out are in [WORKFLOWS.md](WORKFLOWS.md) (the Release workflow) and in the Release notes section of the [README](../README.md).
