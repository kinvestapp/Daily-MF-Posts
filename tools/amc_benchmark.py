"""Read-only benchmark of other AMCs' public Instagram accounts (Graph API Business Discovery).

    python tools/amc_benchmark.py [--posts 30] [--thumbs 5]

Uses our own account's token (META_ACCESS_TOKEN, META_IG_USER_ID) to read each account in
config/amc_handles.json: profile counts and its recent posts (caption, type, likes, comments, date, link).
It only reads: nothing is posted, liked or followed. The token is sent in the Authorization header, never in a
URL, and is redacted from every message.

Output (for the owner and the planner, never copied into posts):
  data/amc_benchmark/<date>.json          every account and post, with engagement per 1,000 followers
  data/amc_benchmark/<date>/thumbs/*.jpg  small thumbnails of each account's top posts, for design review
One account failing (renamed, private, not a business account) is recorded and the rest carry on.
"""
import argparse
import datetime
import io
import json
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
API = os.environ.get("GRAPH_API_BASE", "https://graph.facebook.com/v21.0")
OUT = ROOT / "data" / "amc_benchmark"
MEDIA_FIELDS = ("id,caption,media_type,media_product_type,like_count,comments_count,timestamp,permalink,"
                "media_url,thumbnail_url")


def load_handles(path=None):
    return json.loads(Path(path or ROOT / "config" / "amc_handles.json").read_text())["accounts"]


def redact(text, token):
    return str(text).replace(token, "***") if token else str(text)


def fields_for(handle, posts):
    return (f"business_discovery.username({handle}){{username,name,biography,website,followers_count,"
            f"media_count,media.limit({posts}){{{MEDIA_FIELDS}}}}}")


def score(post, followers):
    """Likes + 2 x comments per 1,000 followers (comments are rarer and a stronger signal)."""
    eng = (post.get("like_count") or 0) + 2 * (post.get("comments_count") or 0)
    return round(1000 * eng / followers, 2) if followers else None


def kind(post):
    if post.get("media_product_type") == "REELS":
        return "reel"
    return {"CAROUSEL_ALBUM": "carousel", "IMAGE": "image", "VIDEO": "video"}.get(post.get("media_type"), "other")


def summarise(account):
    posts = account.get("posts") or []
    by_kind = {}
    for p in posts:
        by_kind.setdefault(p["kind"], []).append(p["score"] or 0)
    dates = sorted(p["timestamp"][:10] for p in posts if p.get("timestamp"))
    span = None
    if len(dates) >= 2:
        d0, d1 = (datetime.date.fromisoformat(d) for d in (dates[0], dates[-1]))
        span = max(1, (d1 - d0).days)
    return {
        "posts_read": len(posts),
        "posts_per_week": round(7 * (len(posts) - 1) / span, 1) if span else None,
        "mix": {k: len(v) for k, v in sorted(by_kind.items())},
        "median_score_by_kind": {k: sorted(v)[len(v) // 2] for k, v in sorted(by_kind.items())},
        "median_caption_chars": sorted(len(p.get("caption") or "") for p in posts)[len(posts) // 2] if posts else None,
    }


def fetch(handle, ig_id, token, posts, session=None, tries=3):
    s = session or requests
    for attempt in range(tries):
        r = s.get(f"{API}/{ig_id}", params={"fields": fields_for(handle, posts)},
                  headers={"Authorization": f"Bearer {token}"}, timeout=60)
        data = r.json()
        err = data.get("error") or {}
        if r.status_code in (429, 500, 502, 503) or err.get("code") in (4, 17, 32, 613):
            time.sleep(10 * (attempt + 1))     # rate limit or transient: wait and retry
            continue
        return data
    return data


def thumb(url, dest, session=None):
    from PIL import Image
    r = (session or requests).get(url, timeout=60)
    r.raise_for_status()
    im = Image.open(io.BytesIO(r.content)).convert("RGB")
    im.thumbnail((480, 600))
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "JPEG", quality=80)


def run(posts=30, thumbs=5, date=None, out=OUT, session=None):
    token, ig_id = os.environ["META_ACCESS_TOKEN"], os.environ["META_IG_USER_ID"]
    date = date or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30))).date().isoformat()
    result = {"date": date, "accounts": [], "errors": []}
    for acc in load_handles():
        h = acc["handle"]
        try:
            data = fetch(h, ig_id, token, posts, session)
        except Exception as e:   # network or JSON problem: record and move on
            result["errors"].append({"handle": h, "amc": acc["amc"], "error": redact(e, token)[:300]})
            continue
        bd = data.get("business_discovery")
        if not bd:
            msg = (data.get("error") or {}).get("message") or "no business_discovery in response"
            result["errors"].append({"handle": h, "amc": acc["amc"], "error": redact(msg, token)[:300]})
            print(f"[amc] {h}: {redact(msg, token)[:160]}")
            continue
        followers = bd.get("followers_count") or 0
        items = []
        for m in (bd.get("media") or {}).get("data") or []:
            items.append({**{k: m.get(k) for k in ("id", "caption", "media_type", "media_product_type", "like_count",
                                                    "comments_count", "timestamp", "permalink")},
                          "kind": kind(m), "score": score(m, followers),
                          "_img": m.get("thumbnail_url") or (m.get("media_url") if m.get("media_type") != "VIDEO" else None)})
        account = {"amc": acc["amc"], "handle": h, "name": bd.get("name"), "biography": bd.get("biography"),
                   "website": bd.get("website"), "followers": followers, "media_count": bd.get("media_count"),
                   "posts": items}
        top = sorted([p for p in items if p["_img"]], key=lambda p: p["score"] or 0, reverse=True)[:thumbs]
        for i, p in enumerate(top, 1):
            dest = Path(out) / date / "thumbs" / f"{h}_{i}_{p['kind']}.jpg"
            try:
                thumb(p["_img"], dest, session)
                p["thumb"] = str(dest.relative_to(ROOT)) if dest.is_relative_to(ROOT) else str(dest)
            except Exception as e:
                p["thumb_error"] = redact(e, token)[:160]
        for p in items:
            p.pop("_img", None)
        account["summary"] = summarise(account)
        result["accounts"].append(account)
        print(f"[amc] {h}: {followers} followers, {len(items)} posts, mix {account['summary']['mix']}")
        time.sleep(1)
    Path(out).mkdir(parents=True, exist_ok=True)
    path = Path(out) / f"{date}.json"
    path.write_text(json.dumps(result, indent=1, ensure_ascii=False))
    print(f"[amc] {len(result['accounts'])} accounts read, {len(result['errors'])} failed -> {path}")
    return result


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--posts", type=int, default=30)
    ap.add_argument("--thumbs", type=int, default=5)
    a = ap.parse_args(argv)
    res = run(a.posts, a.thumbs)
    return 0 if res["accounts"] else 1


if __name__ == "__main__":
    sys.exit(main())
