"""Fail an agent-authored PR that changes the protected compliance/brand files.

    python tools/compliance_guard.py --base origin/main --head HEAD --head-ref claude/x --author some-login

Agent-authored = head branch starts with claude/ or agent/, the PR author is a bot, or any commit in the PR
carries a Claude co-author / session trailer. For those PRs:
  FROZEN files may not change at all;
  ADD_ONLY files may only gain lines (rules can get stricter, never looser).
Changes by the owner (a human branch without agent commits) are not blocked.
"""
import argparse
import subprocess
import sys

FROZEN = {
    "tests/compliance_baseline.json",
    "tests/test_compliance_guard.py",
    "tools/compliance_guard.py",
    ".github/workflows/compliance-guard.yml",
}
ADD_ONLY = {"agent_v2/compliance.py"}
AGENT_BRANCH_PREFIXES = ("claude/", "agent/")
AGENT_TRAILERS = ("co-authored-by: claude", "claude-session:", "generated with [claude code]")


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def is_agent(head_ref, author, messages):
    if head_ref.startswith(AGENT_BRANCH_PREFIXES):
        return True
    if author.endswith("[bot]"):
        return True
    low = messages.lower()
    return any(t in low for t in AGENT_TRAILERS)


def violations(base, head, existing_in_base):
    out = []
    for line in git("diff", "--numstat", f"{base}...{head}").splitlines():
        added, removed, path = line.split("\t", 2)
        if path not in existing_in_base:
            continue   # a brand-new file is not a change to a protected one
        if path in FROZEN:
            out.append(f"{path}: protected file changed")
        elif path in ADD_ONLY and removed not in ("0", "-"):
            out.append(f"{path}: {removed} line(s) removed or edited (only additions are allowed)")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--head-ref", default="")
    ap.add_argument("--author", default="")
    a = ap.parse_args(argv)
    messages = git("log", "--format=%an%n%B", f"{a.base}..{a.head}")
    if not is_agent(a.head_ref, a.author, messages):
        print("not an agent-authored PR: guard does not apply")
        return 0
    base_files = set(git("ls-tree", "-r", "--name-only", a.base).splitlines())
    bad = violations(a.base, a.head, base_files & (FROZEN | ADD_ONLY))
    if bad:
        print("Agent-authored PR touches protected compliance files:\n" + "\n".join(f"- {b}" for b in bad))
        return 1
    print("agent-authored PR: protected compliance files untouched (or only made stricter)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
