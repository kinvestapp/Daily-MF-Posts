"""Fail an agent-authored PR that changes the protected compliance/brand files.

    python tools/compliance_guard.py --base origin/main --head HEAD --head-ref claude/x --author some-login

Agent-authored = head branch starts with claude/ or agent/, the PR author is a bot, or any commit in the PR
carries a Claude co-author / session trailer. For those PRs:
  FROZEN files may not change at all;
  STRICTER_ONLY files (the linter) may change only if every BANNED_PATTERNS entry of the base branch is still
  present and REQUIRED_FOOTER is identical. The frozen behaviour tests (tests/test_compliance_guard.py, run in
  the same workflow) then prove the linter still catches every known violation.
Changes by the owner (a human branch without agent commits) are not blocked.
"""
import argparse
import ast
import subprocess
import sys

FROZEN = {
    "tests/compliance_baseline.json",
    "tests/test_compliance_guard.py",
    "tools/compliance_guard.py",
    ".github/workflows/compliance-guard.yml",
}
STRICTER_ONLY = {"agent_v2/compliance.py"}
ADD_ONLY = STRICTER_ONLY   # name kept for older tests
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


def constants(source):
    """BANNED_PATTERNS and REQUIRED_FOOTER as literal values from compliance.py source."""
    out = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in ("BANNED_PATTERNS", "REQUIRED_FOOTER"):
                try:
                    out[name] = ast.literal_eval(node.value)
                except ValueError:
                    out[name] = None   # not a literal any more: treated as a violation below
    return out


def stricter_problems(old_src, new_src):
    old, new = constants(old_src), constants(new_src)
    probs = []
    if new.get("BANNED_PATTERNS") is None:
        return ["BANNED_PATTERNS is missing or no longer a literal list"]
    gone = [p for p in old.get("BANNED_PATTERNS") or [] if p not in new["BANNED_PATTERNS"]]
    if gone:
        probs.append(f"patterns removed or changed: {gone}")
    if new.get("REQUIRED_FOOTER") != old.get("REQUIRED_FOOTER"):
        probs.append("REQUIRED_FOOTER changed")
    return probs


def violations(base, head, existing_in_base):
    out = []
    for line in git("diff", "--numstat", f"{base}...{head}").splitlines():
        added, removed, path = line.split("\t", 2)
        if path not in existing_in_base:
            continue   # a brand-new file is not a change to a protected one
        if path in FROZEN:
            out.append(f"{path}: protected file changed")
        elif path in STRICTER_ONLY:
            for p in stricter_problems(git("show", f"{base}:{path}"), git("show", f"{head}:{path}")):
                out.append(f"{path}: {p}")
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
