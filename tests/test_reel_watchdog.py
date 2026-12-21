"""Reel delivery: URL upload with direct-upload fallback, and the watchdog that verifies on Instagram."""
import datetime
import json

import pytest

import publish_v2
from agent_v2 import alerts, reel_watchdog as rw

UTC = datetime.timezone.utc
CAP = "Three ways to start a SIP\n\n#mutualfunds"


# ---------------------------------------------------------------- send_reel
def test_send_reel_prefers_the_public_url(monkeypatch):
    monkeypatch.setattr(publish_v2, "public_reel_url", lambda p: "https://cdn/x.mp4")
    monkeypatch.setattr(publish_v2, "upload_reel_url", lambda ig, t, url, cap: f"URL:{url}")
    monkeypatch.setattr(publish_v2, "upload_reel", lambda *a: pytest.fail("direct upload used"))
    assert publish_v2.send_reel("ig", "t", "r.mp4", "c") == "URL:https://cdn/x.mp4"


def test_send_reel_falls_back_to_the_direct_upload(monkeypatch):
    def bad(*a):
        raise RuntimeError("fetch failed")
    monkeypatch.setattr(publish_v2, "public_reel_url", lambda p: "https://cdn/x.mp4")
    monkeypatch.setattr(publish_v2, "upload_reel_url", bad)
    monkeypatch.setattr(publish_v2, "upload_reel", lambda *a: "DIRECT")
    assert publish_v2.send_reel("ig", "t", "r.mp4", "c") == "DIRECT"


def test_send_reel_reports_both_failures(monkeypatch):
    def bad(*a):
        raise RuntimeError("ProcessingFailedError")
    monkeypatch.setattr(publish_v2, "public_reel_url", lambda p: None)
    monkeypatch.setattr(publish_v2, "upload_reel", bad)
    with pytest.raises(RuntimeError, match="no public URL.*ProcessingFailedError"):
        publish_v2.send_reel("ig", "t", "r.mp4", "c")


def test_public_url_only_inside_actions():
    assert publish_v2.public_reel_url("README.md", env={}) is None


def test_public_url_points_at_a_pushed_commit_holding_the_file():
    url = publish_v2.public_reel_url(str(publish_v2.ROOT / "README.md"),
                                     env={"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "o/r"})
    # README.md is tracked; the URL exists when HEAD is on a remote branch (true in CI and in a pushed clone)
    if url is not None:
        assert url.startswith("https://cdn.jsdelivr.net/gh/o/r@") and url.endswith("/README.md")
    assert publish_v2.public_reel_url(str(publish_v2.ROOT / "not-tracked.mp4"),
                                      env={"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "o/r"}) is None


# ---------------------------------------------------------------- watchdog
@pytest.fixture
def wd(tmp_path, monkeypatch):
    monkeypatch.setattr(rw, "ROOT", tmp_path)
    monkeypatch.setattr(alerts, "ERRORS", tmp_path / "errors.jsonl")
    monkeypatch.setattr(alerts, "RUN_MARKER", tmp_path / "marker")
    for k, v in {"META_ACCESS_TOKEN": "t", "META_IG_USER_ID": "ig", "AGENT_PAUSED": "", "MANUAL_RUN": "",
                 "FLAG_REEL_EVENING_SLOT": "1"}.items():
        monkeypatch.setenv(k, v)
    (tmp_path / "public" / "posts_v2" / "2026-12-21").mkdir(parents=True)
    (tmp_path / "public" / "posts_v2" / "2026-12-21" / "reel.mp4").write_bytes(b"x")
    return tmp_path


def _post(root, slot="morning", **pub):
    m = {"date": "2026-12-21", "caption_full": CAP, "images": [], "reel": "public/posts_v2/2026-12-21/reel.mp4",
         "variants": {"reel_slot": slot},
         "published": {"instagram_media_id": "C1", "instagram_published_at": "2026-12-21T02:30:00Z", **pub}}
    (root / "public" / "posts_v2" / "2026-12-21.json").write_text(json.dumps(m))


def _pub(root):
    return json.loads((root / "public" / "posts_v2" / "2026-12-21.json").read_text())["published"]


class _R:
    def __init__(self, d):
        self.d = d

    def json(self):
        return self.d


def ig(media=(), by_id=None):
    """Fake Graph API GET: the account's media list, and single-media lookups."""
    def get(url, params=None, timeout=None):
        if url.endswith("/ig/media"):
            return _R({"data": list(media)})
        mid = url.rsplit("/", 1)[1]
        return _R((by_id or {}).get(mid, {"error": {"message": "does not exist"}}))
    return get


AT_9 = datetime.datetime(2026, 12, 21, 3, 30, tzinfo=UTC)      # 09:00 IST
REEL = {"id": "R1", "media_product_type": "REELS", "timestamp": "2026-12-21T02:31:00+0000",
        "caption": CAP, "permalink": "https://instagram.com/reel/abc"}


def test_verifies_a_recorded_reel(wd):
    _post(wd, instagram_reel_id="R1")
    out = rw.check("2026-12-21", AT_9, get=ig(by_id={"R1": REEL}), publish=lambda *a: pytest.fail("reposted"))
    assert out == "live" and _pub(wd)["reel_permalink"] == REEL["permalink"]


def test_finds_a_live_reel_a_run_failed_to_record(wd):
    _post(wd)
    out = rw.check("2026-12-21", AT_9, get=ig(media=[REEL]), publish=lambda *a: pytest.fail("duplicate"))
    assert out == "live" and _pub(wd)["instagram_reel_id"] == "R1"


def test_another_days_or_another_posts_reel_does_not_count(wd):
    _post(wd)
    other = [dict(REEL, id="X", timestamp="2026-12-19T14:00:00+0000"), dict(REEL, id="Y", caption="Anjali")]
    out = rw.check("2026-12-21", AT_9, get=ig(media=other), publish=lambda *a: "NEW", commit=lambda *a: None)
    assert out == "repaired" and _pub(wd)["instagram_reel_id"] == "NEW"


def test_repairs_a_missing_reel(wd):
    _post(wd, reel_error="Reel upload failed: ProcessingFailedError")
    sent = []
    out = rw.check("2026-12-21", AT_9, get=ig(), publish=lambda p, c: sent.append(c) or "R9",
                   commit=lambda *a: None)
    p = _pub(wd)
    assert out == "repaired" and sent == [CAP]
    assert p["instagram_reel_id"] == "R9" and p["reel_repaired"] and "reel_error" not in p
    assert p["reel_repair_attempts"] == 1 and p["reel_lateness_min"] > 0


def test_not_due_before_the_grace_period(wd):
    _post(wd)
    early = datetime.datetime(2026, 12, 21, 2, 35, tzinfo=UTC)
    assert rw.check("2026-12-21", early, get=lambda *a, **k: pytest.fail("asked IG")) == "not_due"


def test_evening_reel_is_not_due_in_the_morning(wd):
    _post(wd, slot="evening", reel_scheduled_for="2026-12-21T14:00:00Z")
    assert rw.check("2026-12-21", AT_9, get=lambda *a, **k: pytest.fail("asked IG")) == "not_due"


def test_never_reposts_when_instagram_cannot_be_asked(wd):
    _post(wd)

    def down(*a, **k):
        raise ConnectionError("network")
    assert rw.check("2026-12-21", AT_9, get=down, publish=lambda *a: pytest.fail("posted blind")) == "unknown"
    assert "reel_check" in (wd / "errors.jsonl").read_text()


def test_respects_the_kill_switch(wd, monkeypatch):
    _post(wd)
    monkeypatch.setenv("AGENT_PAUSED", "true")
    assert rw.check("2026-12-21", AT_9, get=ig(), publish=lambda *a: pytest.fail("posted paused")) == "paused"


def test_no_repost_at_night_but_it_alerts(wd):
    _post(wd)
    night = datetime.datetime(2026, 12, 21, 17, 30, tzinfo=UTC)     # 23:00 IST
    assert rw.check("2026-12-21", night, get=ig(), publish=lambda *a: pytest.fail("posted at night")) == "outside_window"
    assert "reel_missing" in (wd / "errors.jsonl").read_text()


def test_gives_up_and_alerts_after_max_repairs(wd):
    _post(wd, reel_repair_attempts=rw.MAX_REPAIRS)
    assert rw.check("2026-12-21", AT_9, get=ig(), publish=lambda *a: pytest.fail("looped")) == "gave_up"
    assert "reel_missing" in (wd / "errors.jsonl").read_text()


def test_failed_repair_alerts(wd):
    _post(wd)

    def bad(*a):
        raise RuntimeError("Reel upload failed")
    assert rw.check("2026-12-21", AT_9, get=ig(), publish=bad, commit=lambda *a: None) == "repair_failed"
    p = _pub(wd)
    assert "instagram_reel_id" not in p and p["reel_repair_attempts"] == 1
    assert "reel_missing" in (wd / "errors.jsonl").read_text()


def test_no_reel_on_quiz_days(wd):
    _post(wd)
    m = json.loads((wd / "public" / "posts_v2" / "2026-12-21.json").read_text())
    m.pop("reel")
    (wd / "public" / "posts_v2" / "2026-12-21.json").write_text(json.dumps(m))
    assert rw.check("2026-12-21", AT_9, get=lambda *a, **k: pytest.fail("asked IG")) == "no_reel"


def test_rebuilds_a_missing_video_from_the_slides(wd, monkeypatch):
    from agent_v2 import reel
    (wd / "public" / "posts_v2" / "2026-12-21" / "reel.mp4").unlink()
    built = {}
    monkeypatch.setattr(reel, "build_reel", lambda slides, out, **k: built.update(out=out, **k))
    meta = {"date": "2026-12-21", "reel": "public/posts_v2/2026-12-21/reel.mp4", "images": ["a.jpg"],
            "reel_audio": "bright-start.m4a", "variants": {"reel_opening": "slide_zoom"}}
    rw.ensure_video(meta)
    assert str(built["out"]).endswith("2026-12-21/reel.mp4") and built["opening"] == "slide_zoom"


def test_clock_runs_the_watchdog_after_each_reel_slot():
    cfg = json.loads((publish_v2.ROOT / "config" / "clock.json").read_text())
    ev = next(e for e in cfg["events"] if e["name"] == "reel-watchdog")
    assert ev["workflow"] == "reel-watchdog.yml" and "20:15" in ev["at"] and "09:00" in ev["at"]


def test_flag_off_means_alert_only(wd, monkeypatch):
    _post(wd)
    monkeypatch.setenv("FLAG_REEL_WATCHDOG", "0")
    assert rw.check("2026-12-21", AT_9, get=ig(), publish=lambda *a: pytest.fail("posted with flag off")) == "off"
    assert "reel_missing" in (wd / "errors.jsonl").read_text()
