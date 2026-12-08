"""Instagram Graph API publishing (carousel or Reel), temporary public hosting, and post-publish notifications."""
from __future__ import annotations

import base64
import json
import os
import time
from datetime import date
from pathlib import Path
from typing import Optional

import requests

from . import config

GRAPH = os.getenv("GRAPH_API_BASE", "https://graph.facebook.com/v21.0")


class PublishError(RuntimeError):
    pass


# ---- temporary public hosting (Meta fetches media from a public HTTPS URL) -------------
def upload_public(path: Path) -> str:
    host = os.getenv("IMAGE_HOST", "github").lower()
    if host == "github":
        return github_raw_url(path)
    if host == "cloudinary" or path.suffix.lower() == ".mp4":
        return _cloudinary(path)
    return _imgbb(path)


def github_raw_url(path: Path) -> str:
    """The workflow commits the slides first; this public repo then serves them over HTTPS."""
    repo = os.environ.get("GITHUB_REPOSITORY", "kinvestapp/Daily-MF-Posts")
    branch = os.environ.get("PUBLISH_BRANCH", "main")
    rel = path.resolve().relative_to(config.ROOT).as_posix()
    url = f"https://raw.githubusercontent.com/{repo}/{branch}/{rel}?v={int(time.time())}"
    for _ in range(24):  # raw CDN can lag a fresh push by a minute or two
        try:
            if requests.head(url, timeout=15).status_code == 200:
                return url
        except requests.RequestException:
            pass
        time.sleep(5)
    raise PublishError(f"not reachable yet: {url}")


def _imgbb(path: Path) -> str:
    key = os.environ["IMGBB_API_KEY"]
    r = requests.post(
        "https://api.imgbb.com/1/upload",
        data={"key": key, "image": base64.b64encode(path.read_bytes()).decode(), "expiration": 86400},
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["data"]["url"]


def _cloudinary(path: Path) -> str:
    cloud, preset = os.environ["CLOUDINARY_CLOUD_NAME"], os.environ["CLOUDINARY_UPLOAD_PRESET"]  # unsigned preset
    kind = "video" if path.suffix.lower() == ".mp4" else "image"
    with path.open("rb") as f:
        r = requests.post(f"https://api.cloudinary.com/v1_1/{cloud}/{kind}/upload",
                          data={"upload_preset": preset, "folder": "kinvest-lens"}, files={"file": f}, timeout=180)
    r.raise_for_status()
    return r.json()["secure_url"]


# ---- Graph API -------------------------------------------------------------
def _call(method: str, path: str, **params) -> dict:
    params["access_token"] = os.environ["META_ACCESS_TOKEN"]
    r = requests.request(method, f"{GRAPH}/{path}", data=params if method == "POST" else None,
                         params=params if method == "GET" else None, timeout=60)
    body = r.json() if r.content else {}
    if r.status_code >= 400 or "error" in body:
        raise PublishError(f"{method} {path}: {body.get('error', body)}")
    return body


def _wait_ready(container_id: str, timeout_s: int = 300) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        status = _call("GET", container_id, fields="status_code,status").get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise PublishError(f"Container {container_id} status {status}")
        time.sleep(5)
    raise PublishError(f"Container {container_id} not ready after {timeout_s}s")


def _publish(creation_id: str) -> dict:
    ig = os.environ["META_IG_USER_ID"]
    media_id = _call("POST", f"{ig}/media_publish", creation_id=creation_id)["id"]
    permalink = _call("GET", media_id, fields="permalink").get("permalink")
    return {"media_id": media_id, "permalink": permalink}


def publish_carousel(images: list[Path], caption: str) -> dict:
    """child containers -> CAROUSEL container -> poll -> media_publish."""
    ig = os.environ["META_IG_USER_ID"]
    children = []
    for img in images:
        url = upload_public(img)
        cid = _call("POST", f"{ig}/media", image_url=url, is_carousel_item="true")["id"]
        _wait_ready(cid, 120)
        children.append(cid)
    parent = _call("POST", f"{ig}/media", media_type="CAROUSEL", children=",".join(children), caption=caption)["id"]
    _wait_ready(parent)
    return _publish(parent)


def publish_reel(video: Path, caption: str, audio_name: Optional[str] = None) -> dict:
    """Reel with the audio baked into the MP4. `audio_name` only renames the original-audio label."""
    ig = os.environ["META_IG_USER_ID"]
    params = {"media_type": "REELS", "video_url": upload_public(video), "caption": caption, "share_to_feed": "true"}
    if audio_name:
        params["audio_name"] = audio_name
    cid = _call("POST", f"{ig}/media", **params)["id"]
    _wait_ready(cid, 600)
    return _publish(cid)


# ---- trending audio suggestion -------------------------------------------
def trending_audio() -> dict:
    """Suggest a track to add by hand in the Instagram app.

    The Graph API does not attach licensed music to carousels. If you have access to an audio-discovery
    endpoint, set IG_AUDIO_ENDPOINT (must return JSON list of {"title","artist"}); otherwise the curated
    list in assets/trending_audio.json is rotated daily. Refresh that file weekly from the Reels audio tab.
    """
    endpoint = os.getenv("IG_AUDIO_ENDPOINT")
    if endpoint:
        try:
            r = requests.get(endpoint, params={"access_token": os.getenv("META_ACCESS_TOKEN", "")}, timeout=20)
            r.raise_for_status()
            items = r.json()
            items = items.get("data", items) if isinstance(items, dict) else items
            if items:
                return {**items[0], "source": "endpoint"}
        except Exception as e:
            print(f"[audio] endpoint failed: {e}; using curated list")
    tracks = json.loads((config.ASSETS_DIR / "trending_audio.json").read_text(encoding="utf-8"))
    return {**tracks[date.today().toordinal() % len(tracks)], "source": "curated"}


# ---- notifications -----------------------------------------------------------
def notify(text: str) -> None:
    print(text)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text.replace("\n", "  \n") + "\n\n")
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if token and chat:
        try:
            requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          data={"chat_id": chat, "text": text, "disable_web_page_preview": "false"}, timeout=20)
        except requests.RequestException as e:
            print(f"[notify] telegram failed: {e}")
    hook = os.getenv("NOTIFY_WEBHOOK_URL")
    if hook:
        try:
            requests.post(hook, json={"text": text}, timeout=20)
        except requests.RequestException as e:
            print(f"[notify] webhook failed: {e}")
