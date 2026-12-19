"""Read-only AMC benchmark (tools/amc_benchmark.py), with the Graph API mocked."""
import io
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import amc_benchmark as ab  # noqa: E402


class Resp:
    def __init__(self, data=None, status=200, content=b""):
        self._data, self.status_code, self.content = data, status, content

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def jpeg():
    b = io.BytesIO()
    Image.new("RGB", (1080, 1350), "white").save(b, "JPEG")
    return b.getvalue()


class Session:
    def __init__(self):
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, params, headers))
        if url.startswith("https://img"):
            return Resp(content=jpeg())
        if "(gone)" in params["fields"]:
            return Resp({"error": {"message": "Invalid user id", "code": 110}}, 400)
        return Resp({"business_discovery": {
            "username": "amc1", "name": "AMC One", "followers_count": 10000, "media_count": 2,
            "media": {"data": [
                {"id": "1", "caption": "Start small", "media_type": "VIDEO", "media_product_type": "REELS",
                 "like_count": 100, "comments_count": 5, "timestamp": "2026-12-10T10:00:00+0000",
                 "permalink": "https://p/1", "thumbnail_url": "https://img/1"},
                {"id": "2", "caption": "Five SIP myths", "media_type": "CAROUSEL_ALBUM",
                 "media_product_type": "FEED", "like_count": 40, "comments_count": 0,
                 "timestamp": "2026-12-17T10:00:00+0000", "permalink": "https://p/2", "media_url": "https://img/2"},
            ]}}})


def test_handles_are_parsed_from_the_owner_list():
    hs = ab.load_handles()
    assert len(hs) == 38 and {"amc": "Kotak Mutual Fund", "handle": "kotakmf"} in hs
    assert all("/" not in h["handle"] and h["handle"] for h in hs)


def test_run_reads_accounts_records_failures_and_never_puts_the_token_in_a_url(tmp_path, monkeypatch):
    monkeypatch.setenv("META_ACCESS_TOKEN", "SECRET")
    monkeypatch.setenv("META_IG_USER_ID", "999")
    monkeypatch.setattr(ab, "load_handles", lambda: [{"amc": "A", "handle": "amc1"}, {"amc": "B", "handle": "gone"}])
    monkeypatch.setattr(ab.time, "sleep", lambda s: None)
    s = Session()
    res = ab.run(posts=10, thumbs=1, date="2026-12-19", out=tmp_path, session=s)
    assert [a["handle"] for a in res["accounts"]] == ["amc1"] and res["errors"][0]["handle"] == "gone"
    acc = res["accounts"][0]
    assert [p["kind"] for p in acc["posts"]] == ["reel", "carousel"]
    assert acc["posts"][0]["score"] == 11.0                       # (100 + 2 x 5) per 1,000 followers
    assert acc["summary"]["mix"] == {"carousel": 1, "reel": 1} and acc["summary"]["posts_per_week"] == 1.0
    assert (tmp_path / "2026-12-19" / "thumbs" / "amc1_1_reel.jpg").exists()
    for url, params, headers in s.calls:
        assert "SECRET" not in url and "SECRET" not in json.dumps(params or {})
    assert any(h and h.get("Authorization") == "Bearer SECRET" for _, _, h in s.calls)
    saved = json.loads((tmp_path / "2026-12-19.json").read_text())
    assert "SECRET" not in json.dumps(saved) and "_img" not in json.dumps(saved)
