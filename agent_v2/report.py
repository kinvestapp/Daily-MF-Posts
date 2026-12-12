"""Sunday report to the owner (plain language), plus the weekly journal entry. No model calls.

Writes data/weekly_report.md, appends a mechanical entry to data/agent_journal.md, and opens a `weekly-report`
GitHub issue (GitHub emails it to the owner). Approval requests come from data/approvals.json (status pending)
and are written as one question per decision.

Week = the 7 IST days ending yesterday. Instagram and Facebook are reported separately.
"""
import datetime
import json
import os
import subprocess
from pathlib import Path

from . import experiments, learner, self_changes
from .flags import IST

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "data" / "weekly_report.md"
JOURNAL = ROOT / "data" / "agent_journal.md"
APPROVALS = ROOT / "data" / "approvals.json"
ACCOUNT = ROOT / "data" / "account_metrics.jsonl"

POST_KEYS = {
    "instagram": [("reach", "reach"), ("non-follower reach", "reach_non_followers"), ("follows", "follows"),
                  ("saves", "saved"), ("shares", "shares"), ("profile visits", "profile_visits")],
    "facebook": [("reach", "fb_reach"), ("non-follower reach", "fb_reach_non_followers"),
                 ("reactions", "fb_reactions"), ("shares", "fb_shares"), ("comments", "fb_comments"),
                 ("link clicks", "fb_clicks")],
}
ACCOUNT_KEYS = {
    "instagram": [("account reach (all content)", "reach"), ("account non-follower reach", "reach_non_followers"),
                  ("profile visits (account)", "profile_views"), ("enquiries: website taps", "website_clicks"),
                  ("enquiries: profile link taps", "profile_links_taps")],
    "facebook": [("page reach", "fb_page_reach"), ("page follows", "fb_page_follows"), ("page views", "fb_page_views")],
}


def weeks(today):
    end = today - datetime.timedelta(days=1)
    this = (end - datetime.timedelta(days=6), end)
    last = (this[0] - datetime.timedelta(days=7), this[0] - datetime.timedelta(days=1))
    return this, last


def _in(d, rng):
    return rng[0].isoformat() <= d <= rng[1].isoformat()


def post_totals(rows, rng, keys):
    tot, n = {}, 0
    for r in rows:
        if not _in(r["date"], rng):
            continue
        n += 1
        for _, k in keys:
            v = r["m"].get(k)
            if v is not None:
                tot[k] = tot.get(k, 0) + v
    return n, tot


def account_totals(platform, rng, path=None):
    path = Path(path) if path else ACCOUNT
    tot = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r["platform"] == platform and _in(r["day"], rng):
                for k, v in r["metrics"].items():
                    if isinstance(v, (int, float)):
                        tot[k] = tot.get(k, 0) + v
    return tot


def _fmt(cur, prev):
    if cur is None:
        return "not available yet"
    if prev in (None, 0):
        return f"{cur:g}" + ("" if prev is None else " (last week 0)")
    ch = (cur - prev) / prev
    return f"{cur:g} (last week {prev:g}, {ch:+.0%})"


def platform_section(platform, this, last, include_backfill):
    rows = learner.load_posts(platform=platform, include_backfill=include_backfill)
    keys = POST_KEYS[platform]
    n1, t1 = post_totals(rows, this, keys)
    n0, t0 = post_totals(rows, last, keys)
    lines = [f"### {platform.title()}", "", f"Posts with data: {n1} this week, {n0} last week.", ""]
    for label, k in keys:
        lines.append(f"- {label}: {_fmt(t1.get(k), t0.get(k) if n0 else None)}")
    a1, a0 = account_totals(platform, this), account_totals(platform, last)
    for label, k in ACCOUNT_KEYS[platform]:
        if k in a1 or k in a0:
            lines.append(f"- {label}: {_fmt(a1.get(k), a0.get(k))}")
    return lines


def changes_this_week(since):
    try:
        out = subprocess.run(["git", "log", f"--since={since}", "--no-merges", "--format=%s"], cwd=ROOT,
                             capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return ["- (git history not available in this run)"]
    skip = ("Insights snapshot", "Daily carousel", "Record published", "Stock Lens", "Comment replies",
            "Weekly planner", "Agent improver", "Weekly report")
    subjects = [s for s in out.splitlines() if s and not s.startswith(skip)]
    return [f"- {s}" for s in subjects[:15]] or ["- no code or strategy changes this week"]


def self_change_lines(this):
    d = self_changes.load()
    out = []
    for c in d["changes"]:
        if c.get("status") == "evaluating":
            ev = c.get("evaluation", {})
            out.append(f"- {c['id']} {c['title']}: being evaluated" + (f" by {ev['experiment']}" if ev.get("experiment") else "")
                       + f" (flag `{c['flag']}`)")
        elif c.get("decided_on", "") >= this[0].isoformat():
            out.append(f"- {c['id']} {c['title']}: **{c['status']}** on {c['decided_on']}. {c.get('result', '')}")
    try:
        first = next(l for l in self_changes.BRIEF.read_text(encoding="utf-8").splitlines() if l.startswith("**"))
        out.append(f"- Next code change: {first.strip('*')}")
    except (OSError, StopIteration):
        pass
    return out or ["- none"]


def approvals():
    try:
        items = json.loads(APPROVALS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [a for a in items if a.get("status") == "pending"]


def build(today=None):
    today = today or datetime.datetime.now(IST).date()
    this, last = weeks(today)
    d = experiments.load()
    lines = [f"# K-Invest weekly report: {this[0]:%d %b} to {this[1]:%d %b %Y}", "",
             "Plain-language summary for the owner. Estimates come with 90% ranges; a \"winner\" needs at least 90% "
             "confidence and enough reach behind it, so most weeks the honest answer is \"not enough evidence yet\".", "",
             "## Results this week vs last week", ""]
    for platform in ("instagram", "facebook"):
        lines += platform_section(platform, this, last, include_backfill=(platform == "facebook")) + [""]
    lines += ["## Experiments", ""]
    finished = [e for e in d["experiments"] if e.get("status") == "finished" and e.get("decided_on", "") >= this[0].isoformat()]
    for e in finished:
        lines.append(f"- **{e['id']} finished** ({e['variable']}): {e['result']}. Default is now `{e.get('kept')}`.")
    for e in experiments.running(d):
        arms = (e.get("latest") or {}).get("arms", {})
        detail = "; ".join(f"{a}: {s['estimate']} (90% range {s['ci90'][0]} to {s['ci90'][1]}, {s['posts']} posts, {s['verdict']})"
                           for a, s in arms.items()) or "no data yet"
        lines.append(f"- **{e['id']} running** ({e['variable']}, measured on {e['metric']}): {detail}")
    if not finished and not experiments.running(d):
        lines.append("- none running")
    lines += ["", "## What I changed this week, and why", ""] + changes_this_week((today - datetime.timedelta(days=7)).isoformat())
    lines += ["", "## Self-changes (code behind flags)", ""] + self_change_lines(this)
    lines += ["", "## What I will test next", ""]
    nxt = [e for e in d["experiments"] if e.get("status") in ("queued", "backlog")][:3]
    lines += [f"- {e['id']} {e['variable']}: {e['hypothesis']}" for e in nxt] or ["- (backlog empty)"]
    lines += ["", "## Approvals I need", ""]
    pend = approvals()
    lines += [f"{i}. {a['question']}" + (f" (cost: {a['cost']})" if a.get("cost") else "") for i, a in enumerate(pend, 1)] or ["None this week."]
    lines += ["", "## Learning detail (all variables)", ""]
    for label, c in learner.summary_tables().items():
        lines += [f"**{label}**", ""] + learner.fmt_comparison(c) + [""]
    return "\n".join(lines) + "\n", this, finished


def journal_entry(this, finished, d):
    run = experiments.running(d)
    parts = [f"\n## {this[1].isoformat()}: weekly run (automatic)\n"]
    seen = []
    for e in run:
        arms = (e.get("latest") or {}).get("arms", {})
        if arms:
            seen.append(f"{e['id']} {e['variable']}: " + ", ".join(f"{a} {s['estimate']} [{s['verdict']}]" for a, s in arms.items()))
        else:
            seen.append(f"{e['id']} {e['variable']}: no data yet")
    parts.append("**Data showed:** " + ("; ".join(seen) or "no experiment running") + "\n")
    parts.append("**Decided:** " + ("; ".join(f"{e['id']}: {e['result']}" for e in finished) or "nothing cleared the decision rule") + "\n")
    parts.append("**Belief now:** the defaults in data/experiments.json (" +
                 ", ".join(f"{k}={v}" for k, v in d.get("defaults", {}).items()) + ").\n")
    return "".join(parts)


def open_issue(title, body):
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        print("[report] no GITHUB_TOKEN/GITHUB_REPOSITORY: report written to file only")
        return None
    import requests
    r = requests.post(f"https://api.github.com/repos/{repo}/issues",
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                      json={"title": title, "body": body, "labels": ["weekly-report"]}, timeout=30)
    r.raise_for_status()
    return r.json().get("html_url")


def main():
    decisions = experiments.judge()
    decisions += self_changes.sync()
    self_changes.journal([x for x in decisions if x.startswith("C")])
    print("\n".join(f"[report] {x}" for x in decisions))
    text, this, finished = build()
    REPORT.write_text(text, encoding="utf-8")
    with open(JOURNAL, "a", encoding="utf-8") as f:
        f.write(journal_entry(this, finished, experiments.load()))
    url = open_issue(f"Weekly report {this[0]:%d %b} to {this[1]:%d %b}", text)
    print(f"[report] written; issue: {url}")


if __name__ == "__main__":
    from .alerts import run_guarded
    run_guarded("report", main)
