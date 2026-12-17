"""Anjali series, section 5: the 3-episode version. Each episode must pass every rule on its own."""
import pytest

from agent_v2 import anjali, anjali_gate
from agent_v2.flags import ROOT

SERIES = anjali.load_template(ROOT / "templates" / "reel_anjali_series.yaml")
EPISODES = anjali.posts(SERIES)


def test_three_episodes_hook_explainer_payoff():
    assert [p["id"] for p in EPISODES] == ["reel_anjali_series.ep1", "reel_anjali_series.ep2", "reel_anjali_series.ep3"]
    ep1, ep2, ep3 = EPISODES
    assert ep1["units"][0]["on_screen"] == "Rs 500 a month. Where does it go?"
    assert "loop" in anjali.post_map(ep1)["terms"] and "open_loop" in anjali.post_map(ep1)["terms"]
    assert any(u["hypothetical_split"] for u in ep2["units"])                       # the category explainer
    assert any(u["on_screen"].startswith("So where did the Rs 500 go?") for u in ep3["units"])   # closes the loop
    assert "call_to_action" in anjali.post_map(ep3)["terms"]


@pytest.mark.parametrize("post", EPISODES, ids=lambda p: p["id"])
def test_each_episode_passes_every_rule_alone(post):
    assert anjali_gate.lint_post(post) == []
    assert post["caption"] and post["alt_text"] and post["hashtag_set"]
    starts = [u["start"] for u in post["units"]]
    ends = [u["end"] for u in post["units"]]
    assert starts[0] == 0 and starts[1:] == ends[:-1]
    assert "series_format" in anjali.post_map(post)["terms"]


def test_series_template_is_clean_gated_and_pending():
    assert anjali_gate.lint_template(SERIES) == []
    assert SERIES["flag"] == "anjali_series"
    assert SERIES["compliance"] == {**SERIES["compliance"], "status": "pending_review", "auto_publish": False}
    assert not anjali_gate.can_publish(SERIES, manual=True)[0]


def test_an_episode_breaking_a_rule_fails_on_its_own():
    import copy
    t = copy.deepcopy(SERIES)
    t["episodes"][1]["segments"][2]["labels"] = []
    issues = anjali_gate.lint_template(t)
    assert issues and all("ep2" in i for i in issues)
