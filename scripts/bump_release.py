#!/usr/bin/env python3
"""The logic behind /release (commands/release.md), as a script so it can be tested.

    bump_release.py [--root DIR] prepare patch|minor|major   bump both manifests, add a changelog section. No git writes.
    bump_release.py [--root DIR] check                       exit 1 while the newest changelog section still has the placeholder
    bump_release.py [--root DIR] commit [--push]             commit the three files; refuses while the placeholder is there;
                                                             --push pushes the CURRENT branch (never a hard-coded one)
    bump_release.py [--root DIR] notes --version X.Y.Z       print that version's changelog section (for `gh release create`)

This bumps THIS plugin's own version. It does not read pull requests: the notes of a product repo's release come from
scripts/release_notes.py, run by the release workflow.
"""
import argparse
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

PLACEHOLDER = "- _(fill in before pushing)_"
MANIFESTS = (".claude-plugin/plugin.json", ".claude-plugin/marketplace.json")
FILES = MANIFESTS + ("CHANGELOG.md",)
SECTION_START = re.compile(r"^## \[", re.M)


def bump(version, kind):
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"not a MAJOR.MINOR.PATCH version: {version!r}")
    major, minor, patch = (int(x) for x in version.split("."))
    if kind == "major":
        return f"{major + 1}.0.0"
    if kind == "minor":
        return f"{major}.{minor + 1}.0"
    if kind == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError(f"kind must be patch, minor or major, not {kind!r}")


def read_version(root):
    return json.loads((root / MANIFESTS[0]).read_text(encoding="utf-8"))["version"]


def write_manifests(root, new):
    for rel in MANIFESTS:
        path = root / rel
        data = json.loads(path.read_text(encoding="utf-8"))
        if "version" in data:
            data["version"] = new
        if "metadata" in data:
            data["metadata"]["version"] = new
        for plugin in data.get("plugins", []):
            plugin["version"] = new
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def sections(text):
    """[(version, body)] for every '## [X.Y.Z] — date' section, newest first as written in the file."""
    starts = [m.start() for m in SECTION_START.finditer(text)] + [len(text)]
    out = []
    for a, b in zip(starts, starts[1:]):
        block = text[a:b]
        m = re.match(r"## \[([^\]]+)\][^\n]*\n", block)
        if m:
            out.append((m.group(1), block[m.end():]))
    return out


def top_has_placeholder(text):
    found = sections(text)
    return bool(found) and PLACEHOLDER in found[0][1]


def add_section(text, new, today):
    if any(v == new for v, _ in sections(text)):
        raise ValueError(f"CHANGELOG.md already has a section for {new}")
    block = f"## [{new}] — {today}\n\n### Added\n\n{PLACEHOLDER}\n\n---\n\n"
    m = SECTION_START.search(text)
    if not m:
        return text.rstrip("\n") + "\n\n" + block
    return text[: m.start()] + block + text[m.start():]


def section_notes(text, version):
    for v, body in sections(text):
        if v == version:
            body = body.split("\n---", 1)[0]
            return body.strip("\n")
    return None


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def cmd_prepare(root, kind):
    changelog = root / "CHANGELOG.md"
    text = changelog.read_text(encoding="utf-8")
    if top_has_placeholder(text):
        print("CHANGELOG.md already has a section waiting to be filled in. Fill it in (or remove it and revert the manifests) before preparing another.", file=sys.stderr)
        return 2
    current = read_version(root)
    new = bump(current, kind)
    text = add_section(text, new, datetime.date.today().isoformat())
    write_manifests(root, new)
    changelog.write_text(text, encoding="utf-8")
    print(f"Bumped {current} -> {new} in {', '.join(MANIFESTS)} and added a [{new}] section to CHANGELOG.md.")
    print("Nothing is committed. Write what changed under the new section, then run: bump_release.py commit")
    return 0


def cmd_check(root):
    if top_has_placeholder((root / "CHANGELOG.md").read_text(encoding="utf-8")):
        print("The newest CHANGELOG.md section still has the placeholder: fill it in.")
        return 1
    print("Changelog section is filled in.")
    return 0


def cmd_commit(root, push):
    text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    if top_has_placeholder(text):
        print("Fill in the newest CHANGELOG.md section first: it still has the placeholder. Nothing was committed.", file=sys.stderr)
        return 1
    version = read_version(root)
    found = sections(text)
    if not found or found[0][0] != version:
        print(f"The newest CHANGELOG.md section is [{found[0][0] if found else 'none'}] but the manifests say {version}. Run prepare first.", file=sys.stderr)
        return 1
    branch = git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if push and branch in ("", "HEAD"):
        print("Refusing to push from a detached HEAD.", file=sys.stderr)
        return 1
    git(root, "add", "--", *FILES)
    done = git(root, "commit", "-m", f"chore: bump version to {version}", "--", *FILES)
    if done.returncode:
        print((done.stdout + done.stderr).strip(), file=sys.stderr)
        return 1
    print(f"Committed {version} on {branch}.")
    if push:
        pushed = git(root, "push", "origin", branch)
        if pushed.returncode:
            print((pushed.stdout + pushed.stderr).strip(), file=sys.stderr)
            return 1
        print(f"Pushed {branch}.")
    else:
        print(f"Not pushed. To push: git push origin {branch}")
    print()
    print("Tag and publish (run locally; the web environment cannot push tags):")
    print(f"  git tag -a v{version} -m \"v{version}\"")
    print(f"  git push origin v{version}")
    print(f"  python3 scripts/bump_release.py notes --version {version} > release-notes.tmp")
    print(f"  gh release create v{version} --title \"v{version}\" --notes-file release-notes.tmp")
    return 0


def cmd_notes(root, version):
    notes = section_notes((root / "CHANGELOG.md").read_text(encoding="utf-8"), version)
    if notes is None:
        print(f"No [{version}] section in CHANGELOG.md", file=sys.stderr)
        return 1
    print(notes)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("kind", choices=["patch", "minor", "major"])
    sub.add_parser("check")
    c = sub.add_parser("commit")
    c.add_argument("--push", action="store_true")
    n = sub.add_parser("notes")
    n.add_argument("--version", required=True)
    a = ap.parse_args()
    root = Path(a.root).resolve()
    if a.cmd == "prepare":
        return cmd_prepare(root, a.kind)
    if a.cmd == "check":
        return cmd_check(root)
    if a.cmd == "commit":
        return cmd_commit(root, a.push)
    return cmd_notes(root, a.version)


if __name__ == "__main__":
    sys.exit(main())
