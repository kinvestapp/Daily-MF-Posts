"""Strategist: decides WHAT to write next, in plain code (no API calls).

v3: uses agent_v2.learner (Bayesian, with uncertainty) instead of per-1,000-reach means. Nothing is exploited
until it clears the decision rule; the language mix follows the running experiment. Audience mix follows SEGMENTS.
load_scores/table are kept only for older callers and reports.
"""
import glob
import json
import random
from pathlib import Path

from .hooks import HOOK_PRIOR, HOOKS, SEGMENTS, TOPICS

ROOT = Path(__file__).resolve().parent.parent
METRICS = ROOT / "data" / "metrics.jsonl"


def load_scores():
    """Latest snapshot per carousel post: {media_id: row}, preferring 72h > 24h > 7d."""
    pref = {"72h": 3, "7d": 2, "24h": 1}
    best = {}
    if METRICS.exists():
        for line in METRICS.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("format") != "carousel" or r.get("score_per_1k_reach") is None:
                continue
            cur = best.get(r["media_id"])
            if cur is None or pref.get(r["window"], 0) > pref.get(cur["window"], 0):
                best[r["media_id"]] = r
    return best


def table(rows, key):
    agg = {}
    for r in rows.values():
        k = r.get(key)
        if k:
            agg.setdefault(k, []).append(r["score_per_1k_reach"])
    return {k: {"n": len(v), "mean": round(sum(v) / len(v), 2)} for k, v in agg.items()}


def segment_quota(n):
    """Largest-remainder split of n posts across audience segments by weight."""
    total = sum(s["weight"] for s in SEGMENTS.values())
    raw = {k: n * s["weight"] / total for k, s in SEGMENTS.items()}
    quota = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - quota[k], reverse=True)[: n - sum(quota.values())]:
        quota[k] += 1
    return quota


def nri_recent(days=30):
    """Owner rule: at most one NRI post a month. True if one was published in the last `days` or is still queued."""
    import datetime
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    for f in glob.glob(str(ROOT / "public" / "posts_v2" / "*.json")):
        if Path(f).stem >= cutoff:
            try:
                if json.load(open(f, encoding="utf-8")).get("segment") == "nri":
                    return True
            except (OSError, json.JSONDecodeError):
                pass
    used = set()
    for f in glob.glob(str(ROOT / "public" / "posts_v2" / "*.json")):
        try:
            used.add(json.load(open(f, encoding="utf-8")).get("queue_id"))
        except (OSError, json.JSONDecodeError):
            pass
    for f in glob.glob(str(ROOT / "content_queue" / "*.json")):
        if Path(f).stem not in used:
            try:
                if json.load(open(f, encoding="utf-8")).get("segment") == "nri":
                    return True
            except (OSError, json.JSONDecodeError):
                pass
    return False


def plan(n, recent_hooks, recent_topics, rng=None):
    """Return (assignments, hook_comparison). assignments = [{hook, segment, topic, mode, lang}].

    Honest version (v3): hooks are only exploited once the learner calls one a winner (P >= 90% of beating the
    most-used hook, with >= 300 reach and >= 5 posts behind each). Until then hooks rotate evenly, least-used
    first, weighted by the owner's priors. Languages for Chennai posts come from the running language experiment
    (balanced) or, once it is decided, from its result.
    """
    from . import experiments, learner
    rng = rng or random.Random()
    rows = learner.load_posts()
    hcmp = learner.compare(rows, "hook", "reach")
    winners = [h for h, s in hcmp["arms"].items() if s["verdict"] == "winner" and h in HOOKS]
    quota = segment_quota(n)
    if quota.get("nri", 0) and nri_recent():
        quota["chennai_tn"] += quota.pop("nri")
    elif quota.get("nri", 0) > 1:
        quota["chennai_tn"] += quota["nri"] - 1
        quota["nri"] = 1
    slots = [seg for seg, q in quota.items() for _ in range(q)]
    rng.shuffle(slots)
    langs = iter(experiments.lang_plan(experiments.load(), sum(1 for s in slots if s == "chennai_tn"), rng.randrange(2)))

    seen_count = {h: hcmp["arms"].get(h, {}).get("posts", 0) for h in HOOKS}
    used_hooks, used_topics, out = list(recent_hooks), set(recent_topics), []
    for seg in slots:
        if winners and rng.random() < 0.5:
            pool = [h for h in winners if h not in used_hooks[-2:]] or winners
            hook, mode = rng.choice(pool), "winner"
        else:
            fresh = [h for h in HOOKS if h not in used_hooks[-3:]] or list(HOOKS)
            least = min(seen_count[h] for h in fresh)
            pool = [h for h in fresh if seen_count[h] <= least + 1]
            hook, mode = rng.choices(pool, weights=[HOOK_PRIOR.get(x, 1) for x in pool])[0], "rotate"
        seen_count[hook] += 1
        topics = [t for t, s in TOPICS if s == seg and t not in used_topics] or [t for t, s in TOPICS if s == seg]
        topic = rng.choice(topics)
        used_hooks.append(hook)
        used_topics.add(topic)
        lang = next(langs) if seg == "chennai_tn" else "en"
        out.append({"hook": hook, "segment": seg, "topic": topic, "mode": mode, "lang": lang})
    return out, hcmp


def history():
    """Hooks and topics already used or queued (oldest first by filename)."""
    hooks, topics = [], []
    for f in sorted(glob.glob(str(ROOT / "public" / "posts_v2" / "*.json"))) + sorted(glob.glob(str(ROOT / "content_queue" / "*.json"))):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if d.get("hook"):
            hooks.append(d["hook"])
        if d.get("topic"):
            topics.append(d["topic"])
    return hooks, topics
