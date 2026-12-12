"""Phase 2: reach-first Reel opening (E1 challenger) and its assignment."""
import json
import shutil
import subprocess

import pytest

from agent_v2 import pipeline, reel, reel_opening
from agent_v2.render import FOOTER_ID, FOOTER_RISK


def test_hook_card_html_has_hard_coded_footer_and_headline():
    html = reel_opening.card_html({"kicker": "SALARY DAY", "headline": "Salary vandhachu. SIP date fix panniteengala?"})
    assert FOOTER_ID in html and FOOTER_RISK in html
    assert "Salary vandhachu." in html and "<em>" in html


def test_both_reel_arms_last_the_same_time():
    control = sum(reel.SLIDE_SECONDS) - reel.FADE * (len(reel.SLIDE_SECONDS) - 1)
    kinetic = sum(reel.KINETIC_SECONDS) - reel.FADE * (len(reel.KINETIC_SECONDS) - 1)
    assert abs(control - kinetic) < 1e-9, "watch-time comparison would be biased by length"
    assert reel.KINETIC_SECONDS[0] < 3.5   # the opening is short and punchy


def test_kinetic_filter_moves_from_frame_zero():
    f = reel._kinetic_filter(0, 2.8)
    assert "zoompan" in f and f"1+{reel.PUNCH}*pow(max(0,1-on/{reel.PUNCH_FRAMES}),3)" in f
    assert "s=1080x1920" in f      # full-bleed 9:16, not the 4:5 slide in a blurred frame


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_kinetic_reel_builds_13s_video(tmp_path):
    imgs = []
    for i, (w, h) in enumerate([(1080, 1920), (1440, 1800), (1440, 1800)]):
        p = tmp_path / f"{i}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=navy:s={w}x{h}", "-frames:v", "1", str(p)], check=True)
        imgs.append(str(p))
    out, _ = reel.build_reel([imgs[1], imgs[1], imgs[2]], tmp_path / "k.mp4", track=None, opening="kinetic_hook", hook_card=imgs[0])
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out],
                               capture_output=True, text=True, check=True).stdout)
    assert abs(dur - 13.0) < 0.1


def test_pipeline_variants_follow_experiment_and_flag(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "OUT", tmp_path)
    monkeypatch.setattr(pipeline.experiments, "load", lambda path=None: {
        "experiments": [{"id": "E1", "variable": "reel_opening", "status": "running", "start": "2026-12-13",
                         "arms": ["slide_zoom", "kinetic_hook"]}], "defaults": {"reel_opening": "slide_zoom"}})
    (tmp_path / "2026-12-13.json").write_text(json.dumps({"date": "2026-12-13", "lang": "en", "variants": {"reel_opening": "slide_zoom"}}))
    monkeypatch.delenv("FLAG_KINETIC_REEL", raising=False)
    v, ran = pipeline.render_variants({"lang": "en"}, "2026-12-14")
    assert v == {"reel_opening": "kinetic_hook", "reel_slot": "morning"} and ran == ["E1"]
    monkeypatch.setenv("FLAG_KINETIC_REEL", "0")
    v, ran = pipeline.render_variants({"lang": "en"}, "2026-12-14")
    assert v == {"reel_opening": "slide_zoom", "reel_slot": "morning"} and ran == []
