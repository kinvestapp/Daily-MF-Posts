"""Collect performance of published posts (Instagram carousel + Reel, Facebook post) and account-level reach.

Per post: snapshots at 24h, 72h and 7d after publishing, one row per platform item, appended to data/metrics.jsonl.
A snapshot taken much later than its window (first-time Facebook backfill, or a late run) carries
`backfill: true` and the real `age_hours`, so the learner can weigh or skip it.

Per day: data/account_metrics.jsonl gets one Instagram row and one Facebook Page row per IST day, with reach split
into followers / non-followers wherever the API allows it.

Nothing fails silently: every API error goes through agent_v2.alerts. Metrics Meta rejects as unsupported are
remembered in data/meta_capabilities.json and re-probed every CAPABILITY_RETRY_DAYS instead of every run.
"""
import datetime
import glob
import json
import os
from pathlib import Path

from . import meta as graph
from .alerts import Alerts
from .flags import IST, parse_ts

ROOT = Path(__file__).resolve().parent.parent
POSTS = ROOT / "public" / "posts_v2"
ANJALI_POSTS = ROOT / "public" / "anjali"   # Anjali Reels (agent_v2.anjali_reel)
METRICS = ROOT / "data" / "metrics.jsonl"
ACCOUNT = ROOT / "data" / "account_metrics.jsonl"
CAPS = ROOT / "data" / "meta_capabilities.json"
WINDOWS = {"24h": 24, "72h": 72, "7d": 168}
BACKFILL_SLACK_H = 36          # a snapshot more than this late is marked backfill
ACCOUNT_LOOKBACK_DAYS = 28
CAPABILITY_RETRY_DAYS = 30

IG_METRICS = ["reach", "views", "saved", "shares", "likes", "comments", "total_interactions", "follows", "profile_visits"]
REEL_EXTRA = ["ig_reels_avg_watch_time", "ig_reels_video_view_total_time", "reels_skip_rate"]
# Logical Facebook post metric -> Graph metric names to try in order (Meta has renamed several of these).
FB_POST_METRICS = {
    "fb_reach": ["post_total_media_view_unique", "post_impressions_unique"],
    "fb_views": ["post_media_view", "post_impressions"],
    "fb_reach_organic": ["post_impressions_organic_unique"],
    "fb_reach_paid": ["post_impressions_paid_unique"],
    "fb_reach_followers": ["post_impressions_fan_unique"],
    "fb_clicks": ["post_clicks"],
}
IG_ACCOUNT_TOTALS = ["profile_views", "website_clicks", "profile_links_taps", "accounts_engaged", "total_interactions"]
FB_PAGE_METRICS = {
    "fb_page_reach": ["page_total_media_view_unique", "page_impressions_unique"],
    "fb_page_follows": ["page_daily_follows_unique", "page_fan_adds_unique"],
    "fb_page_views": ["page_views_total"],
}
# What the old planner maximised (kept for continuity; the learner in Phase 1 replaces it).
SCORE_WEIGHTS = {"saved": 5, "shares": 4, "follows": 8, "comments": 2, "likes": 1}


def score(metrics):
    raw = sum((metrics.get(k) or 0) * w for k, w in SCORE_WEIGHTS.items())
    reach = metrics.get("reach") or 0
    return {"score": raw, "score_per_1k_reach": round(raw * 1000 / reach, 2) if reach else None}


# ---------------------------------------------------------------- capabilities
class Capabilities:
    """Remembers which metric/breakdown Meta rejected as unsupported, per scope, with the date."""

    def __init__(self, path=None, today=None):
        self.path = Path(path) if path else CAPS
        self.today = today or datetime.date.today()
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}
        self.data.setdefault("unsupported", {})
        self.data.setdefault("supported", {})

    def usable(self, scope, metric):
        when = self.data["unsupported"].get(f"{scope}:{metric}")
        if not when:
            return True
        return (self.today - datetime.date.fromisoformat(when)).days >= CAPABILITY_RETRY_DAYS

    def mark(self, scope, metric, ok, reason=""):
        key = f"{scope}:{metric}"
        if ok:
            self.data["unsupported"].pop(key, None)
            self.data["supported"][key] = self.today.isoformat()
        else:
            self.data["unsupported"][key] = self.today.isoformat()
            self.data.setdefault("reasons", {})[key] = str(reason)[:200]

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _one_metric(path, token, scope, metric, caps, al, ctx, **params):
    """Fetch one insights metric. Returns the raw insights entry, or None (with the reason logged)."""
    if not caps.usable(scope, metric):
        return None
    try:
        data = graph.get(f"{path}/insights", token, metric=metric, **params)
    except graph.GraphError as e:
        if e.unsupported:
            caps.mark(scope, metric, False, e.message)
            al.error(f"unsupported:{scope}:{metric}", e, **ctx)   # alerts once, then skipped for 30 days
        else:
            al.error(f"{scope}:{metric}", e, **ctx)
        return None
    caps.mark(scope, metric, True)
    return (data.get("data") or [None])[0]


# ---------------------------------------------------------------- Instagram media
def ig_insights(media_id, token, kind, caps, al):
    out = {}
    scope = f"ig_{kind}"
    ctx = {"media_id": media_id, "kind": kind}
    wanted = [m for m in IG_METRICS + (REEL_EXTRA if kind == "reel" else []) if caps.usable(scope, m)]
    try:
        data = graph.get(f"{media_id}/insights", token, metric=",".join(wanted))
        for m in data.get("data", []):
            out[m["name"]] = graph.metric_value(m)
            caps.mark(scope, m["name"], True)
    except graph.GraphError as e:
        if not e.unsupported:   # permission / token / deleted media: say so, do not guess
            al.error(f"{scope}:insights", e, **ctx)
            return out
        for metric in wanted:   # one metric is unsupported: fetch the rest one by one, record the culprit
            m = _one_metric(media_id, token, scope, metric, caps, al, ctx)
            if m:
                out[m["name"]] = graph.metric_value(m)
    # Follower vs non-follower reach, where Meta offers the breakdown on media.
    if caps.usable(scope, "reach:follow_type"):
        try:
            data = graph.get(f"{media_id}/insights", token, metric="reach", breakdown="follow_type", metric_type="total_value")
            split = graph.breakdown((data.get("data") or [{}])[0])
            if split:
                out["reach_followers"] = split.get("FOLLOWER", 0)
                out["reach_non_followers"] = split.get("NON_FOLLOWER", 0)
            caps.mark(scope, "reach:follow_type", True)
        except graph.GraphError as e:
            if e.unsupported:
                caps.mark(scope, "reach:follow_type", False, e.message)
                al.error(f"unsupported:{scope}:reach:follow_type", e, **ctx)
            else:
                al.error(f"{scope}:reach:follow_type", e, **ctx)
    return out


# ---------------------------------------------------------------- Facebook post
def fb_stats(post_id, page_id, token, caps, al):
    """Reactions, comments, shares (fields) + reach-type insights for one Page post. Needs the Page token."""
    ctx = {"post_id": post_id}
    try:
        ptoken = graph.page_token(page_id, token)
    except graph.GraphError as e:
        al.error("fb:page_token", e, **ctx)
        return {}
    out = {}
    try:
        d = graph.get(post_id, ptoken, fields="reactions.summary(true).limit(0),comments.summary(true).limit(0),shares")
        out["fb_reactions"] = d.get("reactions", {}).get("summary", {}).get("total_count", 0)
        out["fb_comments"] = d.get("comments", {}).get("summary", {}).get("total_count", 0)
        out["fb_shares"] = d.get("shares", {}).get("count", 0)   # field is absent when nobody shared
    except graph.GraphError as e:
        al.error("fb:post_fields", e, **ctx)
    for name, candidates in FB_POST_METRICS.items():
        for metric in candidates:
            m = _one_metric(post_id, ptoken, "fb_post", metric, caps, al, ctx)
            if m is not None:
                out[name] = graph.metric_value(m)
                out.setdefault("fb_metric_source", {})[name] = metric
                break
    if out.get("fb_reach") is not None and out.get("fb_reach_followers") is not None:
        out["fb_reach_non_followers"] = max(0, out["fb_reach"] - out["fb_reach_followers"])
    return out


# ---------------------------------------------------------------- snapshots
def load_existing(path=None):
    path = Path(path) if path else METRICS
    seen = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                seen.add((d["media_id"], d["window"]))
    return seen


ITEMS = (("instagram", "carousel", "instagram_media_id", "instagram_published_at"),
         ("instagram", "reel", "instagram_reel_id", "reel_published_at"),
         ("facebook", "fb_post", "facebook_post_id", "facebook_published_at"))


def due_snapshots(now=None, posts_dir=None, metrics_path=None):
    """Yield (meta, window, media_id, kind, platform, published_at, age_h) for every elapsed, unlogged window."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    seen = load_existing(metrics_path)
    dirs = [posts_dir] if posts_dir else [POSTS, ANJALI_POSTS]
    files = sorted(f for dd in dirs for f in glob.glob(str(Path(dd) / "*.json")))
    for f in files:
        meta = json.load(open(f, encoding="utf-8"))
        pub = meta.get("published", {})
        for platform, kind, key, ts_key in ITEMS:
            media_id = pub.get(key)
            ts = pub.get(ts_key) or pub.get("published_at")
            if not media_id or not ts:
                continue
            age_h = (now - parse_ts(ts)).total_seconds() / 3600
            for window, hours in WINDOWS.items():
                if age_h >= hours and (media_id, window) not in seen:
                    yield meta, window, media_id, kind, platform, ts, age_h


def snapshot_row(meta, window, media_id, kind, platform, ts, age_h, metrics, now):
    pub = meta.get("published", {})
    sched, late = pub.get("scheduled_for"), pub.get("lateness_min")
    if kind == "reel" and pub.get("reel_scheduled_for"):   # the Reel can go out in its own (evening) slot
        sched, late = pub["reel_scheduled_for"], pub.get("reel_lateness_min")
    tagged = {k: meta[k] for k in ("slice", "template") if meta.get(k)}   # template-series posts (Anjali)
    return {
        **tagged,
        "date": meta["date"], "media_id": media_id, "window": window, "platform": platform, "format": kind,
        "hook": meta.get("hook"), "topic": meta.get("topic"), "segment": meta.get("segment"),
        "theme": meta.get("theme", "midnight_gold"), "lang": meta.get("lang", "en"), "series": meta.get("series"),
        "hook_score": meta.get("hook_score"), "variants": meta.get("variants") or {},
        "published_at": ts, "scheduled_for": sched, "lateness_min": late,
        "collected_at": now.isoformat().replace("+00:00", "Z"), "age_hours": round(age_h, 1),
        "backfill": age_h > WINDOWS[window] + BACKFILL_SLACK_H,
        "metrics": metrics, **(score(metrics) if platform == "instagram" else {}),
    }


# ---------------------------------------------------------------- account level (per IST day)
def _day_bounds(day):
    start = datetime.datetime.combine(day, datetime.time(0, 0), IST)
    return int(start.timestamp()), int((start + datetime.timedelta(days=1)).timestamp())


def logged_days(path=None):
    path = Path(path) if path else ACCOUNT
    seen = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                seen.add((d["platform"], d["day"]))
    return seen


def ig_account_day(ig_id, token, day, caps, al):
    since, until = _day_bounds(day)
    ctx = {"day": day.isoformat()}
    out = {}
    if caps.usable("ig_account", "reach:follow_type"):
        try:
            d = graph.get(f"{ig_id}/insights", token, metric="reach", period="day", metric_type="total_value",
                          breakdown="follow_type", since=since, until=until)
            entry = (d.get("data") or [{}])[0]
            split = graph.breakdown(entry)
            out["reach_followers"] = split.get("FOLLOWER", 0)
            out["reach_non_followers"] = split.get("NON_FOLLOWER", 0)
            out["reach"] = sum(split.values()) if split else graph.metric_value(entry)
            caps.mark("ig_account", "reach:follow_type", True)
        except graph.GraphError as e:
            if e.unsupported:
                caps.mark("ig_account", "reach:follow_type", False, e.message)
                al.error("unsupported:ig_account:reach:follow_type", e, **ctx)
            else:
                al.error("ig_account:reach", e, **ctx)
    for metric in IG_ACCOUNT_TOTALS:
        m = _one_metric(ig_id, token, "ig_account", metric, caps, al, ctx, period="day",
                        metric_type="total_value", since=since, until=until)
        if m:
            out[metric] = graph.metric_value(m)
    m = _one_metric(ig_id, token, "ig_account", "follower_count", caps, al, ctx, period="day", since=since, until=until)
    if m:
        out["follower_count_change"] = graph.metric_value(m)
    try:
        out["followers_total_now"] = graph.get(ig_id, token, fields="followers_count").get("followers_count")
    except graph.GraphError as e:
        al.error("ig_account:followers_count", e, **ctx)
    return out


def fb_page_day(page_id, token, day, caps, al):
    since, until = _day_bounds(day)
    ctx = {"day": day.isoformat()}
    try:
        ptoken = graph.page_token(page_id, token)
    except graph.GraphError as e:
        al.error("fb:page_token", e, **ctx)
        return {}
    out = {}
    for name, candidates in FB_PAGE_METRICS.items():
        for metric in candidates:
            m = _one_metric(page_id, ptoken, "fb_page", metric, caps, al, ctx, period="day", since=since, until=until)
            if m is not None:
                out[name] = graph.metric_value(m)
                out.setdefault("fb_metric_source", {})[name] = metric
                break
    return out


def collect_account(token, ig_id, page_id, caps, al, today=None, path=None):
    path = Path(path) if path else ACCOUNT
    today = today or datetime.datetime.now(IST).date()
    seen = logged_days(path)
    rows = []
    for back in range(ACCOUNT_LOOKBACK_DAYS, 0, -1):
        day = today - datetime.timedelta(days=back)
        for platform, ident, fn in (("instagram", ig_id, ig_account_day), ("facebook", page_id, fb_page_day)):
            if not ident or (platform, day.isoformat()) in seen:
                continue
            metrics = fn(ident, token, day, caps, al)
            if metrics:
                rows.append({"platform": platform, "day": day.isoformat(), "metrics": metrics,
                             "collected_at": datetime.datetime.now(datetime.timezone.utc).isoformat()})
    if rows:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return rows


def main():
    al = Alerts("insights")
    token = os.environ["META_ACCESS_TOKEN"]
    page_id = os.environ.get("META_PAGE_ID")
    ig_id = os.environ.get("META_IG_USER_ID")
    if not page_id:
        al.error("config:META_PAGE_ID", "META_PAGE_ID is not set; Facebook metrics cannot be collected")
    caps = Capabilities()
    now = datetime.datetime.now(datetime.timezone.utc)
    METRICS.parent.mkdir(parents=True, exist_ok=True)
    rows = 0
    try:
        with open(METRICS, "a", encoding="utf-8") as out:
            for meta, window, media_id, kind, platform, ts, age_h in list(due_snapshots(now)):
                if platform == "facebook":
                    if not page_id:
                        continue
                    metrics = fb_stats(media_id, page_id, token, caps, al)
                else:
                    metrics = ig_insights(media_id, token, kind, caps, al)
                if not metrics:
                    continue   # the error is already logged; retry next run instead of writing an empty row
                row = snapshot_row(meta, window, media_id, kind, platform, ts, age_h, metrics, now)
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                rows += 1
                print(f"logged {meta['date']} {platform}/{kind} {window}{' (backfill)' if row['backfill'] else ''}: {metrics}")
        acct = collect_account(token, ig_id, page_id, caps, al)
        print(f"{rows} post snapshot(s), {len(acct)} account-day row(s) written")
    finally:
        caps.save()
    al.finish()


if __name__ == "__main__":
    from .alerts import run_guarded
    run_guarded("insights", main)
