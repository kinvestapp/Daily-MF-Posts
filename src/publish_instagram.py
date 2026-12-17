"""Publish output/<date>/post.json to Instagram with the official Graph API (single image or carousel).

    python -m src.publish_instagram [--date YYYY-MM-DD]

Safe by default: nothing goes live unless AUTO_POST=true AND DRY_RUN=false. Otherwise it validates, prints
what it would publish and records a `dry_run` entry in data/post_history.json.

Live mode also requires: no kill switch (PAUSE file / AGENT_PAUSED), the profile disclosure check (when its
flag is on), no autopilot post already recorded for the day, and no daily-pipeline post already published that
day (set ALLOW_SECOND_DAILY_POST=true to allow both). Images must be reachable at public HTTPS URLs: the
workflow commits them to public/autopilot/<date>/ on main and they are served from raw.githubusercontent.com.

The media_publish call is made exactly once. On a timeout the entry is recorded as `unknown_timeout` and the run
fails for a person to check the account: it is never retried automatically, so a post can never go out twice.
Credentials come from IG_USER_ID / IG_ACCESS_TOKEN (falling back to META_IG_USER_ID / META_ACCESS_TOKEN), are
sent in the Authorization header or form body (never in a URL), and are redacted from every message.
"""
import argparse
import datetime
import json
import os
import sys
import time

import requests

from agent_v2.alerts import Alerts
from agent_v2.flags import is_paused, pause_reason

from . import common
from .common import load_history, redact, save_history, today_ist
from .validate_output import check

API = os.environ.get("GRAPH_API_BASE", "https://graph.facebook.com/v21.0")
TIMEOUT = 60
POLL_SECONDS, POLL_TRIES = 5, 24


class PublishError(RuntimeError):
    pass


def env_true(name, default):
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def is_live():
    return env_true("AUTO_POST", "false") and not env_true("DRY_RUN", "true")


def credentials():
    ig = os.environ.get("IG_USER_ID") or os.environ.get("META_IG_USER_ID")
    tok = os.environ.get("IG_ACCESS_TOKEN") or os.environ.get("META_ACCESS_TOKEN")
    if not ig or not tok:
        raise PublishError("IG_USER_ID and IG_ACCESS_TOKEN (or META_IG_USER_ID / META_ACCESS_TOKEN) must be set")
    return ig, tok


def _check(r):
    try:
        data = r.json()
    except ValueError:
        data = {"error": {"message": r.text[:200]}}
    if r.status_code != 200 or "error" in data:
        raise PublishError(redact(f"Graph API HTTP {r.status_code}: {(data.get('error') or {}).get('message', data)}"))
    return data


def gpost(path, token, **data):
    return _check(requests.post(f"{API}/{path}", data=data, headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT))


def gget(path, token, **params):
    return _check(requests.get(f"{API}/{path}", params=params, headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT))


def wait_ready(container_id, token, sleep=time.sleep):
    for _ in range(POLL_TRIES):
        status = gget(container_id, token, fields="status_code").get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise PublishError(f"container {container_id} status {status}")
        sleep(POLL_SECONDS)
    raise PublishError(f"container {container_id} not ready after {POLL_SECONDS * POLL_TRIES} s")


def create_container(ig, token, urls, caption, sleep=time.sleep):
    if len(urls) == 1:
        cid = gpost(f"{ig}/media", token, image_url=urls[0], caption=caption)["id"]
    else:
        children = []
        for u in urls:
            child = gpost(f"{ig}/media", token, image_url=u, is_carousel_item="true")["id"]
            wait_ready(child, token, sleep)
            children.append(child)
        cid = gpost(f"{ig}/media", token, media_type="CAROUSEL", children=",".join(children), caption=caption)["id"]
    wait_ready(cid, token, sleep)
    return cid


def publish_once(ig, token, creation_id):
    """The one call that makes a post live. Never retried."""
    return gpost(f"{ig}/media_publish", token, creation_id=creation_id)["id"]


def hosted_paths(post):
    """Where the images are committed so Meta can fetch them: public/autopilot/<date>/<file>."""
    return [f"public/autopilot/{post['date']}/{os.path.basename(p)}" for p in post["images"]]


def stage(date_str):
    """Copy the validated images into public/autopilot/<date>/ (the workflow then commits and pushes them)."""
    import shutil
    post, probs = check(date_str)
    if probs:
        print("[stage] not staging, output is invalid:\n" + "\n".join(f"- {p}" for p in probs))
        return 1
    for src, dst in zip(post["images"], hosted_paths(post)):
        (common.ROOT / dst).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(common.OUTPUT.parent / src, common.ROOT / dst)
    print(f"[stage] {len(post['images'])} image(s) in public/autopilot/{date_str}/")
    return 0


def public_urls(paths):
    repo = os.environ.get("GITHUB_REPOSITORY", "kinvestapp/Daily-MF-Posts")
    branch = os.environ.get("PUBLISH_BRANCH", "main")
    return [f"https://raw.githubusercontent.com/{repo}/{branch}/{p}" for p in paths]


def daily_pipeline_posted(date_str):
    p = common.ROOT / "public" / "posts_v2" / f"{date_str}.json"
    try:
        pub = json.loads(p.read_text(encoding="utf-8")).get("published") or {}
    except (OSError, ValueError):
        return False
    return bool(pub.get("instagram_media_id") or pub.get("instagram_reel_id"))


def full_caption(post):
    from .common import FOOTER
    return f"{post['caption'].strip()}\n\n{' '.join(post['hashtags'])}\n\n{FOOTER}"


def record(history, post, urls, status, media_id=None, error=None):
    entry = {"date": post["date"], "topic": post["topic"], "caption": full_caption(post), "media_urls": urls,
             "ig_media_id": media_id, "status": status,
             "recorded_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    if error:
        entry["error"] = redact(error)[:300]
    history.append(entry)
    save_history(history)
    return entry


def run(date_str, sleep=time.sleep, wait_url=None):
    """Returns (exit code, history entry or None)."""
    history = load_history()
    if any(e.get("date") == date_str and e.get("status") in ("published", "unknown_timeout") for e in history):
        print(f"[publish] an autopilot post for {date_str} is already recorded: nothing to do")
        return 0, None
    post, probs = check(date_str)
    if probs:
        print("[publish] not publishing, output is invalid:\n" + "\n".join(f"- {p}" for p in probs))
        return 1, None
    urls = public_urls(hosted_paths(post))
    if not is_live():
        print(f"[publish] DRY RUN (AUTO_POST=true and DRY_RUN=false go live): would publish {len(urls)} image(s), "
              f"topic {post['topic']!r}\n{full_caption(post)}")
        return 0, record(history, post, urls, "dry_run")
    if is_paused():
        print(f"[publish] PAUSED ({pause_reason()}): nothing published")
        return 0, None
    if daily_pipeline_posted(date_str) and not env_true("ALLOW_SECOND_DAILY_POST", "false"):
        print(f"[publish] the daily pipeline already posted on {date_str}: skipping (ALLOW_SECOND_DAILY_POST=true allows it)")
        return 0, None
    al = Alerts("autopilot")
    from agent_v2.profile_check import ok_to_publish
    if not ok_to_publish(al):
        al.finish(exit=False)
        return 1, None
    ig, token = credentials()
    for u in urls:
        if wait_url and not wait_url(u):
            print(f"[publish] image not reachable yet: {u}")
            return 1, None
    try:
        cid = create_container(ig, token, urls, full_caption(post), sleep)
    except (PublishError, requests.RequestException) as e:   # no post exists yet, so nothing is at risk
        al.error("autopilot_container", redact(e), date=date_str)
        al.finish(exit=False)
        return 1, record(history, post, urls, "failed", error=str(e))
    try:
        media_id = publish_once(ig, token, cid)
    except requests.Timeout as e:
        al.error("autopilot_publish_timeout", f"media_publish timed out for {date_str}; check the account by hand. "
                 "It was not retried, so it cannot have posted twice.", date=date_str)
        al.finish(exit=False)
        return 1, record(history, post, urls, "unknown_timeout", error=str(e))
    except (PublishError, requests.RequestException) as e:
        al.error("autopilot_publish", redact(e), date=date_str)
        al.finish(exit=False)
        return 1, record(history, post, urls, "failed", error=str(e))
    print(f"[publish] published {media_id}")
    return 0, record(history, post, urls, "published", media_id=media_id)


def wait_for_url(url, tries=12, sleep=time.sleep):
    for _ in range(tries):
        try:
            if requests.head(url, timeout=20, allow_redirects=True).status_code == 200:
                return True
        except requests.RequestException:
            pass
        sleep(10)
    return False


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    ap.add_argument("--stage", action="store_true", help="only copy images to public/autopilot/<date>/")
    a = ap.parse_args(argv)
    if a.stage:
        return stage(a.date or today_ist())
    try:
        code, _ = run(a.date or today_ist(), wait_url=wait_for_url)
    except PublishError as e:
        print(f"[publish] {redact(e)}")
        code = 1
    return code


if __name__ == "__main__":
    sys.exit(main())
