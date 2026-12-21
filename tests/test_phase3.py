"""Phase 3: self-change registry, automatic rollback by flag, balanced multi-test assignment, evening Reel slot."""
import datetime
import itertools
import json
import os

import pytest

from agent_v2 import alerts, experiments, self_changes
from agent_v2.flags import ROOT

FLAGS = json.loads((ROOT / "config" / "flags.json").read_text())
CHANGES = json.loads((ROOT / "data" / "changes.json").read_text())
EXPS = json.loads((ROOT / "data" / "experiments.json").read_text())


# ---------------------------------------------------------------- registry rules (enforced on every PR)
def test_every_flag_is_a_registered_change_with_a_rollback_note():
    by_flag = {c["flag"]: c for c in CHANGES["changes"]}
    for name in (k for k in FLAGS if not k.startswith("_")):
        assert name in by_flag, f"flag {name!r} has no entry in data/changes.json"
        c = by_flag[name]
        assert len(c.get("rollback", "")) >= 30, f"{c['id']}: rollback note missing or too short"
        assert c.get("metric") and c.get("evaluation", {}).get("type") in ("experiment", "before_after", "none")
        assert c.get("status") in ("evaluating", "kept", "reverted", "not adopted", "off")


def test_experiment_changes_point_at_a_real_experiment_with_that_flag():
    ex = {e["id"]: e for e in EXPS["experiments"]}
    for c in CHANGES["changes"]:
        ev = c["evaluation"]
        if ev["type"] != "experiment":
            continue
        e = ex[ev["experiment"]]
        assert e.get("flag") == c["flag"], c["id"]
        assert ev["on_arm"] in e["arms"] and ev["on_arm"] != e["control"]
        assert e.get("stopping_rule") and e.get("max_days")


def test_backlog_items_are_well_formed_and_flags_unique():
    ids = [c["id"] for c in CHANGES["changes"]] + [b["id"] for b in CHANGES["backlog"]]
    assert len(ids) == len(set(ids))
    flags = [c["flag"] for c in CHANGES["changes"]] + [b["flag"] for b in CHANGES["backlog"]]
    assert len(flags) == len(set(flags))
    for b in CHANGES["backlog"]:
        assert 1 <= b["impact"] <= 5 and 0 < b["confidence"] <= 1 and 1 <= b["effort"] <= 5 and b["spec"]


# ---------------------------------------------------------------- automatic rollback
def _setup(tmp_path, result, kept):
    exps = {"experiments": [{"id": "E9", "variable": "reel_slot", "status": "finished", "arms": ["morning", "evening"],
                             "control": "morning", "result": result, "kept": kept, "flag": "x_flag"}], "defaults": {}}
    ch = {"changes": [{"id": "C2", "title": "Evening slot", "flag": "x_flag", "status": "evaluating", "shipped": "2026-12-12",
                       "metric": "reach", "rollback": "turn it off",
                       "evaluation": {"type": "experiment", "experiment": "E9", "on_arm": "evening"}}], "backlog": []}
    (tmp_path / "e.json").write_text(json.dumps(exps))
    (tmp_path / "c.json").write_text(json.dumps(ch))
    (tmp_path / "f.json").write_text(json.dumps({"x_flag": True}))
    out = self_changes.sync("2027-01-10", path=tmp_path / "c.json", exp_path=tmp_path / "e.json",
                            flags_path=tmp_path / "f.json", rows=[])
    return out, json.loads((tmp_path / "c.json").read_text())["changes"][0], json.loads((tmp_path / "f.json").read_text())


@pytest.mark.parametrize("result,kept,status,flag_on", [
    ("evening beats morning (P=93%)", "evening", "kept", True),
    ("morning kept: challenger lost (P=6%)", "morning", "reverted", False),
    ("inconclusive after 28 days; morning kept", "morning", "not adopted", False),
])
def test_sync_flips_the_flag_from_the_experiment_result(tmp_path, result, kept, status, flag_on):
    out, c, f = _setup(tmp_path, result, kept)
    assert c["status"] == status and f["x_flag"] is flag_on and c["decided_on"] == "2027-01-10"
    assert out and out[0].startswith("C2")


def test_before_after_reverts_a_change_that_made_reach_worse(tmp_path):
    ch = {"changes": [{"id": "C9", "title": "x", "flag": "y_flag", "status": "evaluating", "shipped": "2026-12-15",
                       "metric": "reach", "rollback": "off", "evaluation": {"type": "before_after", "window_days": 14}}],
          "backlog": []}
    (tmp_path / "c.json").write_text(json.dumps(ch))
    (tmp_path / "f.json").write_text(json.dumps({"y_flag": True}))
    (tmp_path / "e.json").write_text(json.dumps({"experiments": []}))
    d0 = datetime.date(2026, 12, 1)
    rows = [{"date": (d0 + datetime.timedelta(days=i)).isoformat(), "format": "reel", "variants": {},
             "reach": 60 if i < 14 else 25, "m": {"reach": 60 if i < 14 else 25}} for i in range(28)]
    kw = dict(path=tmp_path / "c.json", exp_path=tmp_path / "e.json", flags_path=tmp_path / "f.json", rows=rows)
    assert self_changes.sync("2026-12-20", **kw) == []            # window not over: no decision
    out = self_changes.sync("2026-12-29", **kw)
    assert "REVERTED" in out[0] and json.loads((tmp_path / "f.json").read_text())["y_flag"] is False


# ---------------------------------------------------------------- weekly pick
def test_brief_picks_highest_priority_unblocked_item(tmp_path):
    d = {"changes": [], "backlog": [
        {"id": "A", "title": "a", "flag": "a", "scope_format": "reel", "impact": 5, "confidence": 0.9, "effort": 1, "spec": "s"},
        {"id": "B", "title": "b", "flag": "b", "scope_format": "carousel", "impact": 2, "confidence": 0.5, "effort": 2, "spec": "s"}]}
    full = {"experiments": [{"id": f"E{i}", "variable": f"v{i}", "status": "running", "arms": ["x", "y"],
                             "scope": {"format": "reel"}} for i in range(4)], "defaults": {}}
    pick, text = self_changes.write_brief("2026-12-20", d, full, path=tmp_path / "b.md")
    assert pick["id"] == "B" and "slots full" in text
    pick, _ = self_changes.write_brief("2026-12-20", d, {"experiments": [], "defaults": {}}, path=tmp_path / "b.md")
    assert pick["id"] == "A"


def test_queued_experiment_waits_for_a_free_slot():
    d = {"experiments": [{"id": f"E{i}", "variable": f"v{i}", "status": "running", "scope": {"format": "reel"}} for i in range(4)]
         + [{"id": "E9", "variable": "reel_slot", "status": "queued", "start": "2026-12-13", "scope": {"format": "reel"}}]}
    experiments.start_queued(d, "2026-12-20")
    assert d["experiments"][-1]["status"] == "queued"
    d["experiments"][0]["status"] = "finished"
    experiments.start_queued(d, "2026-12-20")
    assert d["experiments"][-1]["status"] == "running"


# ---------------------------------------------------------------- balanced 2x2x2 (E1 x E2 x E9)
def test_render_assignment_is_balanced_and_not_confounded(monkeypatch):
    monkeypatch.setenv("FLAG_KINETIC_REEL", "1")
    monkeypatch.setenv("FLAG_REEL_EVENING_SLOT", "1")
    d = {"experiments": [
        {"id": "E1", "variable": "reel_opening", "status": "running", "start": "2026-12-13", "arms": ["slide_zoom", "kinetic_hook"],
         "control": "slide_zoom", "flag": "kinetic_reel", "assign": "render"},
        {"id": "E9", "variable": "reel_slot", "status": "running", "start": "2026-12-13", "arms": ["morning", "evening"],
         "control": "morning", "flag": "reel_evening_slot", "assign": "render"},
        {"id": "E2", "variable": "lang", "status": "running", "arms": ["en", "tanglish"]}], "defaults": {}}
    langs = experiments.lang_plan(d, 16)
    published = []
    for i, lang in enumerate(langs):
        date = (datetime.date(2026, 12, 13) + datetime.timedelta(days=i)).isoformat()
        v = experiments.assign_render(d, {"lang": lang}, [], published)
        assert v["experiment"] == ["E1", "E9"]
        published.append({"date": date, "lang": lang, "variants": {k: v[k] for k in ("reel_opening", "reel_slot")}})
    cells = {}
    for m in published:
        key = (m["lang"], m["variants"]["reel_opening"], m["variants"]["reel_slot"])
        cells[key] = cells.get(key, 0) + 1
    assert set(cells) == set(itertools.product(["en", "tanglish"], ["slide_zoom", "kinetic_hook"], ["morning", "evening"]))
    assert set(cells.values()) == {2}                   # 16 posts, every one of the 8 cells twice


def test_flag_off_forces_the_control_arm(monkeypatch):
    monkeypatch.setenv("FLAG_REEL_EVENING_SLOT", "0")
    d = {"experiments": [{"id": "E9", "variable": "reel_slot", "status": "running", "start": "2026-12-13",
                          "arms": ["morning", "evening"], "control": "morning", "flag": "reel_evening_slot"}],
         "defaults": {"reel_slot": "evening"}}
    for _ in range(3):
        v = experiments.assign_render(d, {"lang": "en"}, [], [])
        assert v["reel_slot"] == "morning" and "E9" not in v["experiment"]


# ---------------------------------------------------------------- evening Reel publishing
@pytest.fixture
def pubenv(tmp_path, monkeypatch):
    import publish_v2
    monkeypatch.chdir(tmp_path)
    (tmp_path / "public" / "posts_v2").mkdir(parents=True)
    monkeypatch.setattr(alerts, "ERRORS", tmp_path / "errors.jsonl")
    monkeypatch.setattr(alerts, "RUN_MARKER", tmp_path / "marker")
    for k, v in {"META_ACCESS_TOKEN": "t", "META_IG_USER_ID": "ig", "META_PAGE_ID": "pg", "AGENT_PAUSED": "",
                 "FLAG_REEL_EVENING_SLOT": "1", "MANUAL_RUN": "1"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(publish_v2, "wait_for_schedule", lambda *a, **k: 0)
    return publish_v2, tmp_path


def _meta(root, slot, **pub):
    m = {"date": "2026-12-13", "caption_full": "c", "images": [], "reel": "r.mp4", "variants": {"reel_slot": slot},
         "published": {"instagram_media_id": "1", "facebook_post_id": "2", "published_at": "2026-12-13T02:30:00Z", **pub}}
    (root / "public" / "posts_v2" / "2026-12-13.json").write_text(json.dumps(m))
    (root / "r.mp4").write_bytes(b"x")


def _read(root):
    return json.loads((root / "public" / "posts_v2" / "2026-12-13.json").read_text())["published"]


def test_morning_run_uploads_but_does_not_publish_an_evening_reel(pubenv, monkeypatch):
    pv, root = pubenv
    _meta(root, "evening")
    monkeypatch.setenv("POST_DATE", "2026-12-13")
    monkeypatch.setattr(pv, "wait_for_url", lambda u: True)
    monkeypatch.setattr(pv, "upload_reel", lambda *a: "CONT1")
    monkeypatch.setattr(pv, "publish_container", lambda *a: pytest.fail("published in the morning"))
    pv.main()
    p = _read(root)
    assert p["reel_container_id"] == "CONT1" and "instagram_reel_id" not in p
    assert p["reel_scheduled_for"] == "2026-12-13T14:00:00Z"          # 19:30 IST


def test_evening_run_publishes_the_stored_container_once(pubenv, monkeypatch):
    pv, root = pubenv
    _meta(root, "evening", reel_container_id="CONT1", reel_scheduled_for="2026-12-13T14:00:00Z")
    calls = []
    monkeypatch.setattr(pv, "publish_container", lambda ig, t, cid: calls.append(cid) or "REEL9")
    pv.reel_only("2026-12-13", "2026-12-13T14:00:00Z")
    pv.reel_only("2026-12-13", "2026-12-13T14:00:00Z")
    p = _read(root)
    assert calls == ["CONT1"] and p["instagram_reel_id"] == "REEL9" and p["reel_lateness_min"] is not None


def test_evening_run_does_nothing_on_a_morning_reel_day(pubenv, monkeypatch):
    pv, root = pubenv
    _meta(root, "morning", instagram_reel_id="R1")
    monkeypatch.setattr(pv, "publish_container", lambda *a: pytest.fail("double publish"))
    pv.reel_only("2026-12-13", "")
    _meta(root, "morning")
    pv.reel_only("2026-12-13", "")
    assert not (root / "marker").exists()


def test_evening_slot_with_no_container_uploads_now(pubenv, monkeypatch):
    pv, root = pubenv
    _meta(root, "evening")
    monkeypatch.setattr(pv, "send_reel", lambda *a: "CONT2")
    monkeypatch.setattr(pv, "publish_container", lambda ig, t, cid: cid == "CONT2" and "REEL2")
    pv.reel_only("2026-12-13", "")
    p = _read(root)
    assert p["instagram_reel_id"] == "REEL2" and p["reel_container_id"] == "CONT2"


def test_evening_slot_with_no_container_alerts_if_the_upload_fails(pubenv, monkeypatch):
    pv, root = pubenv
    _meta(root, "evening")

    def boom(*a):
        raise RuntimeError("Reel upload failed")
    monkeypatch.setattr(pv, "send_reel", boom)
    with pytest.raises(SystemExit):
        pv.reel_only("2026-12-13", "")
    assert "reel_publish" in (root / "errors.jsonl").read_text() and "reel_error" in _read(root)


def test_evening_reel_respects_kill_switch(pubenv, monkeypatch):
    pv, root = pubenv
    _meta(root, "evening", reel_container_id="CONT1")
    monkeypatch.setenv("AGENT_PAUSED", "true")
    monkeypatch.setattr(pv, "publish_container", lambda *a: pytest.fail("published while paused"))
    pv.reel_only("2026-12-13", "")


def test_clock_fires_the_evening_reel_and_matches_the_publisher():
    import publish_v2
    cfg = json.loads((ROOT / "config" / "clock.json").read_text())
    ev = next(e for e in cfg["events"] if e["name"] == "reel-evening")
    assert ev["at"] == [publish_v2.REEL_EVENING_IST] and ev["scheduled_for"] and ev["workflow"] == "reel-evening.yml"


def test_reel_snapshot_uses_the_reel_slot_time():
    from agent_v2 import insights
    meta = {"date": "2026-12-13", "published": {"scheduled_for": "2026-12-13T02:30:00Z", "lateness_min": 0.5,
                                                "reel_scheduled_for": "2026-12-13T14:00:00Z", "reel_lateness_min": 1.0}}
    now = datetime.datetime(2026, 12, 14, tzinfo=datetime.timezone.utc)
    r = insights.snapshot_row(meta, "24h", "R", "reel", "instagram", "2026-12-13T14:01:00Z", 24, {}, now)
    c = insights.snapshot_row(meta, "24h", "C", "carousel", "instagram", "2026-12-13T02:30:30Z", 24, {}, now)
    assert r["scheduled_for"] == "2026-12-13T14:00:00Z" and c["scheduled_for"] == "2026-12-13T02:30:00Z"
