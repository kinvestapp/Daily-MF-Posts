"""Shared paths, brand-voice limits, post-history ledger, validation and secret redaction for the autopilot."""
import datetime
import json
import os
import re
from pathlib import Path

import yaml

from agent_v2 import compliance, fund_rules

ROOT = Path(__file__).resolve().parent.parent
BRAND_VOICE = ROOT / "config" / "brand_voice.md"
HISTORY = ROOT / "data" / "post_history.json"
OUTPUT = ROOT / "output"
PUBLIC = ROOT / "public" / "autopilot"
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
SIZES = {"portrait": (1080, 1350), "square": (1080, 1080)}
FOOTER = f"{fund_rules.FOOTER} | {fund_rules.DISCLAIMER}"
SECRET_ENV = ("IG_ACCESS_TOKEN", "META_ACCESS_TOKEN", "ANTHROPIC_API_KEY", "META_APP_SECRET")


def today_ist():
    return datetime.datetime.now(IST).date().isoformat()


def brand_voice(path=None):
    """(limits dict from the front matter, prose brief)."""
    text = Path(path or BRAND_VOICE).read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
    if not m:
        raise ValueError("config/brand_voice.md needs a --- front matter block with the limits")
    return yaml.safe_load(m.group(1)) or {}, m.group(2).strip()


def load_history(path=None):
    p = Path(path or HISTORY)
    if not p.exists():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("data/post_history.json must be a JSON list")
    return data


def save_history(entries, path=None):
    p = Path(path or HISTORY)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _words(s):
    stop = {"a", "an", "the", "and", "or", "of", "to", "in", "for", "on", "your", "you", "with", "how", "what", "why", "is"}
    return {w for w in re.findall(r"[a-z0-9]+", str(s).lower()) if w not in stop}


def similar(a, b):
    """Jaccard similarity of topic words (0..1)."""
    wa, wb = _words(a), _words(b)
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0


def past_topics(history=None):
    """Topics already used: the autopilot ledger plus every daily-pipeline post (public/posts_v2)."""
    topics = [e.get("topic") for e in (history if history is not None else load_history())
              if e.get("status") in ("published", "unknown_timeout")]
    for f in sorted((ROOT / "public" / "posts_v2").glob("*.json")):
        try:
            t = json.loads(f.read_text(encoding="utf-8")).get("topic")
        except (OSError, ValueError):
            continue
        if t:
            topics.append(t)
    return [t for t in topics if t]


def is_duplicate(topic, topics, threshold=0.6):
    return any(similar(topic, t) >= threshold for t in topics)


def redact(text):
    """Remove any secret value (and any access_token=... in a URL) from text before it is printed or stored."""
    s = str(text)
    for name in SECRET_ENV:
        v = os.environ.get(name)
        if v and len(v) > 6:
            s = s.replace(v, "***")
    return re.sub(r"(access_token=)[^&\s\"']+", r"\1***", s)


# ---------------------------------------------------------------- validation
HASHTAG = re.compile(r"^#[A-Za-z0-9_]{2,40}$")


def validate_post(post, limits=None, topics=None):
    """Problems with a generated post dict (empty list = valid)."""
    limits = limits if limits is not None else brand_voice()[0]
    probs = []
    for key, typ in (("topic", str), ("caption", str), ("hashtags", list), ("image_prompts", list), ("slides", list)):
        if not isinstance(post.get(key), typ):
            probs.append(f"{key} missing or not a {typ.__name__}")
    if probs:
        return probs
    if not 5 <= len(post["topic"]) <= 140:
        probs.append("topic length out of range")
    if len(post["caption"]) > limits.get("max_caption_chars", 1800):
        probs.append("caption too long")
    tags = post["hashtags"]
    if not limits.get("min_hashtags", 3) <= len(tags) <= limits.get("max_hashtags", 8):
        probs.append(f"{len(tags)} hashtags (allowed {limits.get('min_hashtags', 3)} to {limits.get('max_hashtags', 8)})")
    probs += [f"bad hashtag {t!r}" for t in tags if not isinstance(t, str) or not HASHTAG.match(t)]
    if len(set(t.lower() for t in tags if isinstance(t, str))) != len(tags):
        probs.append("duplicate hashtags")
    slides = post["slides"]
    if not 1 <= len(slides) <= limits.get("max_slides", 5):
        probs.append(f"{len(slides)} slides (allowed 1 to {limits.get('max_slides', 5)})")
    for i, s in enumerate(slides):
        if not isinstance(s, dict) or not str(s.get("headline", "")).strip():
            probs.append(f"slide {i + 1} has no headline")
        elif len(s["headline"]) > 90 or len(str(s.get("body", ""))) > 160:
            probs.append(f"slide {i + 1} text too long for the image")
    if len(post["image_prompts"]) != len(slides):
        probs.append("one image prompt per slide is required")
    text = "\n".join([post["topic"], post["caption"], " ".join(map(str, tags))]
                     + [f"{s.get('headline', '')}\n{s.get('body', '')}" for s in slides if isinstance(s, dict)])
    probs += [f"banned: {p}" for p in compliance.lint_text(text)]
    probs += fund_rules.lint_all(text)
    if compliance.NUMBER_EXAMPLE.search(text) and not compliance.ILLUSTRATION.search(text):
        probs.append("number example without 'For illustration only'")
    low = text.lower()
    probs += [f"forbidden phrase: {p!r}" for p in limits.get("forbidden_phrases", []) if p.lower() in low]
    if topics is not None and is_duplicate(post["topic"], topics):
        probs.append("topic too close to one already posted")
    return probs


def validate_images(paths, size_name="portrait"):
    from PIL import Image
    want = SIZES[size_name]
    probs = []
    if not paths:
        return ["no images"]
    for p in paths:
        p = Path(p)
        if not p.exists():
            probs.append(f"{p.name}: missing")
            continue
        if p.stat().st_size > 8 * 1024 * 1024:
            probs.append(f"{p.name}: over 8 MB")
        with Image.open(p) as im:
            if im.size not in SIZES.values():
                probs.append(f"{p.name}: {im.size[0]}x{im.size[1]} is not 1080x1350 or 1080x1080")
            elif im.size != want:
                probs.append(f"{p.name}: {im.size[0]}x{im.size[1]}, expected {want[0]}x{want[1]}")
            if im.format not in ("JPEG", "PNG"):
                probs.append(f"{p.name}: format {im.format} is not JPEG or PNG")
    return probs
