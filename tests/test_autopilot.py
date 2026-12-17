"""Instagram autopilot (src/): generation, validation, rendering, publishing and token checks.

The Anthropic API (agent_v2.llm.call) and the Graph API (requests) are mocked: no network, no credits.
"""
import datetime
import json

import pytest
import requests
from PIL import Image

from src import common, generate_content, publish_instagram, refresh_token, validate_output

GOOD = {
    "topic": "Salary day: a three-step routine for your SIP date",
    "slides": [{"headline": "Your SIP date should come after salary day.", "body": "Pick a date two days after pay lands."},
               {"headline": "Rs 500 x 12 = Rs 6,000 put in a year.", "body": "For illustration only. Your contributions."}],
    "image_prompts": ["calendar with a circled date", "a small jar of coins"],
    "caption": "Salary lands, bills go out, and the SIP date sits right after. Which date works for you?",
    "hashtags": ["#NammaChennai", "#SIPBasics", "#MoneyHabits"],
}


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Point every path at a temp repo; clear credentials and switches."""
    (tmp_path / "public" / "posts_v2").mkdir(parents=True)
    monkeypatch.setattr(common, "ROOT", tmp_path)
    monkeypatch.setattr(common, "OUTPUT", tmp_path / "output")
    monkeypatch.setattr(common, "HISTORY", tmp_path / "data" / "post_history.json")
    for k in ("AUTO_POST", "DRY_RUN", "IG_USER_ID", "IG_ACCESS_TOKEN", "META_ACCESS_TOKEN", "META_IG_USER_ID",
              "AGENT_PAUSED", "ALLOW_SECOND_DAILY_POST", "FLAG_PROFILE_DISCLOSURE_CHECK", "CI"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("FLAG_PROFILE_DISCLOSURE_CHECK", "0")
    monkeypatch.setattr("agent_v2.alerts.ERRORS", tmp_path / "errors.jsonl")
    monkeypatch.setattr("agent_v2.alerts.RUN_MARKER", tmp_path / ".marker")
    return tmp_path


def fake_llm(*replies):
    calls = []

    def call(models, system, messages, max_tokens, purpose):
        calls.append(messages)
        return replies[min(len(calls) - 1, len(replies) - 1)]
    call.calls = calls
    return call


def make_output(date="2027-01-05", post=None):
    gen = fake_llm("```json\n" + json.dumps(post or GOOD) + "\n```")
    p, probs = generate_content.generate(date, call=gen)
    assert not probs, probs
    out = common.OUTPUT / date
    out.mkdir(parents=True, exist_ok=True)
    images = generate_content.render_post(p, out, p["size"])
    p["images"] = [str(i.relative_to(common.OUTPUT.parent)) for i in images]
    (out / "post.json").write_text(json.dumps(p))
    return p


# ---------------------------------------------------------------- brand voice + validation
def test_brand_voice_limits():
    limits, brief = common.brand_voice()
    assert limits["max_hashtags"] == 8 and limits["min_hashtags"] == 3 and "guaranteed" in limits["forbidden_phrases"]
    assert "Chennai" in brief and "Never" in brief


def test_valid_post_passes():
    assert common.validate_post(GOOD, topics=[]) == []


@pytest.mark.parametrize("change,expect", [
    ({"caption": "Start with HDFC Flexi Cap this month."}, "AMC"),
    ({"caption": "This category gave 12% returns."}, "returns"),
    ({"caption": "A risk-free way to save."}, "risk"),
    ({"hashtags": ["#a1"] * 2}, "hashtags"),
    ({"hashtags": ["#One", "#Two", "no hash"]}, "bad hashtag"),
    ({"hashtags": [f"#Tag{i}" for i in range(9)]}, "9 hashtags"),
    ({"slides": [{"headline": "Rs 500 x 12 = Rs 6,000."}], "image_prompts": ["x"]}, "illustration"),
    ({"slides": [], "image_prompts": []}, "0 slides"),
    ({"image_prompts": ["only one"]}, "one image prompt per slide"),
    ({"topic": None}, "topic missing"),
    ({"caption": "We pick the best fund for you."}, "fund"),
])
def test_invalid_posts_fail(change, expect):
    probs = " | ".join(common.validate_post({**GOOD, **change}, topics=[]))
    assert expect.lower() in probs.lower(), probs


def test_duplicate_topic_fails():
    assert "topic too close" in " ".join(common.validate_post(GOOD, topics=["A three-step salary day routine for your SIP date"]))
    assert common.validate_post(GOOD, topics=["Emergency fund before investing"]) == []


def test_past_topics_include_the_daily_pipeline(sandbox):
    (sandbox / "public" / "posts_v2" / "2026-12-01.json").write_text(json.dumps({"topic": "Emergency fund first"}))
    hist = [{"topic": "Old autopilot topic", "status": "published"}, {"topic": "Dry run only", "status": "dry_run"}]
    assert common.past_topics(hist) == ["Old autopilot topic", "Emergency fund first"]


def test_redact_hides_secrets(monkeypatch):
    monkeypatch.setenv("IG_ACCESS_TOKEN", "EAAB-secret-token-value")
    s = common.redact("error at https://x/y?access_token=abc123&x=1 with EAAB-secret-token-value")
    assert "abc123" not in s and "EAAB-secret-token-value" not in s and "***" in s


# ---------------------------------------------------------------- generation (Anthropic mocked)
def test_generate_retries_with_feedback_then_succeeds(sandbox):
    bad = json.dumps({**GOOD, "caption": "Guaranteed growth for you."})
    gen = fake_llm(bad, json.dumps(GOOD))
    post, probs = generate_content.generate("2027-01-05", call=gen)
    assert probs == [] and post["topic"] == GOOD["topic"] and post["size"] == "portrait"
    assert len(gen.calls) == 2 and "fix these problems" in gen.calls[1][-1]["content"]


def test_generate_gives_up_after_two_attempts(sandbox):
    post, probs = generate_content.generate("2027-01-05", call=fake_llm("not json at all"))
    assert post is None and "invalid JSON" in probs[0]


def test_prompt_lists_used_topics_and_rules():
    system, user = generate_content.build_prompt("BRIEF", {"max_slides": 5}, ["Topic A"])
    assert "BRIEF" in system and "never name a fund" in system and "- Topic A" in user


def test_main_writes_valid_output(sandbox, monkeypatch):
    monkeypatch.setattr(generate_content.llm, "call", fake_llm(json.dumps(GOOD)))
    assert generate_content.main(["--date", "2027-01-05"]) == 0
    post, probs = validate_output.check("2027-01-05")
    assert probs == [] and len(post["images"]) == 2
    with Image.open(common.OUTPUT.parent / post["images"][0]) as im:
        assert im.size == (1080, 1350) and im.format == "JPEG"


def test_main_respects_the_kill_switch(sandbox, monkeypatch):
    monkeypatch.setenv("AGENT_PAUSED", "true")
    monkeypatch.setattr(generate_content.llm, "call", lambda *a, **k: pytest.fail("no API call when paused"))
    assert generate_content.main(["--date", "2027-01-05"]) == 1


def test_image_dimensions_are_enforced(tmp_path):
    p = tmp_path / "x.jpg"
    Image.new("RGB", (1000, 1000)).save(p, "JPEG")
    assert "not 1080x1350 or 1080x1080" in common.validate_images([p])[0]
    Image.new("RGB", (1080, 1080)).save(p, "JPEG")
    assert common.validate_images([p], "square") == [] and "expected 1080x1350" in common.validate_images([p])[0]


# ---------------------------------------------------------------- publishing (Graph API mocked)
class FakeGraph:
    def __init__(self, timeout_on_publish=False):
        self.posts, self.gets, self.n = [], [], 0
        self.timeout_on_publish = timeout_on_publish

    def _resp(self, data):
        r = requests.Response()
        r.status_code = 200
        r._content = json.dumps(data).encode()
        return r

    def post(self, url, data=None, headers=None, timeout=None):
        assert "access_token" not in url and headers["Authorization"].startswith("Bearer ")
        self.posts.append((url, data))
        if url.endswith("/media_publish"):
            if self.timeout_on_publish:
                raise requests.Timeout("read timed out")
            return self._resp({"id": "MEDIA1"})
        self.n += 1
        return self._resp({"id": f"C{self.n}"})

    def get(self, url, params=None, headers=None, timeout=None):
        assert "access_token" not in url and "access_token" not in (params or {})
        self.gets.append(url)
        return self._resp({"status_code": "FINISHED"})


@pytest.fixture
def graph(monkeypatch):
    g = FakeGraph()
    monkeypatch.setattr(publish_instagram.requests, "post", g.post)
    monkeypatch.setattr(publish_instagram.requests, "get", g.get)
    return g


def go_live(monkeypatch):
    monkeypatch.setenv("AUTO_POST", "true")
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("IG_USER_ID", "1789")
    monkeypatch.setenv("IG_ACCESS_TOKEN", "EAAB-test-token")


def test_dry_run_is_the_default(sandbox, graph, monkeypatch):
    make_output()
    monkeypatch.setenv("AUTO_POST", "true")          # AUTO_POST alone is not enough: DRY_RUN defaults to true
    code, entry = publish_instagram.run("2027-01-05")
    assert code == 0 and entry["status"] == "dry_run" and graph.posts == []
    saved = common.load_history()
    assert saved[-1]["status"] == "dry_run" and set(saved[-1]) >= {"date", "topic", "caption", "media_urls", "ig_media_id", "status"}
    assert "ARN-366802" in saved[-1]["caption"] and saved[-1]["media_urls"][0].startswith("https://raw.githubusercontent.com/")


def test_live_carousel_publishes_once_and_records(sandbox, graph, monkeypatch):
    make_output()
    go_live(monkeypatch)
    code, entry = publish_instagram.run("2027-01-05", sleep=lambda s: None, wait_url=lambda u: True)
    assert code == 0 and entry["status"] == "published" and entry["ig_media_id"] == "MEDIA1"
    kinds = [(u.rsplit("/", 1)[-1], d.get("media_type"), d.get("is_carousel_item")) for u, d in graph.posts]
    assert kinds == [("media", None, "true"), ("media", None, "true"), ("media", "CAROUSEL", None), ("media_publish", None, None)]
    assert graph.posts[2][1]["children"] == "C1,C2" and "ARN-366802" in graph.posts[2][1]["caption"]
    assert all("public/autopilot/2027-01-05/slide_" in u for u in entry["media_urls"])
    # a second run the same day does nothing
    graph.posts.clear()
    assert publish_instagram.run("2027-01-05", sleep=lambda s: None, wait_url=lambda u: True) == (0, None)
    assert graph.posts == []


def test_live_single_image(sandbox, graph, monkeypatch):
    make_output(post={**GOOD, "slides": GOOD["slides"][:1], "image_prompts": GOOD["image_prompts"][:1]})
    go_live(monkeypatch)
    code, entry = publish_instagram.run("2027-01-05", sleep=lambda s: None, wait_url=lambda u: True)
    assert code == 0 and [u.rsplit("/", 1)[-1] for u, _ in graph.posts] == ["media", "media_publish"]
    assert "image_url" in graph.posts[0][1] and "media_type" not in graph.posts[0][1]


def test_publish_timeout_is_never_retried(sandbox, monkeypatch):
    g = FakeGraph(timeout_on_publish=True)
    monkeypatch.setattr(publish_instagram.requests, "post", g.post)
    monkeypatch.setattr(publish_instagram.requests, "get", g.get)
    make_output()
    go_live(monkeypatch)
    code, entry = publish_instagram.run("2027-01-05", sleep=lambda s: None, wait_url=lambda u: True)
    assert code == 1 and entry["status"] == "unknown_timeout"
    assert sum(1 for u, _ in g.posts if u.endswith("/media_publish")) == 1
    assert publish_instagram.run("2027-01-05", sleep=lambda s: None, wait_url=lambda u: True) == (0, None)
    assert sum(1 for u, _ in g.posts if u.endswith("/media_publish")) == 1


def test_live_skips_when_the_daily_pipeline_already_posted(sandbox, graph, monkeypatch):
    make_output()
    go_live(monkeypatch)
    (sandbox / "public" / "posts_v2" / "2027-01-05.json").write_text(json.dumps({"published": {"instagram_media_id": "X"}}))
    assert publish_instagram.run("2027-01-05", sleep=lambda s: None, wait_url=lambda u: True) == (0, None)
    assert graph.posts == []
    monkeypatch.setenv("ALLOW_SECOND_DAILY_POST", "true")
    assert publish_instagram.run("2027-01-05", sleep=lambda s: None, wait_url=lambda u: True)[1]["status"] == "published"


def test_live_respects_kill_switch_and_profile_check(sandbox, graph, monkeypatch):
    make_output()
    go_live(monkeypatch)
    monkeypatch.setenv("AGENT_PAUSED", "true")
    assert publish_instagram.run("2027-01-05", sleep=lambda s: None) == (0, None) and graph.posts == []
    monkeypatch.delenv("AGENT_PAUSED")
    monkeypatch.setenv("FLAG_PROFILE_DISCLOSURE_CHECK", "1")
    monkeypatch.setattr("agent_v2.profile_check.config", lambda path=None: {"registered_name": None})
    monkeypatch.setattr("agent_v2.profile_check.fetch", lambda *a: {"instagram": "ARN-366802"})
    assert publish_instagram.run("2027-01-05", sleep=lambda s: None)[0] == 1 and graph.posts == []


def test_invalid_output_is_never_published(sandbox, graph, monkeypatch):
    p = make_output()
    p["caption"] = "Buy this fund now."
    (common.OUTPUT / "2027-01-05" / "post.json").write_text(json.dumps(p))
    go_live(monkeypatch)
    assert publish_instagram.run("2027-01-05")[0] == 1 and graph.posts == []


def test_graph_errors_are_redacted(monkeypatch):
    monkeypatch.setenv("IG_ACCESS_TOKEN", "EAAB-very-secret")
    r = requests.Response()
    r.status_code = 400
    r._content = json.dumps({"error": {"message": "bad token EAAB-very-secret"}}).encode()
    with pytest.raises(publish_instagram.PublishError) as e:
        publish_instagram._check(r)
    assert "EAAB-very-secret" not in str(e.value)


def test_stage_copies_images_for_hosting(sandbox):
    make_output()
    assert publish_instagram.stage("2027-01-05") == 0
    assert (sandbox / "public" / "autopilot" / "2027-01-05" / "slide_2.jpg").exists()


# ---------------------------------------------------------------- token check (Graph mocked)
def _r(data, code=200):
    r = requests.Response()
    r.status_code = code
    r._content = json.dumps(data).encode()
    return r


def test_token_never_expires(monkeypatch):
    monkeypatch.setenv("IG_ACCESS_TOKEN", "t0ken-value")
    monkeypatch.setenv("META_APP_ID", "1")
    monkeypatch.setenv("META_APP_SECRET", "s")
    problem, info = refresh_token.status(get=lambda *a, **k: _r({"data": {"is_valid": True, "expires_at": 0}}))
    assert problem is None and "never expires" in info


def test_token_expiring_soon_warns(monkeypatch):
    monkeypatch.setenv("IG_ACCESS_TOKEN", "t0ken-value")
    monkeypatch.setenv("META_APP_ID", "1")
    monkeypatch.setenv("META_APP_SECRET", "s")
    now = datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)
    exp = int((now + datetime.timedelta(days=5)).timestamp())
    problem, _ = refresh_token.status(now=now, get=lambda *a, **k: _r({"data": {"is_valid": True, "expires_at": exp}}))
    assert problem and "5 days" in problem


def test_token_estimated_from_issue_date(monkeypatch):
    for k in ("META_APP_ID", "META_APP_SECRET"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("IG_ACCESS_TOKEN", "t0ken-value")
    monkeypatch.setenv("IG_TOKEN_KIND", "facebook_login")
    monkeypatch.setenv("IG_TOKEN_ISSUED_ON", "2026-11-10")
    now = datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)
    problem, _ = refresh_token.status(now=now, get=lambda *a, **k: _r({"id": "1"}))
    assert problem and "2027-01-09" in problem
    problem, _ = refresh_token.status(now=now, get=lambda *a, **k: _r({"error": {}}, 400))
    assert "does not work" in problem


def test_refresh_is_local_only_and_never_prints_the_token(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("IG_ACCESS_TOKEN", "old-token-value")
    monkeypatch.setenv("IG_TOKEN_KIND", "instagram_login")
    monkeypatch.setenv("CI", "true")
    assert refresh_token.main(["--refresh", "--out", str(tmp_path / "t")]) == 1
    monkeypatch.delenv("CI")
    monkeypatch.setattr(refresh_token.requests, "get", lambda *a, **k: _r({"access_token": "NEW-token-value", "expires_in": 5184000}))
    assert refresh_token.main(["--refresh", "--out", str(tmp_path / "t")]) == 0
    assert (tmp_path / "t").read_text() == "NEW-token-value" and "NEW-token-value" not in capsys.readouterr().out
