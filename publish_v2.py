"""Publish the day's 3-slide carousel to Instagram (carousel) and Facebook (multi-photo post), and the Reel.

The Reel goes out with the carousel, or (self-change C2, flag reel_evening_slot, experiment E9) in its own evening
slot: the morning run uploads it and keeps the finished container; `python publish_v2.py --reel-only`, fired by
the clock at REEL_EVENING_IST, publishes that container. Containers stay valid for 24 hours, so the evening run
needs no video file and no rendering.

Writes the resulting media ids back into public/posts_v2/<date>.json so the Phase 2
insights collector can attach performance data to the right post / hook / topic.
"""
import datetime
import json
import os
import subprocess
import time
from pathlib import Path

import requests

from agent_v2.alerts import Alerts
from agent_v2 import profile_check
from agent_v2.flags import IST, flag, is_paused, now_ist, parse_ts, pause_reason, today_ist

ROOT = Path(__file__).resolve().parent
API = "https://graph.facebook.com/v21.0"
MAX_EARLY_WAIT_MIN = 45     # wait for SCHEDULED_FOR if the run starts this early (the clock dispatches ~20 min ahead)
PUBLISH_WINDOW_IST = (7, 22)  # a late fallback run never posts at night; it alerts instead
REEL_EVENING_IST = "19:30"    # keep in step with the reel-evening event in config/clock.json


def utcnow_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def wait_for_schedule(scheduled_for, now=None, sleep=time.sleep, max_wait_min=MAX_EARLY_WAIT_MIN):
    """Sleep until `scheduled_for` if it is a little in the future. Returns minutes waited."""
    if not scheduled_for:
        return 0
    now = now or datetime.datetime.now(datetime.timezone.utc)
    wait = (parse_ts(scheduled_for) - now).total_seconds()
    if 0 < wait <= max_wait_min * 60:
        print(f"[publish] waiting {wait / 60:.1f} min for the scheduled time {scheduled_for}")
        sleep(wait)
        return round(wait / 60, 1)
    return 0


def in_publish_window(now_local=None):
    h = (now_local or now_ist()).hour
    return PUBLISH_WINDOW_IST[0] <= h < PUBLISH_WINDOW_IST[1]


def lateness_min(scheduled_for, published_at):
    if not scheduled_for or not published_at:
        return None
    return round((parse_ts(published_at) - parse_ts(scheduled_for)).total_seconds() / 60, 1)


def wait_for_url(url, tries=8, delay=5):
    for i in range(tries):
        try:
            r = requests.get(url, timeout=15, stream=True)
            r.close()
            if r.status_code == 200:
                return True
        except requests.RequestException:
            pass
        time.sleep(delay)
    return False


def wait_ready(container_id, token, tries=20, delay=3, last=None):
    """True once the container is FINISHED. `last`, if given, receives the latest status (for error messages)."""
    for _ in range(tries):
        s = requests.get(f"{API}/{container_id}", params={"fields": "status_code,status", "access_token": token}).json()
        if last is not None:
            last.clear()
            last.update(s)
        if s.get("status_code") == "FINISHED":
            return True
        if s.get("status_code") == "ERROR":
            raise RuntimeError(f"container {container_id} failed: {s}")
        time.sleep(delay)
    return False


def upload_reel(ig_id, token, path, caption, tries=48):
    """Resumable upload: no public video URL needed. Returns the id of a FINISHED (publishable) container."""
    share = os.environ.get("REEL_SHARE_TO_FEED", "false")
    c = requests.post(f"{API}/{ig_id}/media", data={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption,
        "share_to_feed": share, "access_token": token}).json()
    if "id" not in c or "uri" not in c:
        raise RuntimeError(f"Reel container failed: {c}")
    with open(path, "rb") as f:
        up = requests.post(c["uri"], headers={"Authorization": f"OAuth {token}", "offset": "0",
                                              "file_size": str(os.path.getsize(path))}, data=f).json()
    print(f"[reel] upload response: {up}")
    if "error" in up or "debug_info" in up or up.get("success") is False:
        raise RuntimeError(f"Reel upload failed: {up}")
    last = {}
    if not wait_ready(c["id"], token, tries=tries, delay=5, last=last):
        raise RuntimeError(f"Reel never finished processing after {tries * 5} s; last status: {last}")
    return c["id"]


def upload_reel_url(ig_id, token, video_url, caption, tries=120):
    """Reel container from a public video URL that Instagram fetches itself. Returns the id once FINISHED."""
    if not wait_for_url(video_url):
        raise RuntimeError(f"video URL not reachable: {video_url}")
    share = os.environ.get("REEL_SHARE_TO_FEED", "false")
    c = requests.post(f"{API}/{ig_id}/media", data={
        "media_type": "REELS", "video_url": video_url, "caption": caption,
        "share_to_feed": share, "access_token": token}).json()
    if "id" not in c:
        raise RuntimeError(f"Reel container failed: {c}")
    print(f"[reel] container {c['id']} from {video_url}")
    last = {}
    if not wait_ready(c["id"], token, tries=tries, delay=5, last=last):
        raise RuntimeError(f"Reel never finished processing after {tries * 5} s; last status: {last}")
    return c["id"]


def publish_container(ig_id, token, container_id):
    pub = requests.post(f"{API}/{ig_id}/media_publish", data={"creation_id": container_id, "access_token": token}).json()
    if "id" not in pub:
        raise RuntimeError(f"Reel publish failed: {pub}")
    return pub["id"]


def public_reel_url(path, env=None):
    """jsDelivr URL of the Reel at the current commit, when that commit holds the file and is pushed; else None.

    Since 19 Dec Instagram refuses the resumable upload (ProcessingFailedError, not retriable) while it still
    fetches a video from a public URL, so the workflows commit reel.mp4 before publishing."""
    env = os.environ if env is None else env
    repo = env.get("GITHUB_REPOSITORY")
    if env.get("GITHUB_ACTIONS") != "true" or not repo:
        return None
    try:
        rel = Path(path).resolve().relative_to(ROOT).as_posix()
        git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)
        sha = git("rev-parse", "HEAD").stdout.strip()
        if not sha or git("cat-file", "-e", f"HEAD:{rel}").returncode != 0:
            return None
        if not git("branch", "-r", "--contains", "HEAD").stdout.strip():   # not pushed: jsDelivr cannot see it
            return None
    except (OSError, ValueError):
        return None
    return f"https://cdn.jsdelivr.net/gh/{repo}@{sha}/{rel}"


def send_reel(ig_id, token, path, caption):
    """Finished Reel container: Instagram fetches the committed video from a public URL; if that is not possible
    or fails, the resumable upload is tried. Raises with both reasons if neither works."""
    errors = []
    url = public_reel_url(path)
    if url:
        try:
            return upload_reel_url(ig_id, token, url, caption)
        except Exception as e:
            print(f"[reel] upload from URL failed, trying the direct upload: {e}")
            errors.append(f"from URL: {e}")
    else:
        errors.append("no public URL (video not committed and pushed)")
    try:
        return upload_reel(ig_id, token, path, caption)
    except Exception as e:
        errors.append(f"direct upload: {e}")
    raise RuntimeError("Reel upload failed. " + " | ".join(errors))


def publish_reel(ig_id, token, path, caption):
    return publish_container(ig_id, token, send_reel(ig_id, token, path, caption))


def reel_slot_time(date_str, hhmm=REEL_EVENING_IST):
    """ISO UTC time of the evening Reel slot on an IST date."""
    h, m = (int(x) for x in hhmm.split(":"))
    t = datetime.datetime.combine(datetime.date.fromisoformat(date_str), datetime.time(h, m), IST)
    return t.astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def wants_evening_reel(meta):
    return (meta.get("variants") or {}).get("reel_slot") == "evening" and flag("reel_evening_slot", False)


def outside_window(al, scheduled_for, what="post"):
    """True (and alerted) when a run without a fresh scheduled time starts outside the publish window."""
    stale = (not scheduled_for or
             (datetime.datetime.now(datetime.timezone.utc) - parse_ts(scheduled_for)).total_seconds() > 30 * 60)
    if stale and not os.environ.get("MANUAL_RUN") and not in_publish_window():
        al.error(f"late_fallback_run_{what}" if what != "post" else "late_fallback_run",
                 f"a fallback run started at {now_ist():%H:%M} IST, outside the publish window; nothing published "
                 f"({what}). The clock workflow missed the slot: check the clock runs.")
        return True
    return False


def reel_only(date_str=None, scheduled_for=None):
    """Evening slot: publish the Reel container the morning run uploaded. Does nothing on morning-Reel days."""
    if is_paused():
        print(f"[publish] PAUSED ({pause_reason()}): nothing published")
        return
    al = Alerts("publish")
    if not profile_check.ok_to_publish(al):   # SEBI profile disclosure (flag profile_disclosure_check)
        al.finish()
        return
    date_str = date_str or os.environ.get("POST_DATE") or today_ist()
    scheduled_for = scheduled_for if scheduled_for is not None else os.environ.get("SCHEDULED_FOR", "").strip()
    meta_path = f"public/posts_v2/{date_str}.json"
    if not os.path.exists(meta_path):
        print(f"[publish] no post for {date_str}: nothing to do")
        return
    meta = json.load(open(meta_path, encoding="utf-8"))
    pub = meta.setdefault("published", {})
    if pub.get("instagram_reel_id"):
        print("Reel already published:", pub["instagram_reel_id"])
        return
    cid = pub.get("reel_container_id")
    if not cid and not wants_evening_reel(meta):
        print(f"[publish] {date_str}: Reel slot is {(meta.get('variants') or {}).get('reel_slot', 'morning')}; nothing to do")
        return
    if outside_window(al, scheduled_for, "evening_reel"):
        al.finish()
        return
    wait_for_schedule(scheduled_for or pub.get("reel_scheduled_for"))
    token, ig_id = os.environ["META_ACCESS_TOKEN"], os.environ["META_IG_USER_ID"]
    try:
        if not cid:   # the morning upload failed: upload now instead of giving up on the evening slot
            reel = meta.get("reel")
            if not reel or not os.path.exists(reel):
                raise RuntimeError(f"{date_str}: the Reel has the evening slot but the morning run left no uploaded "
                                   "container and the video is not in the repo (the Reel watchdog rebuilds it)")
            print(f"[publish] {date_str}: no container from the morning run; uploading the Reel now")
            cid = pub["reel_container_id"] = send_reel(ig_id, token, reel, meta["caption_full"])
            pub["reel_container_at"] = utcnow_iso()
            pub.setdefault("reel_scheduled_for", reel_slot_time(date_str))
        pub["instagram_reel_id"] = publish_container(ig_id, token, cid)
        pub["reel_published_at"] = utcnow_iso()
        pub["reel_lateness_min"] = lateness_min(pub.get("reel_scheduled_for"), pub["reel_published_at"])
        pub.pop("reel_error", None)
        print("Reel (evening):", pub["instagram_reel_id"])
    except Exception as e:
        pub["reel_error"] = str(e)[:300]
        al.error("reel_publish", e, date=date_str, slot="evening")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    al.finish()


def main():
    if is_paused():
        print(f"[publish] PAUSED ({pause_reason()}): nothing published")
        return
    al = Alerts("publish")
    if not profile_check.ok_to_publish(al):   # SEBI profile disclosure (flag profile_disclosure_check)
        al.finish()
        return
    date_str = os.environ.get("POST_DATE") or today_ist()
    scheduled_for = os.environ.get("SCHEDULED_FOR", "").strip()
    if outside_window(al, scheduled_for):
        al.finish()
        return
    meta_path = f"public/posts_v2/{date_str}.json"
    meta = json.load(open(meta_path, encoding="utf-8"))
    repo = os.environ.get("GITHUB_REPOSITORY", "kinvestapp/Daily-MF-Posts")
    branch = os.environ.get("PUBLISH_BRANCH", "main")
    token = os.environ["META_ACCESS_TOKEN"]
    page_id, ig_id = os.environ["META_PAGE_ID"], os.environ["META_IG_USER_ID"]
    caption = meta["caption_full"]

    stamp = int(time.time())
    urls = [f"https://raw.githubusercontent.com/{repo}/{branch}/{p}?v={stamp}" for p in meta["images"]]
    for u in urls:
        if not wait_for_url(u):
            raise RuntimeError(f"image not reachable: {u}")

    def save():
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)

    pub = meta["published"]
    wait_for_schedule(scheduled_for)
    if scheduled_for:
        pub["scheduled_for"] = scheduled_for

    # --- Instagram carousel (skipped if an earlier run of the day already published it) ---
    if pub.get("instagram_media_id"):
        print("IG carousel already published:", pub["instagram_media_id"])
    else:
        children = []
        for u in urls:
            r = requests.post(f"{API}/{ig_id}/media", data={"image_url": u, "is_carousel_item": "true", "access_token": token}).json()
            if "id" not in r:
                raise RuntimeError(f"IG child container failed: {r}")
            children.append(r["id"])
        for c in children:
            if not wait_ready(c, token):
                raise RuntimeError(f"IG child {c} never finished")
        parent = requests.post(f"{API}/{ig_id}/media", data={
            "media_type": "CAROUSEL", "children": ",".join(children), "caption": caption, "access_token": token}).json()
        if "id" not in parent:
            raise RuntimeError(f"IG carousel container failed: {parent}")
        if not wait_ready(parent["id"], token):
            raise RuntimeError("IG carousel never finished")
        ig = requests.post(f"{API}/{ig_id}/media_publish", data={"creation_id": parent["id"], "access_token": token}).json()
        print("IG:", ig)
        if "id" not in ig:
            raise RuntimeError(f"IG carousel publish failed: {ig}")
        pub["instagram_media_id"] = ig.get("id")
        pub["instagram_published_at"] = utcnow_iso()
        save()   # record the id immediately so a later failure can never cause a duplicate post

    # --- Facebook multi-photo post (needs the PAGE token, derived from the system-user token) ---
    if pub.get("facebook_post_id"):
        print("FB post already published:", pub["facebook_post_id"])
    else:
        try:
            pt = requests.get(f"{API}/{page_id}", params={"fields": "access_token", "access_token": token}).json()
            page_token = pt.get("access_token")
            if not page_token:
                raise RuntimeError(f"could not get page token: {pt}")
            photo_ids = []
            for u in urls:
                r = requests.post(f"{API}/{page_id}/photos", data={"url": u, "published": "false", "access_token": page_token}).json()
                if "id" not in r:
                    raise RuntimeError(f"FB photo upload failed: {r}")
                photo_ids.append(r["id"])
            payload = {"message": caption, "access_token": page_token}
            for i, pid in enumerate(photo_ids):
                payload[f"attached_media[{i}]"] = json.dumps({"media_fbid": pid})
            fb = requests.post(f"{API}/{page_id}/feed", data=payload).json()
            print("FB:", fb)
            if "id" not in fb:
                raise RuntimeError(f"FB feed post failed: {fb}")
            pub["facebook_post_id"] = fb["id"]
            pub["facebook_published_at"] = utcnow_iso()
            pub.pop("facebook_error", None)
        except Exception as e:   # Facebook trouble must not block the Reel, but it is never silent
            pub["facebook_error"] = str(e)[:300]
            al.error("facebook_publish", e, date=date_str)
        save()

    # published_at = when the post first went live (the Instagram carousel); kept for older readers.
    if not pub.get("published_at"):
        pub["published_at"] = pub.get("instagram_published_at") or utcnow_iso()
    pub["lateness_min"] = lateness_min(pub.get("scheduled_for"), pub["published_at"])
    save()

    # --- Instagram Reel (a failure here must not undo the carousel) ---
    reel = meta.get("reel")
    if reel and os.path.exists(reel) and os.environ.get("PUBLISH_REEL", "1") == "1" and not pub.get("instagram_reel_id"):
        try:
            if wants_evening_reel(meta):
                if not pub.get("reel_container_id"):
                    pub["reel_container_id"] = send_reel(ig_id, token, reel, caption)
                    pub["reel_container_at"] = utcnow_iso()
                pub["reel_scheduled_for"] = reel_slot_time(date_str)
                print(f"Reel uploaded for the evening slot ({pub['reel_scheduled_for']}):", pub["reel_container_id"])
            else:
                pub["instagram_reel_id"] = publish_reel(ig_id, token, reel, caption)
                pub["reel_published_at"] = utcnow_iso()
                pub["reel_scheduled_for"] = pub.get("scheduled_for")
                pub["reel_lateness_min"] = lateness_min(pub.get("scheduled_for"), pub["reel_published_at"])
                print("Reel:", pub["instagram_reel_id"])
            pub.pop("reel_error", None)
        except Exception as e:
            pub["reel_error"] = str(e)[:300]
            al.error("reel_publish", e, date=date_str)
        save()
    al.finish()


if __name__ == "__main__":
    import sys
    from agent_v2.alerts import run_guarded
    run_guarded("publish", reel_only if "--reel-only" in sys.argv[1:] else main)
