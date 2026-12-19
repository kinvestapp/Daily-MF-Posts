"""Validate output/<date>/post.json and its images before publishing (schema, compliance, duplicates, sizes).

    python -m src.validate_output [--date YYYY-MM-DD]     # exit 0 = valid
"""
import argparse
import json
import sys

from . import common
from .common import brand_voice, load_history, past_topics, today_ist, validate_images, validate_post


def check(date_str):
    path = common.OUTPUT / date_str / "post.json"
    if not path.exists():
        return None, [f"{path} not found"]
    post = json.loads(path.read_text(encoding="utf-8"))
    limits, _ = brand_voice()
    probs = validate_post(post, limits, past_topics(load_history()))
    probs += validate_images([common.OUTPUT.parent / p for p in post.get("images", [])], post.get("size", "portrait"))
    if len(post.get("images", [])) != len(post.get("slides", [])):
        probs.append("one image per slide is required")
    if not probs:
        from .publish_instagram import full_caption
        if len(full_caption(post)) > 2200:
            probs.append("caption with hashtags and footer is over Instagram's 2,200 characters")
    return post, probs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    a = ap.parse_args(argv)
    _, probs = check(a.date or today_ist())
    if probs:
        print("[validate] INVALID:\n" + "\n".join(f"- {p}" for p in probs))
        return 1
    print("[validate] post and images are valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
