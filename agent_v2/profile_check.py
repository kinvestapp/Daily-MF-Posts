"""Profile home-page disclosure check (SEBI social-media disclosure: registered name + ARN on the profile).

Before publishing, read the Instagram profile (name, username, biography, website) and the Facebook Page
(name, about, description, website) and confirm both show the registered name from
config/profile_disclosure.json and the ARN. If either does not, publishing stops for this run and the owner
is emailed through an `agent-alert` issue (agent_v2/alerts.py). Behind flag profile_disclosure_check (off).

Fails closed: an API error, a missing credential or an unset registered name all block publishing while the
flag is on. Reads only fields the existing token already has (instagram_basic, pages_read_engagement).
"""
import json
import os
import re
from pathlib import Path

from . import meta
from .flags import ROOT, flag

CONFIG = ROOT / "config" / "profile_disclosure.json"
IG_FIELDS = ("name", "username", "biography", "website")
FB_FIELDS = ("name", "about", "description", "website")


def config(path=None):
    try:
        return json.loads(Path(path or CONFIG).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def missing(profile_text, registered_name, arn="ARN-366802"):
    """What the profile text lacks: [] when both the registered name and the ARN are shown."""
    out = []
    text = _norm(profile_text)
    if not registered_name:
        out.append("registered name is not configured (config/profile_disclosure.json)")
    elif _norm(registered_name) not in text:
        out.append(f"registered name {registered_name!r} not shown")
    digits = re.sub(r"\D", "", arn)
    if not re.search(rf"\barn\s*[-:.]?\s*{digits}\b", text):
        out.append(f"{arn} not shown")
    return out


def _fields(obj_id, token, fields):
    """Fetch fields one by one so a field Meta no longer offers does not hide the others."""
    out = {}
    for f in fields:
        try:
            out[f] = meta.get(obj_id, token, fields=f).get(f)
        except meta.GraphError as e:
            if not e.unsupported:
                raise
    return out


def fetch(token, ig_id=None, page_id=None):
    """{"instagram": text, "facebook": text} for the platforms with an id."""
    out = {}
    if ig_id:
        out["instagram"] = " | ".join(str(v) for v in _fields(ig_id, token, IG_FIELDS).values() if v)
    if page_id:
        ptoken = meta.page_token(page_id, token)
        out["facebook"] = " | ".join(str(v) for v in _fields(page_id, ptoken, FB_FIELDS).values() if v)
    return out


def problems(texts, cfg=None):
    cfg = cfg if cfg is not None else config()
    out = []
    for platform, text in texts.items():
        out += [f"{platform}: {m}" for m in missing(text, cfg.get("registered_name"), cfg.get("arn", "ARN-366802"))]
    return out


def ok_to_publish(alerts, fetcher=None):
    """True when publishing may go ahead. With the flag off this is always True and makes no API call."""
    if not flag("profile_disclosure_check", False):
        return True
    try:
        token = os.environ["META_ACCESS_TOKEN"]
        ig_id = os.environ.get("META_IG_USER_ID")
        page_id = os.environ.get("META_PAGE_ID")
        if not ig_id:
            raise RuntimeError("META_IG_USER_ID is not set")
        texts = (fetcher or fetch)(token, ig_id, page_id)
        probs = problems(texts)
    except Exception as e:   # fail closed: an unverified profile does not publish
        probs = [f"could not read the profile: {e}"]
    if probs:
        alerts.error("profile_disclosure",
                     "Publishing stopped: the profile home page must show the registered name and ARN "
                     "(SEBI social-media disclosure). " + "; ".join(probs))
        print("[profile_check] BLOCKED: " + "; ".join(probs))
        return False
    print("[profile_check] registered name and ARN shown on every checked profile")
    return True
