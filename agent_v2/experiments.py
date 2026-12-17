"""Experiment registry, assignment and judging (free: no API calls).

data/experiments.json:
  {"experiments": [ {id, variable, hypothesis, start, arms, control, metric, guard_metric, scope, assignment,
                     stopping_rule, max_days, max_posts_per_arm, status, result, decided_on} ... ],
   "defaults": {variable: arm}          # what is used when no experiment runs on that variable
   "theme_test": {...}}                 # visual theme champion/challenger (paused while reach tests run)

status: queued -> running -> finished (winner / loser / inconclusive). judge() applies the learner's decision rule
(agent_v2/learner.py): a challenger that loses, or does not clearly win before its budget runs out, leaves the
control as default. That is the automatic rollback for every self-change tested this way.
"""
import datetime
import hashlib
import json
from pathlib import Path

from . import learner, themes
from .flags import flag

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "experiments.json"
CHALLENGER_SHARE = 4      # theme test: one post in four (only while flag theme_test is on)
MAX_CONCURRENT = {"reel": 4, "carousel": 2}   # running experiments per format; more waits in the queue
MAX_PER_SLICE = 2   # at most two experiments at once on the same audience slice (e.g. "anjali")

BASE_DEFAULTS = {"reel_opening": "slide_zoom", "reel_slot": "morning", "lang_tanglish_share": 0.34}


def load(path=None):
    path = Path(path) if path else STATE
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("experiments", [])
    d.setdefault("defaults", dict(BASE_DEFAULTS))
    return d


def save(d, path=None):
    path = Path(path) if path else STATE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def running(d, variable=None):
    return [e for e in d["experiments"] if e.get("status") == "running" and (variable is None or e["variable"] == variable)]


def _slot_key(e):
    sc = e.get("scope") or {}
    return sc.get("format", "all"), sc.get("slice")


def gate_reasons(e, d=None):
    """Why a queued experiment may not start yet (empty = may start). Covers the feature flag, measurement
    blockers, experiments it must wait for, and, for template experiments, the owner's compliance review and
    the pending SEBI advertisement-code review: no experiment publishes a template still pending review."""
    reasons = []
    if e.get("flag") and not flag(e["flag"], False):
        reasons.append(f"flag {e['flag']} is off")
    reasons += [f"blocked: {b}" for b in e.get("blocked_by") or []]
    status = {x["id"]: x.get("status") for x in (d or {}).get("experiments", [])}
    reasons += [f"waits for {dep}" for dep in e.get("after") or [] if status.get(dep) != "finished"]
    if e.get("templates"):
        from . import anjali, anjali_gate
        if anjali_gate.regulation_status() != "resolved":
            reasons.append("SEBI advertisement-code review pending")
        for name in e["templates"]:
            path = ROOT / "templates" / f"{name}.yaml"
            tpl = anjali.load_template(path) if path.exists() else {}
            if (tpl.get("compliance") or {}).get("status") != "approved":
                reasons.append(f"template {name} pending compliance review")
            if tpl.get("flag") and not flag(tpl["flag"], False):
                reasons.append(f"template flag {tpl['flag']} is off")
    return reasons


def start_queued(d, today):
    """Start queued experiments whose start date has come, if their variable is free, their format has a slot,
    their audience slice has fewer than MAX_PER_SLICE running, and gate_reasons() is empty."""
    for e in d["experiments"]:
        fmt, slc = _slot_key(e)
        busy = sum(1 for r in running(d) if (r.get("scope") or {}).get("format", "all") == fmt
                   and (r.get("scope") or {}).get("slice") == slc)
        if busy >= MAX_CONCURRENT.get(fmt, 2):
            continue
        if slc and sum(1 for r in running(d) if (r.get("scope") or {}).get("slice") == slc) >= MAX_PER_SLICE:
            continue
        if e.get("status") == "queued" and gate_reasons(e, d):
            continue
        if e.get("status") == "queued" and e.get("start", "9999") <= today and not running(d, e["variable"]):
            e["status"] = "running"
            e["started_on"] = today
    return d


def default(d, variable):
    return d.get("defaults", {}).get(variable, BASE_DEFAULTS.get(variable))


# ---------------------------------------------------------------- assignment
def counts(rows, variable, within=None):
    """Posts per arm so far (optionally only rows whose `within` (key, value) matches)."""
    c = {}
    for r in rows:
        if within and learner.arm_of(r, within[0]) != within[1]:
            continue
        a = learner.arm_of(r, variable)
        if a is not None:
            c[a] = c.get(a, 0) + 1
    return c


RENDER_VARIABLES = ("reel_opening", "reel_slot")   # decided when the day's post is rendered


def _order(e):
    try:
        return int(str(e["id"]).lstrip("E"))
    except ValueError:
        return 10 ** 6


def assign_render(d, post, rows, published_meta=()):
    """Render-time variants for today's post. Returns {variable: arm, "experiment": [ids]}.

    Every running experiment with assignment at render time (E1 reel_opening, E9 reel_slot, later self-changes)
    picks its least-used arm among earlier posts in the same cell: same language, and same arms of the
    experiments assigned before it (by id). Together with the planner's language pairs this gives a balanced
    factorial design, so no two tests are confounded. An experiment whose feature flag is off is skipped and its
    variable falls back to the control.
    """
    out, ran = {}, []
    lang = post.get("lang", "en")
    for e in sorted(running(d), key=_order):
        var = e["variable"]
        if var not in RENDER_VARIABLES and e.get("assign") != "render":
            continue
        if e.get("flag") and not flag(e["flag"], False):
            continue
        since = e.get("started_on") or e.get("start")
        c = {a: 0 for a in e["arms"]}
        for m in published_meta:
            if m.get("date", "") < since or m.get("lang", "en") != lang:
                continue
            mv = m.get("variants") or {}
            if any(mv.get(k) != v for k, v in out.items()):
                continue
            a = mv.get(var)
            if a in c:
                c[a] += 1
        out[var] = min(e["arms"], key=lambda a: (c[a], e["arms"].index(a)))
        ran.append(e["id"])
    for var in RENDER_VARIABLES:
        out.setdefault(var, default(d, var))
    for e in d["experiments"]:   # a behaviour whose flag is off always gets the control arm
        if e.get("flag") and e["variable"] in out and not flag(e["flag"], False):
            out[e["variable"]] = e["control"]
    out["experiment"] = ran
    return out


def lang_plan(d, n_chennai, rng_phase=0):
    """Languages for the next n Chennai posts. While the language experiment runs: alternate en/tanglish in pairs
    (balanced, and balanced against the day-parity of other tests). Otherwise use the default Tanglish share."""
    exp = running(d, "lang")
    if exp:
        arms = exp[0]["arms"]
        return [arms[((i + rng_phase) // 2) % 2] for i in range(n_chennai)]
    share = float(default(d, "lang_tanglish_share") or 0)
    k = round(share * n_chennai)
    return ["tanglish" if (i * k) // max(1, n_chennai) != ((i + 1) * k) // max(1, n_chennai) else "en"
            for i in range(n_chennai)]


# ---------------------------------------------------------------- judging
def experiment_rows(e, rows):
    since = e.get("started_on") or e.get("start")
    scope = e.get("scope", {})
    out = []
    for r in rows:
        if r.get("date", "") < since:
            continue
        if scope.get("format") and r.get("format") != scope["format"]:
            continue
        if scope.get("segment") and r.get("segment") != scope["segment"]:
            continue
        if scope.get("slice") != r.get("slice"):   # template-series posts never leak into other experiments
            continue
        out.append(r)
    return out


def judge_one(e, rows, today):
    rs = experiment_rows(e, rows)
    c = learner.compare(rs, e["variable"], e["metric"], baseline=e["control"])
    e["latest"] = {"on": today, "arms": c["arms"]}
    challengers = [a for a in e["arms"] if a != e["control"]]
    verdicts = {a: c["arms"].get(a, {}).get("verdict", "not enough evidence") for a in challengers}
    guard_ok = True
    if e.get("guard_metric"):
        g = learner.compare(rs, e["variable"], e["guard_metric"], baseline=e["control"])
        e["latest"]["guard"] = g["arms"]
        guard_ok = all(g["arms"].get(a, {}).get("verdict") != "loser" for a in challengers)
    days = (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(e.get("started_on") or e["start"])).days
    most = max([s["posts"] for s in c["arms"].values()] or [0])
    winner = next((a for a, v in verdicts.items() if v == "winner"), None)
    if winner and guard_ok:
        return "finished", f"{winner} beats {e['control']} (P={c['arms'][winner]['p_beats_baseline']:.0%})", winner
    if verdicts and all(v == "loser" for v in verdicts.values()):
        best = c["arms"].get(challengers[0], {})
        return "finished", f"{e['control']} kept: challenger lost (P={best.get('p_beats_baseline', 0):.0%})", e["control"]
    if days >= e.get("max_days", 28) or most >= e.get("max_posts_per_arm", 14):
        return "finished", f"inconclusive after {days} days; {e['control']} kept", e["control"]
    return "running", None, None


def judge(path=None, rows=None, today=None):
    """Judge every running experiment, start queued ones. Returns human-readable decisions."""
    today = today or datetime.date.today().isoformat()
    d = load(path)
    rows = rows if rows is not None else learner.load_posts(slice_="*")
    decisions = []
    for e in running(d):
        status, result, keep = judge_one(e, rows, today)
        if status == "finished":
            e.update(status="finished", result=result, decided_on=today, kept=keep)
            if e["variable"] == "lang":
                d["defaults"]["lang_tanglish_share"] = 0.67 if keep == "tanglish" else 0.34
            else:
                d["defaults"][e["variable"]] = keep
            decisions.append(f"{e['id']} FINISHED: {result}")
        else:
            arms = ", ".join(f"{a}: {s['estimate']} ({s['verdict']})" for a, s in e["latest"]["arms"].items())
            decisions.append(f"{e['id']} running ({e['variable']} on {e['metric']}): {arms or 'no data yet'}")
    start_queued(d, today)
    d["theme_test"] = judge_themes()
    decisions += d["theme_test"].get("decisions", [])
    save(d, path)
    return decisions


# ---------------------------------------------------------------- visual theme test
def _by_status(status):
    return [t for t in themes.load_all().values() if t.get("status") == status]


def champion():
    c = _by_status("champion")
    return c[0]["name"] if c else "midnight_gold"


def choose_theme(date_str):
    """Champion theme, except one post in CHALLENGER_SHARE while the theme test flag is on."""
    ch = _by_status("challenger")
    if ch and flag("theme_test", False) and int(hashlib.sha256(date_str.encode()).hexdigest(), 16) % CHALLENGER_SHARE == 0:
        return ch[0]["name"]
    return champion()


def _set_status(name, status):
    f = themes.THEME_DIR / f"{name}.json"
    t = json.loads(f.read_text(encoding="utf-8"))
    t["status"] = status
    f.write_text(json.dumps(t, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def judge_themes(rows=None):
    rows = rows if rows is not None else learner.load_posts()
    champ = champion()
    c = learner.compare(rows, "theme", "reach", baseline=champ)
    decisions = []
    for t in _by_status("challenger"):
        v = c["arms"].get(t["name"], {}).get("verdict", "not enough evidence")
        if v == "winner":
            _set_status(champ, "retired"); _set_status(t["name"], "champion")
            decisions.append(f"theme {t['name']} PROMOTED over {champ}")
        elif v == "loser":
            _set_status(t["name"], "retired")
            decisions.append(f"theme {t['name']} RETIRED")
        else:
            paused = "" if flag("theme_test", False) else " (test paused while reach experiments run)"
            decisions.append(f"theme {t['name']}: {v}{paused}")
    return {"champion": champion(), "arms": c["arms"], "decisions": decisions}


def theme_table():   # kept for the improver prompt
    c = learner.compare(learner.load_posts(), "theme", "reach", baseline=champion())
    return {k: {"n": v["posts"], "reach_estimate": v["estimate"], "verdict": v["verdict"]} for k, v in c["arms"].items()}
