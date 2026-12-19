"""Anjali series, section 1: hook/term library, characters, image prompts, templates (shape and mapping)."""
import json
import re

import pytest

from agent_v2 import anjali
from agent_v2.flags import ROOT

HOOK_IDS = ["belief", "hope", "curiosity", "awe", "humor", "empathy", "social_proof", "nostalgia", "pride",
            "authority", "relief", "softened_fomo", "scarcity", "contrarianism", "surprise", "envy"]
TERM_IDS = ["hook", "loop", "open_loop", "payoff", "micro_payoffs", "pattern_interrupt", "retention_curve",
            "save_bait", "share_trigger", "call_to_action", "series_format", "text_overlay"]
TEMPLATES = anjali.load_all()


def test_hook_library_has_exactly_the_16_positive_hooks():
    hk, excluded = anjali.hooks()
    assert list(hk) == HOOK_IDS
    for h in hk.values():
        assert h["framing"] and h["example"]
    for bad in ("lust", "greed", "hard_fear", "hard_urgency", "hard_anger"):
        assert bad in excluded and bad not in hk


def test_term_library_has_the_12_terms_and_retention_curve_is_never_on_screen():
    tm = anjali.terms()
    assert list(tm) == TERM_IDS
    for t in tm.values():
        assert t["definition"] and t["placement"]
    assert tm["retention_curve"].get("on_screen") is False
    assert all(t.get("on_screen", True) for k, t in tm.items() if k != "retention_curve")


def test_character_spec_freezes_both_designs():
    text = (ROOT / "content" / "characters.md").read_text(encoding="utf-8")
    for must in ("girl_character_reference.png", "k_mascot_reference.png", "never a testimonial",
                 "Never a face-to-camera presenter", "director never appears", "never the lead",
                 "exactly once"):
        assert must.lower() in text.lower(), must
    for ref in ("girl_character_reference.png", "k_mascot_reference.png"):
        assert (ROOT / "assets" / "characters" / ref).exists()


def test_image_prompts_follow_the_image_rules():
    ip = anjali.image_prompts()
    for phrase in ip["required_phrases"]:
        assert phrase in ip["base"], phrase
    assert "1080x1080" in ip["size"]["square"] and "4:5" in ip["size"]["portrait"]
    assert ip["base"].count("Anjali") == 1, "Anjali is named once: she appears exactly once"
    assert ip["base"].count("K, the") == 1, "K is named once: he appears exactly once"
    for s in ip["scenes"]:
        low = s["scene"].lower()
        assert "logo" not in low and "caption" not in low and "speech bubble" not in low
        assert not re.search(r"\btext (that|reading|saying)\b", low)


def test_every_template_scene_has_an_image_prompt():
    ids = {s["id"] for s in anjali.image_prompts()["scenes"]}
    for name, tpl in TEMPLATES.items():
        for seg in tpl.get("segments") or []:
            assert seg["visual"]["image"] in ids, (name, seg["id"])
        for ep in tpl.get("episodes") or []:
            for seg in ep["segments"]:
                assert seg["visual"]["image"] in ids, (name, ep["id"], seg["id"])
        for p in tpl.get("posts") or []:
            assert p["image"] in ids, (name, p["id"])


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_templates_are_well_formed(name):
    assert anjali.structure_problems(TEMPLATES[name]) == []


def test_reel_template_matches_the_brief():
    t = TEMPLATES["reel_anjali_30s"]
    segs = t["segments"]
    assert t["duration_s"] == 30 and segs[0]["start"] == 0 and segs[-1]["end"] == 30
    assert [(s["start"], s["end"]) for s in segs] == [(0, 1), (1, 4), (4, 7), (7, 10), (10, 14), (14, 18),
                                                      (18, 21), (21, 24), (24, 26), (26, 28), (28, 30)]
    assert segs[0]["on_screen"] == "Rs 500 a month. Where does it go?"
    assert {"loop", "save_bait", "share_trigger", "series_format"} <= set(segs[-1]["terms"])
    assert segs[-1]["on_screen"].startswith("So where did the Rs 500 go?")   # the loop echoes the opening
    assert segs[5]["hypothetical_split"] == {"equity": 70, "debt": 20, "gold": 10}
    assert set(t["opening_variants"]) == {"motion_first", "slow_intro"}


def test_checklist_carousel_has_the_four_topics_and_the_save_slide():
    t = TEMPLATES["checklist_carousel"]
    assert [p["id"] for p in t["posts"]] == ["nominee_60s", "kyc_documents", "emergency_fund_3_steps", "small_sip_start"]
    assert t["closing_slide"]["on_screen"] == "Save this before your next SIP."
    for p in anjali.posts(t):
        assert p["units"][-1]["on_screen"] == "Save this before your next SIP."


def test_post_map_file_is_current():
    saved = json.loads((ROOT / "content" / "post_map.json").read_text(encoding="utf-8"))
    assert saved == anjali.build_post_map(), "run: python -m agent_v2.anjali --write-map"


def test_every_post_maps_to_hooks_and_terms():
    for pid, m in anjali.build_post_map().items():
        assert m["hooks"] and m["terms"], pid


def test_structure_check_catches_excluded_and_unknown_hooks():
    t = json.loads(json.dumps(TEMPLATES["reel_anjali_30s"]))
    t["segments"][0]["hooks"] = ["greed"]
    t["segments"][1]["terms"] = ["virality"]
    probs = " ".join(anjali.structure_problems(t))
    assert "excluded hook 'greed'" in probs and "unknown term 'virality'" in probs


def test_flag_is_registered():
    flags = json.loads((ROOT / "config" / "flags.json").read_text())
    changes = {c["flag"]: c for c in json.loads((ROOT / "data" / "changes.json").read_text())["changes"]}
    assert "anjali_templates" in flags and changes["anjali_templates"]["rollback"]
