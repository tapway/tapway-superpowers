#!/usr/bin/env python3
"""Commit hooks run only on real `git commit` commands (#122).

The Claude Code `if: Bash(git commit:*)` filter is not enough on its own: the
secret scan, quality gate and dependency audit fired on commands such as `ls`.
Each script now reads the payload and checks the command itself.
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from hooks.lib.hook_payload import is_git_commit  # noqa: E402

HOOKS = os.path.join(ROOT, "hooks")
FAIL = []


def check(cond, label):
    print(f"  {'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        FAIL.append(label)


def payload(command):
    return json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                       "tool_input": {"command": command}})


def run_hook(name, repo, stdin):
    script = os.path.join(HOOKS, name, f"{name}.sh")
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=ROOT)
    return subprocess.run(["bash", script], cwd=repo, input=stdin, env=env,
                          capture_output=True, text=True, timeout=60)


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   cwd=repo, check=True, capture_output=True)


def new_repo():
    repo = tempfile.mkdtemp()
    git(repo, "init", "-q")
    return repo


def write(repo, rel, text):
    path = os.path.join(repo, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


print("[1] is_git_commit")
for cmd in ['git commit -m "x"', 'cd app && git commit -m x', "git -C repo commit -m x",
            "git -c user.name=a commit", "FOO=1 git commit", 'bash -c "git commit -m x"',
            "git commit", "git -p commit -m x", "git --git-dir .git commit -m x"]:
    check(is_git_commit(cmd), f"commit: {cmd}")
for cmd in ["ls -la", "gh pr view 1", "git status && ls", 'for f in $(ls); do echo "$f"; done',
            "echo $?", "echo done", ""]:
    check(not is_git_commit(cmd), f"not a commit: {cmd!r}")

LS, COMMIT = payload("ls -la"), payload('git commit -m "x"')

print("\n[2] pre-commit-secrets")
repo = new_repo()
write(repo, "app.py", 'password = "hunter2"\n')
git(repo, "add", "app.py")
check(run_hook("pre-commit-secrets", repo, LS).returncode == 0, "ls passes with a staged secret")
write(repo, ".gitattributes", "*.py -diff\n")
git(repo, "config", "color.ui", "always")
r = run_hook("pre-commit-secrets", repo, COMMIT)
check(r.returncode == 2, "-diff attribute and colour do not hide the secret")
os.remove(os.path.join(repo, ".gitattributes"))
r = run_hook("pre-commit-secrets", repo, COMMIT)
check(r.returncode == 2 and "app.py" in r.stderr, "git commit with a staged secret blocks")
check(run_hook("pre-commit-secrets", repo, "").returncode == 2,
      "empty payload still scans (fails closed)")
git(repo, "commit", "-q", "--no-verify", "-m", "old")
write(repo, "app.py", 'password = "hunter2"\nprint("new line")\n')
git(repo, "add", "app.py")
check(run_hook("pre-commit-secrets", repo, COMMIT).returncode == 0,
      "secret already committed, clean added line passes")

print("\n[3] pre-commit-gate")
repo = new_repo()
write(repo, "frontend/package.json",
      '{"name":"t","version":"1.0.0","scripts":{"lint":"exit 1"}}')
write(repo, "frontend/package-lock.json", '{"lockfileVersion":3,"packages":{}}')
check(run_hook("pre-commit-gate", repo, LS).returncode == 0, "ls passes with failing lint")
r = run_hook("pre-commit-gate", repo, COMMIT)
check(r.returncode == 2, "git commit with failing lint blocks")
check("Frontend lint failed" in r.stderr, "failure reason reaches stderr")

print("\n[4] dependency-audit")
repo = new_repo()
r = run_hook("dependency-audit", repo, LS)
check(r.returncode == 0 and "Running dependency audit" not in r.stdout + r.stderr,
      "ls skips the audit")
check(run_hook("dependency-audit", repo, COMMIT).returncode == 0,
      "git commit with no lockfiles passes")

write(repo, "package-lock.json", '{"lockfileVersion":3,"packages":{}}')
git(repo, "add", "package-lock.json")
git(repo, "commit", "-q", "--no-verify", "-m", "lock")
r = run_hook("dependency-audit", repo, COMMIT)
check(r.returncode == 0 and "npm audit" not in r.stderr,
      "committed lockfile, none staged: no audit (#116)")

print("\n[5] post-commit-release-note")
repo = new_repo()
write(repo, "a.txt", "a\n")
git(repo, "add", "a.txt")
git(repo, "commit", "-q", "-m", "feat: first")
notes = os.path.join(repo, "CHANGELOG.unreleased.md")
run_hook("post-commit-release-note", repo, LS)
check(not os.path.exists(notes), "ls does not re-append the last commit")
run_hook("post-commit-release-note", repo, COMMIT)
check(os.path.exists(notes) and "feat" in open(notes).read(), "git commit appends a note")

print(f"\n{len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
