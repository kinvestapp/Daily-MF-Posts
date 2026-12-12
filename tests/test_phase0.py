"""Phase 0: measurement fixes (Facebook insights, follower split, publish timing, no silent failures, kill switch)."""
import datetime
import json

import pytest

from agent_v2 import alerts, flags, insights
from agent_v2 import meta as graph

UTC = datetime.timezone.utc


def unsupported(msg="(#100) Invalid metric"):
    return graph.GraphError(400, {"error": {"code": 100, "message": msg, "type": "OAuthException"}})


def denied():
    return graph.GraphError(400, {"error": {"code": 10, "message": "(#10) Application does not have permission",
                                            "type": "OAuthException"}})


@pytest.fixture
def al(tmp_path, monkeypatch):
    monkeypatch.setattr(alerts, "RUN_MARKER", tmp_path / "marker")
    return alerts.Alerts("test", path=tmp_path / "errors.jsonl")


@pytest.fixture
def caps(tmp_path):
    return insights.Capabilities(tmp_path / "caps.json", today=datetime.date(2026, 12, 12))


@pytest.fixture(autouse=True)
def fresh_page_tokens():
    graph._page_tokens.clear()


# ---------------------------------------------------------------- Facebook
def test_fb_stats_uses_page_token_and_logs_fb_metrics(monkeypatch, al, caps):
    calls = []

    def fake_get(path, token, **params):
        calls.append((path, token, params))
        if path == "PAGE":
            assert token == "SYSTEM"
            return {"access_token": "PAGETOKEN"}
        assert token == "PAGETOKEN", "page post data must be read with the Page token"
        if path == "PAGE_POST":
            return {"reactions": {"summary": {"total_count": 4}}, "comments": {"summary": {"total_count": 1}},
                    "shares": {"count": 2}}
        metric = params["metric"]
        if metric == "post_total_media_view_unique":
            raise unsupported()
        if metric == "post_impressions_unique":
            return {"data": [{"name": metric, "values": [{"value": 40}]}]}
        if metric == "post_impressions_fan_unique":
            return {"data": [{"name": metric, "values": [{"value": 15}]}]}
        return {"data": [{"name": metric, "values": [{"value": 1}]}]}

    monkeypatch.setattr(graph, "get", fake_get)
    out = insights.fb_stats("PAGE_POST", "PAGE", "SYSTEM", caps, al)
    assert out["fb_reactions"] == 4 and out["fb_comments"] == 1 and out["fb_shares"] == 2
    assert out["fb_reach"] == 40 and out["fb_metric_source"]["fb_reach"] == "post_impressions_unique"
    assert out["fb_reach_non_followers"] == 25
    assert not caps.usable("fb_post", "post_total_media_view_unique")     # remembered, not retried every run
    rows = [json.loads(x) for x in al.path.read_text().splitlines()]
    assert any(r["key"] == "unsupported:fb_post:post_total_media_view_unique" for r in rows)


def test_fb_permission_error_is_logged_and_alerted(monkeypatch, al, caps):
    def fake_get(path, token, **params):
        raise denied()

    monkeypatch.setattr(graph, "get", fake_get)
    assert insights.fb_stats("PAGE_POST", "PAGE", "SYSTEM", caps, al) == {}
    assert al.fresh and al.fresh[0]["key"] == "fb:page_token"
    with pytest.raises(SystemExit):
        al.finish()


def test_due_snapshots_include_facebook_and_mark_backfill(tmp_path):
    posts = tmp_path / "posts"
    posts.mkdir()
    (posts / "2026-11-29.json").write_text(json.dumps({
        "date": "2026-11-29", "hook": "belonging", "lang": "en",
        "published": {"instagram_media_id": "IG1", "facebook_post_id": "PAGE_1", "instagram_reel_id": "R1",
                      "published_at": "2026-11-29T10:46:10Z"}}))
    metrics = tmp_path / "metrics.jsonl"
    metrics.write_text(json.dumps({"media_id": "IG1", "window": "24h"}) + "\n")
    now = datetime.datetime(2026, 12, 12, 6, 0, tzinfo=UTC)
    due = list(insights.due_snapshots(now, posts, metrics))
    keys = {(d[2], d[1]) for d in due}
    assert ("PAGE_1", "24h") in keys and ("PAGE_1", "7d") in keys
    assert ("IG1", "24h") not in keys
    meta, window, mid, kind, platform, ts, age = next(d for d in due if d[2] == "PAGE_1" and d[1] == "24h")
    row = insights.snapshot_row(meta, window, mid, kind, platform, ts, age, {"fb_reach": 3}, now)
    assert row["platform"] == "facebook" and row["backfill"] is True and row["age_hours"] > 300
    assert "score" not in row


# ---------------------------------------------------------------- Instagram
def test_ig_insights_isolates_unsupported_metric_and_splits_reach(monkeypatch, al, caps):
    def fake_get(path, token, **params):
        metric = params["metric"]
        if params.get("breakdown") == "follow_type":
            return {"data": [{"name": "reach", "total_value": {"value": 23, "breakdowns": [{
                "dimension_keys": ["follow_type"],
                "results": [{"dimension_values": ["FOLLOWER"], "value": 3},
                            {"dimension_values": ["NON_FOLLOWER"], "value": 20}]}]}}]}
        if "," in metric:
            raise unsupported("(#100) metric[8] must be one of the following values")
        if metric == "profile_visits":
            raise unsupported()
        return {"data": [{"name": metric, "values": [{"value": 7}]}]}

    monkeypatch.setattr(graph, "get", fake_get)
    out = insights.ig_insights("R1", "TOK", "reel", caps, al)
    assert out["reach"] == 7 and "profile_visits" not in out
    assert out["reach_followers"] == 3 and out["reach_non_followers"] == 20
    assert not caps.usable("ig_reel", "profile_visits")
    assert any(r["key"] == "unsupported:ig_reel:profile_visits" for r in al.fresh)


def test_ig_permission_error_is_not_mistaken_for_unsupported(monkeypatch, al, caps):
    monkeypatch.setattr(graph, "get", lambda *a, **k: (_ for _ in ()).throw(denied()))
    assert insights.ig_insights("M", "TOK", "carousel", caps, al) == {}
    assert al.fresh[0]["key"] == "ig_carousel:insights"
    assert caps.usable("ig_carousel", "reach")


def test_account_day_row_splits_followers(monkeypatch, al, caps, tmp_path):
    def fake_get(path, token, **params):
        if path == "PAGE":
            return {"access_token": "PT"}
        if params.get("fields") == "followers_count":
            return {"followers_count": 120}
        if params.get("breakdown") == "follow_type":
            assert params["since"] < params["until"]
            return {"data": [{"name": "reach", "total_value": {"value": 50, "breakdowns": [{"results": [
                {"dimension_values": ["FOLLOWER"], "value": 10}, {"dimension_values": ["NON_FOLLOWER"], "value": 40}]}]}}]}
        return {"data": [{"name": params.get("metric"), "total_value": {"value": 2}}]}

    monkeypatch.setattr(graph, "get", fake_get)
    path = tmp_path / "acct.jsonl"
    rows = insights.collect_account("TOK", "IG", "PAGE", caps, al, today=datetime.date(2026, 12, 12), path=path)
    assert len(rows) == 2 * insights.ACCOUNT_LOOKBACK_DAYS
    ig = next(r for r in rows if r["platform"] == "instagram")
    assert ig["metrics"]["reach_non_followers"] == 40 and ig["metrics"]["reach"] == 50
    again = insights.collect_account("TOK", "IG", "PAGE", caps, al, today=datetime.date(2026, 12, 12), path=path)
    assert again == []   # each day is logged once


def test_capability_is_reprobed_after_30_days(tmp_path):
    c = insights.Capabilities(tmp_path / "c.json", today=datetime.date(2026, 12, 12))
    c.mark("ig_reel", "reels_skip_rate", False, "bad")
    c.save()
    assert not insights.Capabilities(tmp_path / "c.json", today=datetime.date(2027, 1, 1)).usable("ig_reel", "reels_skip_rate")
    assert insights.Capabilities(tmp_path / "c.json", today=datetime.date(2027, 1, 12)).usable("ig_reel", "reels_skip_rate")


# ---------------------------------------------------------------- alerts
def test_alerts_dedupe_within_a_week(al):
    assert al.error("k", RuntimeError("boom")) is True
    second = alerts.Alerts("test", path=al.path)
    assert second.error("k", "boom again") is False     # logged, not re-alerted
    assert second.finish(exit=False) == 0
    assert len(al.path.read_text().splitlines()) == 2


def test_run_marker_fails_final_step(al, monkeypatch):
    al.error("x", "bad")
    assert al.finish(exit=False) == 1
    with pytest.raises(SystemExit):
        alerts.check_run()


def test_graph_error_classification():
    assert unsupported().unsupported
    assert not denied().unsupported
    assert not graph.GraphError(400, {"error": {"code": 100, "message": "Requires pages_read_engagement permission"}}).unsupported


# ---------------------------------------------------------------- publish timing
def test_wait_for_schedule_and_lateness():
    import publish_v2
    slept = []
    now = datetime.datetime(2026, 12, 13, 2, 15, tzinfo=UTC)
    waited = publish_v2.wait_for_schedule("2026-12-13T02:30:00Z", now=now, sleep=slept.append)
    assert waited == 15.0 and slept == [900.0]
    assert publish_v2.wait_for_schedule("2026-12-13T02:30:00Z", now=now + datetime.timedelta(hours=1), sleep=slept.append) == 0
    assert publish_v2.wait_for_schedule("", now=now, sleep=slept.append) == 0
    assert publish_v2.lateness_min("2026-12-13T02:30:00Z", "2026-12-13T02:31:30Z") == 1.5


def test_publish_window_is_ist():
    import publish_v2
    assert publish_v2.in_publish_window(datetime.datetime(2026, 12, 13, 8, 0, tzinfo=flags.IST))
    assert not publish_v2.in_publish_window(datetime.datetime(2026, 12, 13, 23, 30, tzinfo=flags.IST))
    assert not publish_v2.in_publish_window(datetime.datetime(2026, 12, 13, 2, 0, tzinfo=flags.IST))


def test_kill_switch(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENT_PAUSED", raising=False)
    assert not flags.is_paused(tmp_path)
    monkeypatch.setenv("AGENT_PAUSED", "true")
    assert flags.is_paused(tmp_path)
    monkeypatch.setenv("AGENT_PAUSED", "")
    (tmp_path / "PAUSE").write_text("")
    assert flags.is_paused(tmp_path) and "PAUSE" in flags.pause_reason(tmp_path)


def test_publish_does_nothing_when_paused(monkeypatch):
    import publish_v2
    monkeypatch.setenv("AGENT_PAUSED", "1")
    monkeypatch.setattr(publish_v2.requests, "post", lambda *a, **k: pytest.fail("published while paused"))
    publish_v2.main()


def test_feature_flag_env_override(tmp_path, monkeypatch):
    f = tmp_path / "flags.json"
    f.write_text(json.dumps({"x": True}))
    assert flags.flag("x", path=f)
    monkeypatch.setenv("FLAG_X", "0")
    assert not flags.flag("x", path=f)


def test_ist_date_differs_from_utc_late_evening():
    ts = flags.parse_ts("2026-12-01T19:46:25Z")
    assert ts.astimezone(flags.IST).date().isoformat() == "2026-12-02"


# ---------------------------------------------------------------- clock
def test_clock_fires_each_event_once_across_links():
    from tools import clock
    cfg = {"events": [
        {"name": "post", "workflow": "p.yml", "at": ["08:00"], "lead_min": 20, "scheduled_for": True, "inputs": {"publish": "true"}},
        {"name": "c", "workflow": "c.yml", "at": ["08:30", "22:00"]},
        {"name": "weekly", "workflow": "w.yml", "at": ["16:30"], "days": ["sun"]}]}
    t0 = datetime.datetime(2026, 12, 12, 18, 0, tzinfo=UTC)     # Sat 23:30 IST
    fired = []
    start = t0
    for _ in range(8):                                           # 8 links of 5.5 h = 44 h
        end = start + datetime.timedelta(hours=5.5)
        fired += clock.occurrences(cfg, start, end)
        start = end
    names = [(f[1]["name"], f[2].astimezone(clock.IST).strftime("%a %H:%M")) for f in fired]
    assert names.count(("post", "Sun 08:00")) == 1 and names.count(("post", "Mon 08:00")) == 1
    assert ("weekly", "Sun 16:30") in names and not any(n == "weekly" and d.startswith("Mon") for n, d in names)
    post = next(f for f in fired if f[1]["name"] == "post")
    assert post[0] == post[2] - datetime.timedelta(minutes=20)
    inputs = clock.event_inputs(post[1], post[2])
    assert inputs == {"publish": "true", "scheduled_for": "2026-12-13T02:30:00Z"}


def test_clock_config_is_valid():
    from tools import clock
    cfg = json.loads(clock.CONFIG.read_text())
    wf = {p.name for p in (clock.ROOT / ".github" / "workflows").glob("*.yml")}
    for ev in cfg["events"]:
        assert ev["workflow"] in wf, ev
        for hhmm in ev["at"]:
            h, m = map(int, hhmm.split(":"))
            assert 0 <= h < 24 and 0 <= m < 60
    assert float(cfg["link_hours"]) * 60 < 350 - 20      # finishes inside the job timeout


def test_clock_catch_up_fires_missed_post_once_on_a_fresh_chain():
    from tools import clock
    cfg = {"events": [{"name": "post", "workflow": "p.yml", "at": ["08:00"], "lead_min": 20, "scheduled_for": True,
                       "catch_up_hours": 14},
                      {"name": "c", "workflow": "c.yml", "at": ["08:30"]}]}
    now = datetime.datetime(2026, 12, 12, 9, 30, tzinfo=UTC)          # 15:00 IST, post was due 08:00 IST
    start = now - datetime.timedelta(minutes=5)
    cu = clock.catch_ups(cfg, now, start)
    assert len(cu) == 1 and cu[0][1]["name"] == "post"
    assert cu[0][2] == datetime.datetime(2026, 12, 12, 2, 30, tzinfo=UTC)
    late = datetime.datetime(2026, 12, 12, 23, 0, tzinfo=UTC)         # next morning 04:30 IST: > 14 h, nothing
    assert clock.catch_ups(cfg, late, late) == []
