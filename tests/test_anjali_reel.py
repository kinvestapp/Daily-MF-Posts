"""Anjali Reel renderer and manual publisher (agent_v2/anjali_reel.py)."""
import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from agent_v2 import anjali_gate, anjali_reel as ar, experiments, fund_rules, insights, learner

ROOT = Path(__file__).resolve().parents[1]
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def fake_illustration(scene_id, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (960, 1200), "#CFE3D8").save(path)
    return path


@pytest.fixture
def tpl():
    return ar.load("reel_anjali_30s")


@pytest.fixture
def scenes(tmp_path, tpl):
    return ar.ensure_illustrations(tpl, fake_illustration, root=tmp_path / "scenes")


def test_every_segment_scene_is_defined_in_the_prompt_library(tpl):
    ids = {s["id"] for s in ar.anjali.image_prompts()["scenes"]}
    assert set(ar.segment_scenes(tpl)) <= ids
    for sid in set(ar.segment_scenes(tpl)):
        p = ar.illustration_prompt(sid)
        assert "1:1" in p and p.startswith(ar.anjali.image_prompts()["base"])


def test_missing_illustration_refuses_and_agent_never_generates(tmp_path, tpl, monkeypatch):
    monkeypatch.setattr(ar, "SCENES", tmp_path / "none")
    with pytest.raises(RuntimeError, match="anjali_illustrations"):
        ar.ensure_illustrations(tpl)
    assert not hasattr(ar, "generate_illustration")


@pytest.mark.parametrize("lang", ["en", "tanglish"])
def test_every_frame_fits_and_is_reel_sized(tpl, scenes, lang):
    for seg in tpl["segments"]:
        im = ar.compose_frame(tpl, seg, scenes[seg["visual"]["image"]], lang)
        assert im.size == (1080, 1920)


def test_legal_band_sits_above_the_reels_caption_zone():
    assert ar.LEGAL[3] <= 1920 - 200


def test_no_text_is_ever_drawn_over_the_picture(tpl, scenes):
    """K stands at the picture's bottom-left; the old text panel hid him (owner, 22 Dec 2026)."""
    assert ar.ILLU[3] <= ar.ACCENT[1] < ar.TITLE_Y < ar.TEXT[1] < ar.TEXT[3] <= ar.LABELS[1] < ar.LABELS[3] <= ar.LEGAL[1]
    for seg in tpl["segments"]:
        im = ar.compose_frame(tpl, seg, scenes[seg["visual"]["image"]])
        with Image.open(scenes[seg["visual"]["image"]]) as src:
            want = src.convert("RGB").getpixel((5, 5))
        area = im.crop((0, 300, 1080, 1080))     # everything below the logo chip
        assert all(abs(lo - w) <= 3 and abs(hi - w) <= 3 for (lo, hi), w in zip(area.getextrema(), want))


def test_realistic_look_is_disclosed_as_fictional():
    assert "fictional" in ar.FICTION_NOTE and "AI-generated" in ar.FICTION_NOTE


def test_caption_carries_footer_disclaimer_and_passes_fund_rules(tpl):
    for lang in ("en", "tanglish"):
        v = {**ar.DEFAULTS, "anjali_lang": lang, "anjali_hashtags": tpl["hashtag_set"]}
        _, full = ar.caption_for(tpl, v)
        assert fund_rules.FOOTER in full and fund_rules.DISCLAIMER in full
        assert not fund_rules.content_issues(full), fund_rules.content_issues(full)


def _exp(tmp_path, running_ids=("E10",)):
    d = experiments.load()
    for e in d["experiments"]:
        if e["id"] in running_ids:
            e.update(status="running", started_on="2026-12-01")
        elif (e.get("scope") or {}).get("slice") == "anjali" and e["status"] == "running":
            e["status"] = "queued"     # independent of the live registry
    p = tmp_path / "exp.json"
    p.write_text(json.dumps(d))
    return d


def test_opening_arms_alternate_over_published_reels(tmp_path, tpl):
    d = _exp(tmp_path)
    metas = []
    seen = []
    for i in range(4):
        v, ran = ar.assign_variants(d, tpl, metas)
        assert ran == ["E10"]
        seen.append(v["anjali_opening"])
        metas.append({"date": f"2026-12-1{i}", "variants": v, "published": {"instagram_reel_id": str(i)}})
    assert seen == ["slow_intro", "motion_first", "slow_intro", "motion_first"]


def test_two_running_experiments_are_balanced_factorially(tmp_path, tpl):
    d = _exp(tmp_path, ("E10", "E14"))
    for e in d["experiments"]:
        if e["id"] == "E14":
            e["templates"] = ["reel_anjali_30s"]
    metas, cells = [], []
    for i in range(4):
        v, ran = ar.assign_variants(d, tpl, metas)
        cells.append((v["anjali_opening"], v["anjali_hashtags"]))
        metas.append({"date": f"2026-12-1{i}", "variants": v, "published": {"instagram_reel_id": str(i)}})
    assert len(set(cells)) == 4


def test_no_running_experiment_gives_controls(tmp_path, tpl):
    d = _exp(tmp_path, ())
    v, ran = ar.assign_variants(d, tpl, [])
    assert ran == [] and v["anjali_opening"] == "slow_intro" and v["anjali_lang"] == "en"


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")
def test_render_builds_a_30s_reel_and_meta(tmp_path, monkeypatch):
    monkeypatch.setattr(ar, "SCENES", tmp_path / "scenes")
    exp = tmp_path / "exp.json"
    shutil.copy(ROOT / "data" / "experiments.json", exp)
    meta = ar.render("reel_anjali_30s", "2026-12-17", generate=fake_illustration, exp_path=exp,
                     out_dir=tmp_path / "out")
    assert abs(meta["duration_s"] - 30) < 0.3
    assert meta["slice"] == "anjali" and meta["template"] == "reel_anjali_30s" and meta["published"] == {}
    assert Path(meta["reel"]).exists() and Path(meta["cover"]).exists()
    assert json.loads((tmp_path / "out" / "2026-12-17.json").read_text())["variants"] == meta["variants"]
    import subprocess
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=pix_fmt,profile", "-of", "csv=p=0", meta["reel"]],
                           capture_output=True, text=True, check=True).stdout
    assert "yuv420p" in probe and "4:4:4" not in probe     # Instagram cannot process 4:4:4
    audio = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=duration",
                            "-of", "csv=p=0", meta["reel"]], capture_output=True, text=True, check=True).stdout
    if audio.strip():
        assert abs(float(audio) - 30) < 0.3                  # music covers the whole Reel


@pytest.fixture(autouse=True)
def _private_error_log(tmp_path, monkeypatch):
    from agent_v2 import alerts
    monkeypatch.setattr(alerts, "ERRORS", tmp_path / "api_errors.jsonl")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)


def _rendered(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "reel.mp4").write_bytes(b"x")
    (out / "2026-12-17.json").write_text(json.dumps({"date": "2026-12-17", "reel": str(out / "reel.mp4"),
                                                     "caption_full": "c", "published": {}}))
    return out


def test_publish_uploads_once_and_records_the_id(tmp_path, monkeypatch):
    out = _rendered(tmp_path)
    monkeypatch.setattr(anjali_gate, "can_publish", lambda *a, **k: (True, []))
    calls = []
    mid = ar.publish("reel_anjali_30s", "2026-12-17", upload=lambda r, c: calls.append("up") or "C1",
                     publish_fn=lambda cid: calls.append(cid) or "M1", out_dir=out, profile_ok=True)
    assert mid == "M1" and calls == ["up", "C1"]
    pub = json.loads((out / "2026-12-17.json").read_text())["published"]
    assert pub["instagram_reel_id"] == "M1" and pub["reel_published_at"]
    again = ar.publish("reel_anjali_30s", "2026-12-17", upload=lambda r, c: calls.append("up2"),
                       publish_fn=lambda cid: calls.append("pub2"), out_dir=out, profile_ok=True)
    assert again == "M1" and calls == ["up", "C1"]


def test_publish_timeout_is_never_retried(tmp_path, monkeypatch):
    out = _rendered(tmp_path)
    monkeypatch.setattr(anjali_gate, "can_publish", lambda *a, **k: (True, []))
    monkeypatch.setattr(ar, "load", lambda name: {})

    def boom(cid):
        raise TimeoutError("timed out")
    assert ar.publish("x", "2026-12-17", upload=lambda r, c: "C1", publish_fn=boom, out_dir=out,
                      profile_ok=True) is None
    calls = []
    ar.publish("x", "2026-12-17", upload=lambda r, c: calls.append(1), publish_fn=lambda c: calls.append(2),
               out_dir=out, profile_ok=True)
    assert calls == []
    assert json.loads((out / "2026-12-17.json").read_text())["published"]["publish_attempted"]


def test_failed_upload_leaves_it_safe_to_run_again(tmp_path, monkeypatch):
    out = _rendered(tmp_path)
    monkeypatch.setattr(anjali_gate, "can_publish", lambda *a, **k: (True, []))

    def bad(r, c):
        raise RuntimeError("processing failed")
    assert ar.publish("reel_anjali_30s", "2026-12-17", upload=bad, publish_fn=lambda c: "M", out_dir=out,
                      profile_ok=True) is None
    assert "publish_attempted" not in json.loads((out / "2026-12-17.json").read_text())["published"]


def test_publish_refused_by_the_gate_makes_no_call(tmp_path, monkeypatch):
    out = _rendered(tmp_path)
    monkeypatch.setattr(anjali_gate, "can_publish", lambda *a, **k: (False, ["paused"]))
    calls = []
    assert ar.publish("reel_anjali_30s", "2026-12-17", upload=lambda r, c: calls.append(1),
                      publish_fn=lambda c: calls.append(2), out_dir=out, profile_ok=True) is None
    assert calls == []


def test_real_gate_allows_manual_publish_of_the_approved_reel_only(tpl):
    ok, reasons = anjali_gate.can_publish(tpl, manual=True, profile_ok=True)
    assert ok, reasons
    ok, reasons = anjali_gate.can_publish(tpl, manual=False, profile_ok=True)
    assert not ok and any("auto_publish" in r for r in reasons)


def test_insights_scans_anjali_reels(tmp_path, monkeypatch):
    daily, anj = tmp_path / "posts_v2", tmp_path / "anjali"
    daily.mkdir()
    anj.mkdir()
    (anj / "2026-12-10.json").write_text(json.dumps({"date": "2026-12-10", "slice": "anjali", "published": {
        "instagram_reel_id": "R1", "reel_published_at": "2026-12-10T12:00:00Z"}}))
    monkeypatch.setattr(insights, "POSTS", daily)
    monkeypatch.setattr(insights, "ANJALI_POSTS", anj)
    due = list(insights.due_snapshots(metrics_path=tmp_path / "m.jsonl"))
    assert due and all(x[2] == "R1" for x in due)


def test_learner_keeps_anjali_rows_out_of_daily_stats(tmp_path):
    p = tmp_path / "m.jsonl"
    rows = [{"media_id": "D", "window": "7d", "date": "2026-12-01", "metrics": {"reach": 100}},
            {"media_id": "A", "window": "7d", "date": "2026-12-02", "slice": "anjali", "metrics": {"reach": 50}}]
    p.write_text("\n".join(json.dumps(r) for r in rows))
    assert [r["media_id"] for r in learner.load_posts(p)] == ["D"]
    assert [r["media_id"] for r in learner.load_posts(p, slice_="anjali")] == ["A"]
    assert {r["media_id"] for r in learner.load_posts(p, slice_="*")} == {"A", "D"}


def test_experiments_switched_on_and_e10_starts_now():
    from agent_v2.flags import flag
    assert flag("anjali_experiments", False) is True
    d = experiments.load()
    e10 = next(e for e in d["experiments"] if e["id"] == "E10")
    assert not experiments.gate_reasons(e10, d)
    experiments.start_queued(d, "2026-12-17")
    started = {e["id"] for e in d["experiments"] if e.get("status") == "running" and e["id"].startswith("E1")}
    assert "E10" in started
    assert not started & {"E11", "E12", "E13"}   # still wait for template review or E2


def test_public_video_url_pins_the_commit():
    env = {"GITHUB_REPOSITORY": "o/r", "GITHUB_SHA": "abc123"}
    assert ar.public_video_url(ar.ROOT / "public/anjali/2026-12-19/reel.mp4", env) == \
        "https://cdn.jsdelivr.net/gh/o/r@abc123/public/anjali/2026-12-19/reel.mp4"
    assert ar.public_video_url("public/anjali/x/reel.mp4", {}) is None
