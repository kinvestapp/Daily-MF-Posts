"""The six Anjali Reel stories written for owner review on 22 Dec 2026 (approval A8)."""
import json

import pytest

from agent_v2 import anjali, anjali_gate, anjali_reel as ar, experiments
from agent_v2.flags import ROOT
from tests.test_anjali_reel import fake_illustration

STORIES = ["salary_day", "safety_box", "bhogi_folder", "missed_sip", "amma_asks", "plain_words"]
MAX_WORDS_PER_SECOND = 4.5      # overlays must be readable in the time they are on screen


@pytest.fixture(params=STORIES)
def tpl(request):
    return ar.load(f"reel_anjali_{request.param}")


def test_story_is_a_complete_30s_bilingual_reel(tpl):
    segs = tpl["segments"]
    assert segs[0]["start"] == 0 and segs[-1]["end"] == 30 == tpl["duration_s"]
    assert "hook" in segs[0]["terms"] and "loop" in segs[-1]["terms"]
    assert anjali.languages(anjali.posts(tpl)[0]) == ["en", "tanglish"] and tpl["caption_tanglish"]
    assert anjali_gate.lint_template(tpl) == []


def test_overlays_are_readable_in_time(tpl):
    for s in tpl["segments"]:
        for key in ("on_screen", "tanglish"):
            words = sum(any(c.isalnum() for c in w) for w in s[key].split())
            assert words / (s["end"] - s["start"]) <= MAX_WORDS_PER_SECOND, (tpl["id"], s["id"], key, words)


def test_every_frame_fits_in_both_languages(tpl, tmp_path):
    scenes = ar.ensure_illustrations(tpl, fake_illustration, root=tmp_path)
    for lang in ("en", "tanglish"):
        for s in tpl["segments"]:
            assert ar.compose_frame(tpl, s, scenes[s["visual"]["image"]], lang).size == (1080, 1920)


def test_unreviewed_story_cannot_publish(tpl):
    if tpl["compliance"]["status"] == "approved":
        assert tpl["compliance"]["reviewed_by"] and tpl["compliance"]["reviewed_on"]
        return
    ok, reasons = anjali_gate.can_publish(tpl, manual=True, profile_ok=True)
    assert not ok and "template is pending compliance review" in reasons


def test_stories_join_the_running_opening_test_without_blocking_it(tpl):
    d = experiments.load()
    e10 = next(e for e in d["experiments"] if e["id"] == "E10")
    assert tpl["id"] in e10["also_templates"] and not experiments.gate_reasons(e10, d)
    e10["status"], e10["started_on"] = "running", "2026-12-19"
    first = {"date": "2026-12-19", "variants": {"anjali_opening": "slow_intro"}}
    variants, ran = ar.assign_variants(d, tpl, [first])
    assert "E10" in ran and variants["anjali_opening"] == "motion_first"


def test_approval_is_recorded():
    a = {x["id"]: x for x in json.loads((ROOT / "data" / "approvals.json").read_text(encoding="utf-8"))}
    assert all(s in a["A8"]["question"] for s in STORIES)


def test_only_the_approved_language_is_rendered_or_published(tpl, tmp_path, monkeypatch):
    """The owner approved the English versions only (A8)."""
    assert ar.approved_languages(tpl) == ["en"]
    d = experiments.load()
    for e in d["experiments"]:
        if e["id"] == "E12":
            e.update(status="running", started_on="2026-12-01", also_templates=[tpl["id"]])
    variants, ran = ar.assign_variants(d, tpl, [{"date": "2026-12-19", "variants": {"anjali_lang": "en"}}])
    assert variants["anjali_lang"] == "en" and "E12" not in ran
    (tmp_path / "2026-12-22.json").write_text(json.dumps({"lang": "tanglish", "reel": "/x.mp4", "caption_full": "c"}))
    monkeypatch.setattr(anjali_gate, "can_publish", lambda *a, **k: (True, []))
    calls = []
    assert ar.publish(tpl["id"], "2026-12-22", upload=lambda *a: calls.append(1), publish_fn=lambda c: calls.append(2),
                      out_dir=tmp_path, profile_ok=True) is None
    assert calls == []


def test_every_picture_a_story_needs_exists(tpl):
    ar.ensure_illustrations(tpl)


def test_english_story_can_be_published_by_a_person_only(tpl):
    assert anjali_gate.can_publish(tpl, manual=True, profile_ok=True)[0]
    assert not anjali_gate.can_publish(tpl, manual=False, profile_ok=True)[0]
