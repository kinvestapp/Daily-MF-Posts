"""Phase 3: the self-change loop (free: no API calls).

data/changes.json registers every behaviour the agent ships: its feature flag, how it is evaluated, and a rollback
note. Each week the improver
  1. syncs every change under evaluation with its result and flips its flag automatically:
       experiment finished, kept arm == the change's arm  -> "kept"         (flag stays on)
       experiment finished, challenger lost               -> "reverted"     (flag off: it made things worse)
       experiment finished, inconclusive                  -> "not adopted"  (flag off: no clear gain; can be re-tested)
       before_after: the after-window loses on the metric -> "reverted";  window over, not a loser -> "kept"
     and writes each decision to the journal;
  2. ranks the backlog (impact x confidence / effort, impact on non-follower reach) and writes the brief for the
     week's one self-change to data/next_change.md. The weekly coding session implements that brief as a PR.
Turning a flag off is the automatic rollback; the code stays until a cleanup PR removes it.
"""
import datetime
import json
from pathlib import Path

from . import experiments, learner
from .flags import FLAGS

ROOT = Path(__file__).resolve().parent.parent
CHANGES = ROOT / "data" / "changes.json"
BRIEF = ROOT / "data" / "next_change.md"
JOURNAL = ROOT / "data" / "agent_journal.md"
MAX_CONCURRENT = experiments.MAX_CONCURRENT
BEFORE_AFTER_DAYS = 14


def load(path=None):
    path = Path(path) if path else CHANGES
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("changes", [])
    d.setdefault("backlog", [])
    return d


def save(d, path=None):
    path = Path(path) if path else CHANGES
    path.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def set_flag(name, value, path=None):
    path = Path(path) if path else FLAGS
    try:
        f = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        f = {}
    f[name] = bool(value)
    path.write_text(json.dumps(f, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- evaluation
def _before_after(c, rows, today):
    shipped = datetime.date.fromisoformat(c["shipped"])
    days = int(c["evaluation"].get("window_days", BEFORE_AFTER_DAYS))
    t = datetime.date.fromisoformat(today)
    if (t - shipped).days < days:
        return None, None
    lo, hi = (shipped - datetime.timedelta(days=days)).isoformat(), (shipped + datetime.timedelta(days=days)).isoformat()
    tagged = []
    for r in rows:
        if c["evaluation"].get("format") and r.get("format") != c["evaluation"]["format"]:
            continue
        if lo <= r["date"] < c["shipped"]:
            arm = "before"
        elif c["shipped"] <= r["date"] < hi:
            arm = "after"
        else:
            continue
        tagged.append({**r, "variants": {**(r.get("variants") or {}), "_ba": arm}})
    cmp = learner.compare(tagged, "_ba", c.get("metric", "reach"), baseline="before")
    a = cmp["arms"].get("after", {})
    if a.get("verdict") == "loser":
        return "reverted", f"after-window lost to before-window on {c.get('metric', 'reach')} (P={a.get('p_beats_baseline', 0):.0%})"
    return "kept", f"not worse over {days} days ({a.get('verdict', 'no data')})"


def evaluate(c, exps, rows, today):
    """Returns (new_status, reason) or (None, None) while still evaluating."""
    ev = c.get("evaluation", {})
    if ev.get("type") == "experiment":
        e = next((x for x in exps["experiments"] if x["id"] == ev["experiment"]), None)
        if not e or e.get("status") != "finished":
            return None, None
        if e.get("kept") == ev["on_arm"]:
            return "kept", f"{e['id']}: {e.get('result')}"
        if "lost" in str(e.get("result", "")):
            return "reverted", f"{e['id']}: {e.get('result')}"
        return "not adopted", f"{e['id']}: {e.get('result')}"
    if ev.get("type") == "before_after":
        return _before_after(c, rows, today)
    return None, None


def sync(today=None, path=None, exp_path=None, flags_path=None, rows=None):
    """Apply evaluation results to every change under evaluation. Returns journal-ready decision lines."""
    today = today or datetime.date.today().isoformat()
    d = load(path)
    exps = experiments.load(exp_path)
    rows = rows if rows is not None else learner.load_posts()
    out = []
    for c in d["changes"]:
        if c.get("status") != "evaluating":
            continue
        status, why = evaluate(c, exps, rows, today)
        if not status:
            continue
        c.update(status=status, decided_on=today, result=why)
        set_flag(c["flag"], status == "kept", flags_path)
        verb = {"kept": "KEPT (flag stays on)", "reverted": "REVERTED (flag turned off: it made things worse)",
                "not adopted": "NOT ADOPTED (flag turned off: no clear gain)"}[status]
        out.append(f"{c['id']} {c['title']}: {verb}. {why}")
    save(d, path)
    return out


# ---------------------------------------------------------------- next change
def priority(b):
    return round(b.get("impact", 1) * b.get("confidence", 0.3) / max(1, b.get("effort", 1)), 3)


def slots(exps):
    used = {}
    for e in experiments.running(exps):
        f = (e.get("scope") or {}).get("format", "all")
        used[f] = used.get(f, 0) + 1
    return used


def rank(d=None, exps=None):
    """Backlog ranked by priority, each with a `blocked` reason or None."""
    d = d or load()
    exps = exps or experiments.load()
    used = slots(exps)
    out = []
    for b in d["backlog"]:
        f = b.get("scope_format", "reel")
        blocked = None
        if used.get(f, 0) >= MAX_CONCURRENT.get(f, 2):
            blocked = f"{f} experiment slots full ({used[f]} running)"
        if b.get("needs_approval"):
            blocked = f"waiting for owner approval {b['needs_approval']}"
        out.append({**b, "priority": priority(b), "blocked": blocked})
    return sorted(out, key=lambda b: (b["blocked"] is not None, -b["priority"]))


def write_brief(today=None, d=None, exps=None, path=None):
    today = today or datetime.date.today().isoformat()
    ranked = rank(d, exps)
    lines = [f"# Next self-change (written {today} by the weekly improver)", ""]
    pick = next((b for b in ranked if not b["blocked"]), None)
    if pick:
        lines += [f"**Pick: {pick['id']} {pick['title']}** (priority {pick['priority']}: impact {pick['impact']} x "
                  f"confidence {pick['confidence']} / effort {pick['effort']})", "",
                  f"- Flag: `{pick['flag']}` (add to config/flags.json; true, with its experiment queued)",
                  f"- Experiment: {pick.get('experiment', 'new id')} (data/experiments.json: arms, control, metric, "
                  "guard, stopping rule, `flag`, `assign`)",
                  f"- Spec: {pick['spec']}"]
        if pick.get("needs_check"):
            lines.append(f"- Check first: {pick['needs_check']}")
        lines += ["- Definition of done: tests; the sandbox dry run passes; a data/changes.json entry with a rollback "
                  "note (move it out of the backlog, status evaluating); a journal entry saying why this change; "
                  "nothing on the never-change list touched (compliance guard).", ""]
    else:
        lines += ["**No pick this week:** every backlog item is blocked. Ship a quality or infrastructure fix "
                  "instead (before_after evaluation), or extend the backlog from the trend scan.", ""]
    lines += ["## Ranked backlog", ""]
    lines += [f"- {b['id']} {b['title']}: priority {b['priority']}" + (f" (blocked: {b['blocked']})" if b["blocked"] else "")
              for b in ranked] or ["- (empty: add candidates from the trend scan)"]
    text = "\n".join(lines) + "\n"
    Path(path or BRIEF).write_text(text, encoding="utf-8")
    return pick, text


def journal(lines, today=None, path=None):
    if not lines:
        return
    today = today or datetime.date.today().isoformat()
    with open(path or JOURNAL, "a", encoding="utf-8") as f:
        f.write(f"\n## {today}: self-change decisions (automatic)\n\n" + "\n".join(f"- {x}" for x in lines) + "\n")


def run(today=None):
    today = today or datetime.date.today().isoformat()
    decisions = sync(today)
    pick, _ = write_brief(today)
    notes = decisions + [f"next self-change: {pick['id']} {pick['title']}" if pick else "next self-change: none unblocked"]
    journal(notes, today)
    return notes
