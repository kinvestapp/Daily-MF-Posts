"""Publish the day's 3-slide carousel to Instagram (carousel) and Facebook (multi-photo post).

Writes the resulting media ids back into public/posts_v2/<date>.json so the Phase 2
insights collector can attach performance data to the right post / hook / topic.
"""
import datetime
import json
import os
import time

import requests

from agent_v2.alerts import Alerts
from agent_v2.flags import is_paused, now_ist, parse_ts, pause_reason, today_ist

API = "https://graph.facebook.com/v21.0"
MAX_EARLY_WAIT_MIN = 45     # wait for SCHEDULED_FOR if the run starts this early (the clock dispatches ~20 min ahead)
PUBLISH_WINDOW_IST = (7, 22)  # a late fallback run never posts at night; it alerts instead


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


def wait_ready(container_id, token, tries=20, delay=3):
    for _ in range(tries):
        s = requests.get(f"{API}/{container_id}", params={"fields": "status_code", "access_token": token}).json()
        if s.get("status_code") == "FINISHED":
            return True
        if s.get("status_code") == "ERROR":
            raise RuntimeError(f"container {container_id} failed: {s}")
        time.sleep(delay)
    return False


def publish_reel(ig_id, token, path, caption):
    """Resumable upload: no public video URL needed. Reel stays out of the main feed grid by default."""
    share = os.environ.get("REEL_SHARE_TO_FEED", "false")
    c = requests.post(f"{API}/{ig_id}/media", data={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption,
        "share_to_feed": share, "access_token": token}).json()
    if "id" not in c or "uri" not in c:
        raise RuntimeError(f"Reel container failed: {c}")
    with open(path, "rb") as f:
        up = requests.post(c["uri"], headers={"Authorization": f"OAuth {token}", "offset": "0",
                                              "file_size": str(os.path.getsize(path))}, data=f).json()
    if not up.get("success", True) and "error" in up:
        raise RuntimeError(f"Reel upload failed: {up}")
    if not wait_ready(c["id"], token, tries=48, delay=5):
        raise RuntimeError("Reel never finished processing")
    pub = requests.post(f"{API}/{ig_id}/media_publish", data={"creation_id": c["id"], "access_token": token}).json()
    if "id" not in pub:
        raise RuntimeError(f"Reel publish failed: {pub}")
    return pub["id"]


def main():
    if is_paused():
        print(f"[publish] PAUSED ({pause_reason()}): nothing published")
        return
    al = Alerts("publish")
    date_str = os.environ.get("POST_DATE") or today_ist()
    scheduled_for = os.environ.get("SCHEDULED_FOR", "").strip()
    stale = (not scheduled_for or
             (datetime.datetime.now(datetime.timezone.utc) - parse_ts(scheduled_for)).total_seconds() > 30 * 60)
    if stale and not os.environ.get("MANUAL_RUN") and not in_publish_window():
        al.error("late_fallback_run", f"a fallback run started at {now_ist():%H:%M} IST, outside the publish window; "
                 "nothing published. The clock workflow missed today's slot: check the clock runs.")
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
    if reel and os.path.exists(reel) and os.environ.get("PUBLISH_REEL", "1") == "1" and not meta["published"].get("instagram_reel_id"):
        try:
            meta["published"]["instagram_reel_id"] = publish_reel(ig_id, token, reel, caption)
            meta["published"]["reel_published_at"] = utcnow_iso()
            meta["published"].pop("reel_error", None)
            print("Reel:", meta["published"]["instagram_reel_id"])
        except Exception as e:
            meta["published"]["reel_error"] = str(e)[:300]
            al.error("reel_publish", e, date=date_str)
        save()
    al.finish()


if __name__ == "__main__":
    from agent_v2.alerts import run_guarded
    run_guarded("publish", main)
