#!/usr/bin/env python3
"""scripts/bump_release.py: the logic behind /release, so it can be tested.

Run: python tests/test_bump_release.py
Uses throwaway git repositories (a bare one stands in for GitHub). No network.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "bump_release.py"
sys.path.insert(0, str(ROOT / "scripts"))

import bump_release as br  # noqa: E402

CHANGELOG = """# Changelog

All notable changes to this project.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.2.3] — 2026-01-01

### Added

- Something real.

---

"""


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def make_repo(branch="main"):
    """A repo with the plugin manifests and a changelog, one commit, on the given branch."""
    root = Path(tempfile.mkdtemp())
    git(root, "init", "-q", "-b", branch)
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "Tester")
    git(root, "config", "commit.gpgsign", "false")
    (root / ".claude-plugin").mkdir()
    (root / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "p", "version": "1.2.3"}, indent=2) + "\n")
    (root / ".claude-plugin" / "marketplace.json").write_text(json.dumps(
        {"metadata": {"version": "1.2.3"}, "plugins": [{"name": "p", "version": "1.2.3"}]}, indent=2) + "\n")
    (root / "CHANGELOG.md").write_text(CHANGELOG)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    return root


def run(root, *args):
    return subprocess.run([sys.executable, str(SCRIPT), "--root", str(root), *args], capture_output=True, text=True)


def fill(root, text="- A real change."):
    path = root / "CHANGELOG.md"
    path.write_text(path.read_text().replace(br.PLACEHOLDER, text))


class Bump(unittest.TestCase):
    def test_each_kind(self):
        self.assertEqual(br.bump("1.2.3", "patch"), "1.2.4")
        self.assertEqual(br.bump("1.2.3", "minor"), "1.3.0")
        self.assertEqual(br.bump("1.2.3", "major"), "2.0.0")

    def test_a_bad_kind_or_version_is_refused(self):
        with self.assertRaises(ValueError):
            br.bump("1.2.3", "huge")
        with self.assertRaises(ValueError):
            br.bump("1.2", "patch")


class Prepare(unittest.TestCase):
    def test_it_bumps_both_manifests_and_adds_a_section_without_touching_git(self):
        root = make_repo()
        r = run(root, "prepare", "minor")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads((root / ".claude-plugin/plugin.json").read_text())["version"], "1.3.0")
        market = json.loads((root / ".claude-plugin/marketplace.json").read_text())
        self.assertEqual((market["metadata"]["version"], market["plugins"][0]["version"]), ("1.3.0", "1.3.0"))
        log = (root / "CHANGELOG.md").read_text()
        self.assertIn("## [1.3.0] — ", log)
        self.assertLess(log.index("## [1.3.0]"), log.index("## [1.2.3]"))
        self.assertIn(br.PLACEHOLDER, log)
        self.assertEqual(git(root, "rev-list", "--count", "HEAD"), "1")          # no commit
        self.assertEqual(len(git(root, "status", "--porcelain").splitlines()), 3)  # three edited files, nothing staged

    def test_a_second_prepare_does_not_stack_another_section(self):
        root = make_repo()
        run(root, "prepare", "patch")
        r = run(root, "prepare", "patch")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual((root / "CHANGELOG.md").read_text().count("## [1."), 2)


class CheckAndCommit(unittest.TestCase):
    def test_check_fails_while_the_placeholder_is_there_and_passes_after(self):
        root = make_repo()
        run(root, "prepare", "patch")
        self.assertEqual(run(root, "check").returncode, 1)
        fill(root)
        self.assertEqual(run(root, "check").returncode, 0)

    def test_commit_refuses_with_the_placeholder_and_changes_nothing(self):
        root = make_repo()
        run(root, "prepare", "patch")
        r = run(root, "commit")
        self.assertEqual(r.returncode, 1)
        self.assertIn("fill in", (r.stdout + r.stderr).lower())
        self.assertEqual(git(root, "rev-list", "--count", "HEAD"), "1")

    def test_commit_after_filling_makes_one_commit_of_the_three_files_only(self):
        root = make_repo()
        run(root, "prepare", "patch")
        fill(root)
        (root / "unrelated.txt").write_text("not part of the release")
        r = run(root, "commit")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(git(root, "rev-list", "--count", "HEAD"), "2")
        self.assertEqual(git(root, "log", "-1", "--format=%s"), "chore: bump version to 1.2.4")
        changed = set(git(root, "show", "--name-only", "--format=", "HEAD").splitlines())
        self.assertEqual(changed, {".claude-plugin/plugin.json", ".claude-plugin/marketplace.json", "CHANGELOG.md"})
        self.assertIn("unrelated.txt", git(root, "status", "--porcelain"))

    def test_commit_message_has_no_attribution_trailer(self):
        root = make_repo()
        run(root, "prepare", "patch")
        fill(root)
        run(root, "commit")
        body = git(root, "log", "-1", "--format=%B")
        self.assertNotIn("Co-Authored-By", body)
        self.assertNotIn("Generated with", body)

    def test_the_commit_does_not_push_unless_asked(self):
        root = make_repo()
        remote = Path(tempfile.mkdtemp())
        git(remote, "init", "-q", "--bare", "-b", "main")
        git(root, "remote", "add", "origin", str(remote))
        git(root, "push", "-q", "origin", "main")
        run(root, "prepare", "patch")
        fill(root)
        run(root, "commit")
        self.assertEqual(git(remote, "rev-list", "--count", "main"), "1")

    def test_push_goes_to_the_current_branch_never_a_hard_coded_main(self):
        root = make_repo(branch="staging")
        remote = Path(tempfile.mkdtemp())
        git(remote, "init", "-q", "--bare", "-b", "main")
        git(root, "remote", "add", "origin", str(remote))
        git(root, "push", "-q", "origin", "staging")
        run(root, "prepare", "patch")
        fill(root)
        r = run(root, "commit", "--push")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(git(remote, "rev-list", "--count", "staging"), "2")
        self.assertNotIn("main", git(remote, "branch", "--list").replace("*", "").split())


class Notes(unittest.TestCase):
    def test_notes_prints_the_section_without_its_header_or_the_rule(self):
        root = make_repo()
        r = run(root, "notes", "--version", "1.2.3")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), "### Added\n\n- Something real.")

    def test_notes_for_a_version_that_is_not_there_fails(self):
        self.assertNotEqual(run(make_repo(), "notes", "--version", "9.9.9").returncode, 0)


class Docs(unittest.TestCase):
    def read(self, *parts):
        return ROOT.joinpath(*parts).read_text(encoding="utf-8")

    def test_the_command_uses_the_script_and_never_pushes_by_itself(self):
        text = self.read("commands", "release.md")
        self.assertIn("scripts/bump_release.py", text)
        self.assertNotIn("git push origin main", text)
        self.assertNotIn("fill in before pushing)_\"", text)
        self.assertIn("prepare", text)

    def test_the_readme_says_what_the_command_does(self):
        text = self.read("README.md")
        self.assertNotIn("Semver bump, release notes, git tag", text)
        self.assertIn("scripts/release_notes.py", text)


if __name__ == "__main__":
    unittest.main(verbosity=1)
