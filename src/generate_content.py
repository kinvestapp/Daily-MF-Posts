"""Generate one original post: topic, caption, hashtags, image prompts and slides (Anthropic API), validate it
against the brand voice and the compliance linters, and render the images into output/<date>/.

    python -m src.generate_content [--date YYYY-MM-DD]

Uses agent_v2.llm, so every call is logged in data/api_usage.jsonl and stops at the monthly budget cap
(MONTHLY_BUDGET_USD, default $6) and the per-run call cap. Writes output/<date>/post.json.
Exit code 0 = a valid post was written; 1 = no valid post (nothing to publish).
"""
import argparse
import json
import re
import sys

from agent_v2 import llm
from agent_v2.flags import is_paused, pause_reason

from . import common
from .common import brand_voice, load_history, past_topics, redact, today_ist, validate_post
from .render_image import render_post

MAX_ATTEMPTS = 2
SCHEMA = """Return ONLY a JSON object, no prose, no code fences:
{
  "topic": "short topic, 5 to 120 characters, new compared with the list of used topics",
  "slides": [{"headline": "max 90 characters", "body": "max 160 characters, may be empty"}],
  "image_prompts": ["one illustration note per slide (kept for the record; text on images is drawn by code)"],
  "caption": "hook line, one useful takeaway, a question or call to action; no hashtags here; max 1500 characters",
  "hashtags": ["#Tag", "..."]
}"""


def build_prompt(brief, limits, topics):
    system = (
        "You write one Instagram post for an AMFI-registered Mutual Fund Distributor in Chennai. Follow the brand "
        "brief exactly. Education only: never name a fund, AMC or scheme; never recommend, rank, buy, sell or pick "
        "funds; never mention returns, percentages, CAGR, NAV, past performance or projections; contributions-only "
        "number examples must include the words 'For illustration only'; no urgency, fear, greed, testimonials, "
        "invented statistics, tax topics, or em/en dashes.\n\nBRAND BRIEF:\n" + brief)
    used = "\n".join(f"- {t}" for t in topics[-80:]) or "- (none yet)"
    user = (f"Topics already used (do not repeat or closely paraphrase any):\n{used}\n\n"
            f"Write one new post with 1 to {limits.get('max_slides', 5)} slides and "
            f"{limits.get('min_hashtags', 3)} to {limits.get('max_hashtags', 8)} hashtags.\n\n{SCHEMA}")
    return system, user


def parse_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        raise ValueError("no JSON object in the reply")
    return json.loads(m.group(0))


def generate(date_str, call=None):
    """Returns (post dict, problems of the last attempt)."""
    call = call or llm.call
    limits, brief = brand_voice()
    topics = past_topics(load_history())
    system, user = build_prompt(brief, limits, topics)
    messages = [{"role": "user", "content": user}]
    post, probs = None, ["not attempted"]
    for attempt in range(1, MAX_ATTEMPTS + 1):
        text = call(llm.WRITER_MODELS, system, messages, 1500, "autopilot_post")
        try:
            post = parse_json(text)
            probs = validate_post(post, limits, topics)
        except (ValueError, json.JSONDecodeError) as e:
            post, probs = None, [f"invalid JSON: {e}"]
        if not probs:
            break
        print(f"[generate] attempt {attempt} rejected: {probs}")
        messages += [{"role": "assistant", "content": text},
                     {"role": "user", "content": "Rewrite the whole JSON and fix these problems: " + "; ".join(probs)}]
    if probs:
        return None, probs
    post["date"] = date_str
    post["size"] = limits.get("image_size", "portrait")
    return post, []


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    a = ap.parse_args(argv)
    if is_paused():
        print(f"[generate] PAUSED ({pause_reason()}): nothing generated")
        return 1
    date_str = a.date or today_ist()
    try:
        post, probs = generate(date_str)
    except llm.BudgetExceeded as e:
        print(f"[generate] {e}: nothing generated")
        return 1
    except Exception as e:
        print(f"[generate] failed: {redact(e)}")
        return 1
    if not post:
        print(f"[generate] no valid post after {MAX_ATTEMPTS} attempts: {probs}")
        return 1
    out = common.OUTPUT / date_str
    out.mkdir(parents=True, exist_ok=True)
    images = render_post(post, out, post["size"])
    post["images"] = [str(p.relative_to(common.OUTPUT.parent)) for p in images]
    (out / "post.json").write_text(json.dumps(post, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[generate] {post['topic']!r}: {len(images)} image(s) in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
