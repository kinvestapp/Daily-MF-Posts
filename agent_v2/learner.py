"""Honest learning: Bayesian estimates with uncertainty, and a decision rule that tiny samples cannot fool.

Replaces "score per 1,000 reached" means. Models (all conjugate, no heavy dependencies):
  reach per post       normal model on log(1 + reach), unknown variance, weak prior centred on the pooled mean
                       (one viral outlier cannot dominate; few posts give wide intervals)
  watch time (Reels)   same model on log(avg watch seconds)
  rates (saves, shares, follows, profile visits per account reached)   Beta-Binomial, prior Beta(0.5, 0.5)

Decision rule (docs/v3-plan.md), for an arm against the baseline arm:
  winner   P(arm beats baseline) >= P_WIN, and EACH arm has >= MIN_REACH total reach and >= MIN_POSTS posts
  loser    P(arm beats baseline) <= 1 - P_WIN, same evidence rule
  otherwise "not enough evidence" (or "inconclusive" once the experiment's budget of days/posts is spent)
Nothing is exploited before it is a winner.
"""
import json
import math
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
METRICS = ROOT / "data" / "metrics.jsonl"

P_WIN = 0.90
MIN_REACH = 300
MIN_POSTS = 5
DRAWS = 20000
WINDOW_PREF = {"72h": 3, "7d": 2, "24h": 1}   # 72h is mature and comparable; 7d next; 24h only if nothing else

RATE_METRICS = {"saves": "saved", "shares": "shares", "follows": "follows", "profile_visits": "profile_visits",
                "likes": "likes"}


# ---------------------------------------------------------------- data
def load_posts(path=None, platform="instagram", fmt=None, include_backfill=False, slice_=None):
    """One row per media item (its most mature snapshot). Rows without reach are skipped.

    slice_: None = the daily pipeline's posts only (rows with no slice, so Anjali Reels do not skew hook, theme
    and timing stats); "*" = every row (experiment judging, which matches slices itself); else that slice."""
    path = Path(path) if path else METRICS
    best = {}
    if not path.exists():
        return []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("platform", "instagram") != platform:
            continue
        if fmt and r.get("format") != fmt:
            continue
        if r.get("backfill") and not include_backfill:
            continue
        if slice_ != "*" and r.get("slice") != slice_:
            continue
        cur = best.get(r["media_id"])
        if cur is None or WINDOW_PREF.get(r["window"], 0) > WINDOW_PREF.get(cur["window"], 0):
            best[r["media_id"]] = r
    out = []
    for r in best.values():
        m = r.get("metrics") or {}
        reach = m.get("reach") if platform == "instagram" else m.get("fb_reach")
        if reach is None:
            continue
        out.append({**r, "reach": reach, "m": m})
    return sorted(out, key=lambda r: (r["date"], r.get("format", "")))


def arm_of(row, variable):
    if variable == "format":
        return row.get("format")
    if variable in ("lang", "hook", "series", "theme", "segment"):
        return row.get(variable) or ("midnight_gold" if variable == "theme" else None)
    if variable == "slot":
        ts = row.get("scheduled_for") or row.get("published_at")
        if not ts:
            return None
        from .flags import IST, parse_ts
        return f"{parse_ts(ts).astimezone(IST).hour:02d}h"
    return (row.get("variants") or {}).get(variable)


# ---------------------------------------------------------------- models
def _student_t(rng, df):
    return rng.gauss(0, 1) / math.sqrt(rng.gammavariate(df / 2, 2 / df))


def lognormal_posterior(values, prior_mean, prior_n=1.0, prior_df=2.0, prior_sd=1.0):
    """Normal-inverse-gamma posterior for the mean of log(values). Returns (mu_n, scale, df)."""
    xs = [math.log1p(max(0.0, v)) for v in values]
    n = len(xs)
    xbar = sum(xs) / n if n else prior_mean
    ss = sum((x - xbar) ** 2 for x in xs)
    kn = prior_n + n
    mun = (prior_n * prior_mean + n * xbar) / kn
    dfn = prior_df + n
    s2n = (prior_df * prior_sd ** 2 + ss + prior_n * n / kn * (xbar - prior_mean) ** 2) / dfn
    return mun, math.sqrt(s2n / kn), dfn


def sample_log_mean(post, rng, k):
    mu, scale, df = post
    return [mu + scale * _student_t(rng, df) for _ in range(k)]


def sample_rate(successes, trials, rng, k, a=0.5, b=0.5):
    return [rng.betavariate(a + successes, b + max(0, trials - successes)) for _ in range(k)]


def _quantiles(xs, qs=(0.05, 0.5, 0.95)):
    s = sorted(xs)
    return [s[min(len(s) - 1, int(q * len(s)))] for q in qs]


# ---------------------------------------------------------------- comparisons
def compare(rows, variable, metric="reach", baseline=None, seed=7, draws=DRAWS):
    """Posterior summary for every arm of `variable` on `metric`.

    metric: "reach", "reach_non_followers", "watch_time", "hold_3s" (Beta-Binomial on views held past 3 s),
    or a key of RATE_METRICS (per account reached).
    Returns {"variable", "metric", "baseline", "arms": {arm: {...}}, "best": arm or None}.
    """
    rng = random.Random(seed)
    groups = {}
    for r in rows:
        a = arm_of(r, variable)
        if a is None:
            continue
        groups.setdefault(a, []).append(r)
    if not groups:
        return {"variable": variable, "metric": metric, "baseline": baseline, "arms": {}, "best": None}
    if baseline not in groups:
        baseline = max(groups, key=lambda a: len(groups[a]))   # the most-used arm is the status quo

    def values(rs):
        if metric == "watch_time":
            return [r["m"].get("ig_reels_avg_watch_time", 0) / 1000 for r in rs if r["m"].get("ig_reels_avg_watch_time") is not None]
        if metric == "reach_non_followers":
            return [r["m"]["reach_non_followers"] for r in rs if r["m"].get("reach_non_followers") is not None]
        return [r["reach"] for r in rs]

    samples, arms = {}, {}
    if metric == "hold_3s":   # share of Reel views that did not skip in the first 3 s (1 - reels_skip_rate)
        for a, rs in groups.items():
            rs = [r for r in rs if r["m"].get("reels_skip_rate") is not None and r["m"].get("views")]
            if not rs:
                continue
            trials = sum(int(r["m"]["views"]) for r in rs)
            succ = sum(round(int(r["m"]["views"]) * (100 - float(r["m"]["reels_skip_rate"])) / 100) for r in rs)
            samples[a] = sample_rate(succ, trials, rng, draws)
            lo, med, hi = _quantiles(samples[a])
            arms[a] = {"posts": len(rs), "total_reach": sum(r["reach"] for r in rs), "events": succ,
                       "estimate": round(med * 100, 1), "ci90": [round(lo * 100, 1), round(hi * 100, 1)],
                       "unit": "% of views held past 3 s"}
    elif metric in RATE_METRICS:
        key = RATE_METRICS[metric]
        for a, rs in groups.items():
            succ = sum(r["m"].get(key) or 0 for r in rs)
            trials = sum(r["reach"] for r in rs)
            samples[a] = sample_rate(succ, trials, rng, draws)
            lo, med, hi = _quantiles(samples[a])
            arms[a] = {"posts": len(rs), "total_reach": trials, "events": succ,
                       "estimate": round(med * 1000, 2), "ci90": [round(lo * 1000, 2), round(hi * 1000, 2)],
                       "unit": f"{metric} per 1,000 reached"}
    else:
        pooled = [v for rs in groups.values() for v in values(rs)]
        if not pooled:
            return {"variable": variable, "metric": metric, "baseline": baseline, "arms": {}, "best": None}
        prior_mean = sum(math.log1p(v) for v in pooled) / len(pooled)
        for a, rs in groups.items():
            vs = values(rs)
            if not vs:
                continue
            post = lognormal_posterior(vs, prior_mean)
            samples[a] = sample_log_mean(post, rng, draws)
            lo, med, hi = (math.expm1(x) for x in _quantiles(samples[a]))
            arms[a] = {"posts": len(vs), "total_reach": sum(r["reach"] for r in rs),
                       "observed_mean": round(sum(vs) / len(vs), 2),
                       "estimate": round(med, 2), "ci90": [round(lo, 2), round(hi, 2)],
                       "unit": "seconds (typical Reel)" if metric == "watch_time" else "accounts per post (typical)"}
    if not samples:
        return {"variable": variable, "metric": metric, "baseline": baseline, "arms": {}, "best": None}
    names = list(samples)
    wins = {a: 0 for a in names}
    for i in range(draws):
        top = max(names, key=lambda a: samples[a][i])
        wins[top] += 1
    for a in names:
        arms[a]["p_best"] = round(wins[a] / draws, 3)
        if baseline in samples and a != baseline:
            arms[a]["p_beats_baseline"] = round(sum(x > y for x, y in zip(samples[a], samples[baseline])) / draws, 3)
        arms[a]["verdict"] = verdict(arms[a], arms.get(baseline), a == baseline)
    best = next((a for a in names if arms[a]["verdict"] == "winner"), None)
    return {"variable": variable, "metric": metric, "baseline": baseline, "arms": arms, "best": best}


def enough(arm):
    return arm is not None and arm["total_reach"] >= MIN_REACH and arm["posts"] >= MIN_POSTS


def verdict(arm, base, is_baseline):
    if is_baseline:
        return "baseline"
    if not (enough(arm) and enough(base)):
        return "not enough evidence"
    p = arm.get("p_beats_baseline", 0.5)
    if p >= P_WIN:
        return "winner"
    if p <= 1 - P_WIN:
        return "loser"
    return "no clear difference yet"


def thompson_pick(rows, variable, candidates, metric="reach", rng=None, prior_weights=None):
    """Pick one arm by Thompson sampling on the reach posterior. Unseen arms draw from the pooled prior,
    widened, so they keep getting explored; prior_weights (e.g. HOOK_PRIOR) only break ties among unseen arms."""
    rng = rng or random.Random()
    groups = {}
    for r in rows:
        a = arm_of(r, variable)
        if a in candidates:
            groups.setdefault(a, []).append(r["reach"] if metric == "reach" else r["m"].get(metric, 0))
    pooled = [v for vs in groups.values() for v in vs]
    prior_mean = sum(math.log1p(v) for v in pooled) / len(pooled) if pooled else 1.0
    best, best_draw = None, -1e9
    for a in candidates:
        if groups.get(a):
            post = lognormal_posterior(groups[a], prior_mean)
        else:
            post = (prior_mean, 1.0, 2.0)
        draw = sample_log_mean(post, rng, 1)[0]
        if not groups.get(a) and prior_weights:
            draw += 0.01 * math.log(prior_weights.get(a, 1))
        if draw > best_draw:
            best, best_draw = a, draw
    return best


# ---------------------------------------------------------------- reporting
def fmt_comparison(c, show_unit=True):
    if not c["arms"]:
        return ["- no data yet"]
    lines = []
    order = sorted(c["arms"].items(), key=lambda kv: -kv[1]["estimate"])
    for a, s in order:
        pb = f", P(beats {c['baseline']}) {s['p_beats_baseline']:.0%}" if "p_beats_baseline" in s else ""
        lines.append(f"- **{a}**: {s['estimate']} (90% CI {s['ci90'][0]} to {s['ci90'][1]}) over {s['posts']} post(s), "
                     f"{s['total_reach']} reached{pb}. Verdict: {s['verdict']}")
    if show_unit:
        lines.append(f"  _unit: {next(iter(c['arms'].values()))['unit']}; winner needs P >= {P_WIN:.0%} and "
                     f">= {MIN_REACH} reach and >= {MIN_POSTS} posts per arm_")
    return lines


def summary_tables(rows=None):
    rows = rows if rows is not None else load_posts()
    reels = [r for r in rows if r.get("format") == "reel"]
    out = {
        "format (reach)": compare(rows, "format", "reach"),
        "Reel language (reach)": compare(reels, "lang", "reach", baseline="en"),
        "Reel opening (watch time)": compare(reels, "reel_opening", "watch_time", baseline="slide_zoom"),
        "Reel opening (reach)": compare(reels, "reel_opening", "reach", baseline="slide_zoom"),
        "hook (reach)": compare(rows, "hook", "reach"),
        "series (reach)": compare(rows, "series", "reach"),
        "theme (reach)": compare(rows, "theme", "reach", baseline="midnight_gold"),
        "posting slot (reach)": compare(rows, "slot", "reach"),
        "format (saves per 1,000)": compare(rows, "format", "saves"),
    }
    return out
