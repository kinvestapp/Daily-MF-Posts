"""Agent v2 daily pipeline: pick hook/topic -> write -> lint -> render -> QA -> save.

Usage:
  python -m agent_v2.pipeline              # real run (needs ANTHROPIC_API_KEY)
  python -m agent_v2.pipeline --sample     # offline: render the fixture post (no API calls)
"""
import argparse
import glob
import json
import os
import shutil
from pathlib import Path

from .content import generate_post
from .post_queue import next_item, remaining
from .hooks import pick_hook, pick_topic
from .reel import build_reel
from . import experiments, quiz
from .experiments import choose_theme
from .alerts import Alerts
from .flags import flag, today_ist
from .render import render_slides

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "public" / "posts_v2"
CAPTION_FOOTER = (
    "\n\nARN-366802 | AMFI-registered Mutual Fund Distributor | www.assetplus.in/mfd/ARN-366802 | "
    "Mutual Fund investments are subject to market risks, read all scheme related documents carefully"
)
MAX_RENDER_ATTEMPTS = 3


class _NoReel(Exception):
    """Quiz days publish no Reel."""


def load_history():
    hooks, topics = [], []
    for f in sorted(glob.glob(str(OUT / "*.json"))):
        try:
            d = json.load(open(f, encoding="utf-8"))
            hooks.append(d.get("hook"))
            topics.append(d.get("topic"))
        except (OSError, json.JSONDecodeError):
            continue
    return hooks, topics


def render_variants(post, date_str):
    """Render-time experiment arms for today's post (E1 reel opening, E9 reel slot); see experiments.assign_render."""
    d = experiments.load()
    experiments.start_queued(d, date_str)
    published = []
    for f in sorted(glob.glob(str(OUT / "*.json"))):
        if Path(f).stem == date_str:
            continue
        try:
            published.append(json.load(open(f, encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    v = experiments.assign_render(d, post, [], published)
    ran = v.pop("experiment", [])
    if not flag("kinetic_reel", True):
        v["reel_opening"] = "slide_zoom"
        ran = [x for x in ran if x != "E1"]
    return v, ran


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--date", default=None)
    args = ap.parse_args()

    date_str = args.date or today_ist()
    day_dir = OUT / date_str
    if day_dir.exists():
        shutil.rmtree(day_dir)

    hook_hist, topic_hist = load_history()
    hook_key = pick_hook(hook_hist)
    topic, segment = pick_topic(topic_hist)

    theme = choose_theme(date_str)
    print(f"[pipeline] theme: {theme}")

    # CONTENT_SOURCE: "queue" = only pre-written posts (no API calls, no credits);
    #                 "auto"  = queue first, then the Claude API if a key is set; "api" = API only.
    source = os.environ.get("CONTENT_SOURCE", "auto")
    # Weekly money quiz (flag weekly_quiz): on the quiz weekday the next unused quiz replaces the carousel.
    quiz_post, paths, issues = None, [], ["not started"]
    if not args.sample and flag("weekly_quiz", False) and quiz.is_quiz_day(date_str):
        quiz_post = quiz.next_quiz(exclude_date=date_str)
        if quiz_post is None:
            print("[quiz] quiz day, but no unused clean quiz is left in content/quizzes.json; normal post today")
        else:
            paths, issues = render_slides(quiz_post, day_dir, date_str)
            if issues:   # never block the day: alert and fall back to the normal post
                Alerts("pipeline").error("quiz_render", f"{quiz_post['quiz_id']}: {issues}", date=date_str)
                shutil.rmtree(day_dir, ignore_errors=True)
                quiz_post = None
            else:
                print(f"[quiz] using {quiz_post['quiz_id']}")
    queued = None
    if quiz_post is None and not args.sample and source in ("queue", "auto"):
        queued = next_item(exclude_date=date_str)
        if queued is None and source == "queue":
            raise RuntimeError("Content queue is empty. Add posts to content_queue/ (or set CONTENT_SOURCE=api).")
        if queued is not None:
            print(f"[queue] using {queued['queue_id']} ({len(remaining(date_str)) - 1} left after this one)")

    post = quiz_post
    tried = set()
    for attempt in range(1, MAX_RENDER_ATTEMPTS + 1 if quiz_post is None else 1):
        if args.sample:
            post = json.load(open(ROOT / "agent_v2" / "fixtures" / "sample_post.json", encoding="utf-8"))
        elif queued is not None:
            post = queued
        else:
            post = generate_post(topic, hook_key, segment)
        paths, issues = render_slides(post, day_dir, date_str, theme=theme)
        if not issues:
            break
        print(f"[qa] attempt {attempt} failed: {issues}")
        shutil.rmtree(day_dir, ignore_errors=True)
        if queued is not None:   # a broken queued post is skipped; try the next one in the queue
            tried.add(queued["queue_id"])
            queued = next_item(exclude_date=date_str, skip=tried)
            if queued is None:
                break
            print(f"[queue] layout failed, switching to {queued['queue_id']}")
    if issues:
        raise RuntimeError(f"Quality gate failed after {MAX_RENDER_ATTEMPTS} attempts: {issues}")

    rel = [str(Path(p).relative_to(ROOT)) for p in paths]
    if quiz_post is not None:   # no Reel on quiz days (it would give the answer away); no render experiments
        variants, ran = {}, []
    else:
        variants, ran = render_variants(post, date_str)
    reel_rel, reel_audio, reel_error, hook_card = None, None, None, None
    if variants.get("reel_opening") == "kinetic_hook":
        try:
            from .reel_opening import render_hook_card
            hook_card, card_issues = render_hook_card(post["slides"][0], day_dir / f"{date_str}-hook.jpg", theme)
            if card_issues:
                raise RuntimeError(f"hook card QA failed: {card_issues}")
        except Exception as e:   # fall back to the control opening, and record what actually ran
            Alerts("pipeline").error("hook_card", e, date=date_str)
            variants["reel_opening"], hook_card = "slide_zoom", None
    print(f"[pipeline] variants: {variants} (experiments: {ran})")
    try:
        if quiz_post is not None:
            raise _NoReel()
        reel_abs, reel_audio = build_reel(paths, day_dir / "reel.mp4", opening=variants["reel_opening"], hook_card=hook_card)
        reel_rel = str(Path(reel_abs).relative_to(ROOT))
    except _NoReel:
        pass
    except Exception as e:  # a failed Reel must never block the carousel, but it is never silent either
        reel_error = e
    meta = {
        "date": date_str,
        "hook": post.get("hook", hook_key),
        "topic": post.get("topic", topic),
        "segment": post.get("segment", segment),
        "queue_id": post.get("queue_id"),
        "lang": post.get("lang", "en"),
        "series": post.get("series") or post["slides"][0].get("kicker"),
        "hook_score": post.get("hook_score"),
        "translation_en": post.get("translation_en", ""),
        "slides": post["slides"],
        "caption": post["caption"],
        "caption_full": post["caption"] + CAPTION_FOOTER,
        "images": rel,
        "format": "quiz" if quiz_post is not None else "carousel_3",
        "theme": theme,
        "reel": reel_rel,
        "reel_audio": reel_audio,
        "variants": variants,
        "experiments": ran,
        "published": {},
    }
    if quiz_post is not None:
        meta.update(slice="quiz", quiz_id=quiz_post["quiz_id"])
    OUT.mkdir(parents=True, exist_ok=True)
    prev = OUT / f"{date_str}.json"
    if prev.exists():   # a re-run on the same day must remember what was already published
        try:
            meta["published"] = json.load(open(prev, encoding="utf-8")).get("published", {}) or {}
        except (ValueError, OSError):
            pass
    with open(OUT / f"{date_str}.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    if reel_error is not None:
        al = Alerts("pipeline")
        al.error("reel_build", reel_error, date=date_str)
        al.finish(exit=False)   # alert now; the workflow's last step fails the run after the carousel is out
    print(f"Generated {len(rel)} slides for {date_str} (hook={meta['hook']}): {rel}")


if __name__ == "__main__":
    main()
