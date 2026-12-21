"""Reel watchdog: confirm on Instagram itself that the day's Reel is live, and put it up when it is not.

A green workflow run is not proof: on 20 and 21 Dec 2026 the Reel upload was refused, the error was logged as
"known" (so nothing failed), and no Reel went live for two days. This check asks Instagram, not our own records:

  1. Once the Reel is due (morning slot: with the carousel; evening slot: 19:30 IST) plus a grace period, it lists
     the account's recent media and looks for a Reel with the day's caption, posted that IST day.
  2. Found: records its id (if a run lost it) and when it was verified. Nothing else.
  3. Missing: rebuilds the video from the committed slides if the file is gone, commits and pushes it (Instagram
     fetches it from a public URL), uploads and publishes it, and records the repair. At most MAX_REPAIRS tries a
     day, only inside the publish window, never while the agent is paused.
  4. Still missing after that: a fresh `reel_missing` alert (run fails, agent-alert issue).

If Instagram cannot be asked (token, network), nothing is published: a Reel that may be live is never reposted.

    python -m agent_v2.reel_watchdog [--date YYYY-MM-DD]
"""
import argparse
import datetime
import json
import os
import subprocess
from pathlib import Path

import requests

from .alerts import Alerts
from .flags import IST, flag, is_paused, now_ist, parse_ts, pause_reason, today_ist

ROOT = Path(__file__).resolve().parent.parent
API = "https://graph.facebook.com/v21.0"
GRACE_MIN = 15       # Instagram can take a few minutes to show a new Reel
MAX_REPAIRS = 3      # per day: a Reel that keeps failing must alert, not loop


def _utc(dt):
    return dt.astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def reel_due(meta, now=None):
    """ISO UTC time the Reel should be live, or None when there is no Reel to expect yet."""
    import publish_v2
    pub = meta.get("published") or {}
    if publish_v2.wants_evening_reel(meta):
        return pub.get("reel_scheduled_for") or publish_v2.reel_slot_time(meta["date"])
    # morning slot: the Reel goes out right after the carousel, so it is due once the carousel is live
    return pub.get("instagram_published_at") or pub.get("published_at")


def _ist_date(ts):
    """Instagram timestamps look like 2026-12-19T14:00:12+0000."""
    ts = ts.replace("+0000", "+00:00")
    return datetime.datetime.fromisoformat(ts).astimezone(IST).date().isoformat()


def _norm(text):
    return " ".join((text or "").split())[:80]


def find_live_reel(meta, ig_id, token, get=requests.get):
    """The live Reel for this post, as {id, permalink, timestamp}, or None. Raises if Instagram cannot be asked."""
    pub = meta.get("published") or {}
    want = _norm(meta.get("caption_full") or meta.get("caption"))
    rid = pub.get("instagram_reel_id")
    if rid:   # the id we recorded: is it really there, and a Reel?
        r = get(f"{API}/{rid}", params={"fields": "id,media_product_type,permalink,timestamp",
                                        "access_token": token}, timeout=30).json()
        if r.get("id") and r.get("media_product_type") == "REELS":
            return r
    r = get(f"{API}/{ig_id}/media", params={"fields": "id,media_product_type,permalink,timestamp,caption",
                                            "limit": 25, "access_token": token}, timeout=30).json()
    if "data" not in r:
        raise RuntimeError(f"could not list Instagram media: {r}")
    for m in r["data"]:
        if (m.get("media_product_type") == "REELS" and m.get("timestamp") and _ist_date(m["timestamp"]) == meta["date"]
                and want and _norm(m.get("caption")) == want):
            return m
    return None


def ensure_video(meta):
    """Path of the Reel video, rebuilt from the committed slides (same opening and track) if the file is gone."""
    reel = ROOT / meta["reel"]
    if reel.exists():
        return reel
    from .reel import AUDIO_DIR, build_reel
    slides = [ROOT / p for p in meta["images"]]
    variants = meta.get("variants") or {}
    hook = reel.parent / f"{meta['date']}-hook.jpg"
    opening = variants.get("reel_opening", "slide_zoom")
    track = AUDIO_DIR / meta["reel_audio"] if meta.get("reel_audio") else None
    reel.parent.mkdir(parents=True, exist_ok=True)
    print(f"[reel_watchdog] {meta['date']}: video missing, rebuilding it ({opening})")
    build_reel(slides, reel, track=track if track and track.exists() else None, opening=opening,
               hook_card=hook if opening == "kinetic_hook" and hook.exists() else None)
    return reel


def commit_video(reel, date_str, run=subprocess.run):
    """Commit and push the video so Instagram can fetch it (only inside GitHub Actions)."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    rel = Path(reel).resolve().relative_to(ROOT).as_posix()
    run(["bash", "tools/commit_push.sh", f"Reel video {date_str} (watchdog)", rel], cwd=ROOT, check=False)


def check(date_str=None, now=None, get=requests.get, publish=None, commit=commit_video, al=None):
    """Verify (and if needed repair) one day's Reel. Returns a short status word for logs and tests."""
    import publish_v2
    date_str = date_str or os.environ.get("POST_DATE") or today_ist()
    now = now or datetime.datetime.now(datetime.timezone.utc)
    al = al or Alerts("reel_watchdog")
    path = ROOT / "public" / "posts_v2" / f"{date_str}.json"
    if not path.exists():
        print(f"[reel_watchdog] {date_str}: no post")
        return "no_post"
    meta = json.loads(path.read_text(encoding="utf-8"))
    pub = meta.setdefault("published", {})

    def save():
        path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    if not meta.get("reel"):
        print(f"[reel_watchdog] {date_str}: no Reel planned (format {meta.get('format')})")
        return "no_reel"
    due = reel_due(meta)
    if not due:
        print(f"[reel_watchdog] {date_str}: the carousel is not live yet; the Reel is not due")
        return "not_due"
    if now < parse_ts(due) + datetime.timedelta(minutes=GRACE_MIN):
        print(f"[reel_watchdog] {date_str}: the Reel is due at {due}; checking later")
        return "not_due"

    token, ig_id = os.environ["META_ACCESS_TOKEN"], os.environ["META_IG_USER_ID"]
    try:
        live = find_live_reel(meta, ig_id, token, get=get)
    except Exception as e:   # cannot tell whether it is live: never risk a duplicate
        al.error("reel_check", e, date=date_str)
        return "unknown"
    if live:
        if pub.get("instagram_reel_id") != live["id"]:
            print(f"[reel_watchdog] {date_str}: Reel is live but was not recorded; recording {live['id']}")
            pub["instagram_reel_id"] = live["id"]
            pub.setdefault("reel_published_at", _utc(datetime.datetime.fromisoformat(
                live["timestamp"].replace("+0000", "+00:00"))))
            pub.pop("reel_error", None)
        pub["reel_verified_at"] = _utc(now)
        if live.get("permalink"):
            pub["reel_permalink"] = live["permalink"]
        save()
        print(f"[reel_watchdog] {date_str}: Reel verified live {live.get('permalink') or live['id']}")
        return "live"

    # --- not on Instagram: put it up ---
    if pub.get("instagram_reel_id"):
        print(f"[reel_watchdog] {date_str}: recorded Reel {pub['instagram_reel_id']} is not on Instagram")
        pub["reel_lost_id"] = pub.pop("instagram_reel_id")
    if is_paused():
        print(f"[reel_watchdog] PAUSED ({pause_reason()}): Reel missing, not repaired")
        return "paused"
    if not flag("reel_watchdog", True):
        al.error("reel_missing", f"{date_str}: the Reel is not live; flag reel_watchdog is off, so it was not reposted",
                 date=date_str)
        save()
        return "off"
    if not publish_v2.in_publish_window(now.astimezone(IST)) and not os.environ.get("MANUAL_RUN"):
        al.error("reel_missing", f"{date_str}: the Reel is not live and it is outside the publish window "
                 f"({now_ist():%H:%M} IST); it was not reposted. Reason it failed: {pub.get('reel_error', 'unknown')}",
                 date=date_str)
        save()
        return "outside_window"
    tries = pub.get("reel_repair_attempts", 0)
    if tries >= MAX_REPAIRS:
        al.error("reel_missing", f"{date_str}: the Reel is still not live after {tries} repair attempts. "
                 f"Last error: {pub.get('reel_error', 'unknown')}", date=date_str)
        return "gave_up"
    pub["reel_repair_attempts"] = tries + 1
    save()
    print(f"[reel_watchdog] {date_str}: Reel NOT live (error: {pub.get('reel_error', 'none recorded')}); "
          f"repair attempt {tries + 1}/{MAX_REPAIRS}")
    try:
        reel = ensure_video(meta)
        commit(reel, date_str)
        publish = publish or (lambda path_, cap: publish_v2.publish_reel(ig_id, token, str(path_), cap))
        rid = publish(reel, meta["caption_full"])
    except Exception as e:
        pub["reel_error"] = str(e)[:300]
        save()
        al.error("reel_missing", f"{date_str}: the Reel is not live and the repair failed: {e}", date=date_str)
        return "repair_failed"
    pub["instagram_reel_id"] = rid
    pub["reel_published_at"] = publish_v2.utcnow_iso()
    pub["reel_lateness_min"] = publish_v2.lateness_min(due, pub["reel_published_at"])
    pub["reel_repaired"] = True    # late by design: the experiments can tell this Reel apart
    pub.pop("reel_error", None)
    pub.pop("reel_container_id", None)
    save()
    print(f"[reel_watchdog] {date_str}: Reel repaired and published: {rid}")
    return "repaired"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    a = ap.parse_args()
    al = Alerts("reel_watchdog")
    check(a.date, al=al)
    al.finish()


if __name__ == "__main__":
    from .alerts import run_guarded
    run_guarded("reel_watchdog", main)
