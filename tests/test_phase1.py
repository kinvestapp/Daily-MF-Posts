"""Phase 1: honest learning (Bayesian learner, decision rule, experiment registry, report)."""
import datetime
import json
import random

from agent_v2 import experiments, learner, report, strategist


def row(date, reach, fmt="reel", lang="en", hook="hope", variants=None, **m):
    return {"date": date, "media_id": f"{date}-{fmt}-{reach}-{random.random()}", "format": fmt, "lang": lang,
            "hook": hook, "segment": "chennai_tn", "variants": variants or {}, "reach": reach,
            "m": {"reach": reach, **m}}


def days(n, start="2026-12-13"):
    d0 = datetime.date.fromisoformat(start)
    return [(d0 + datetime.timedelta(days=i)).isoformat() for i in range(n)]


def test_tiny_samples_never_make_a_winner():
    # the old planner's situation: one like on 2-5 accounts
    rows = [row(d, r, fmt="carousel", hook=h, likes=lk) for d, r, h, lk in
            [("2026-12-01", 3, "hope", 1), ("2026-12-02", 2, "humor", 0), ("2026-12-03", 4, "hope", 0),
             ("2026-12-04", 5, "curiosity", 1), ("2026-12-05", 3, "humor", 0)]]
    for metric in ("reach", "likes"):
        c = learner.compare(rows, "hook", metric)
        assert all(s["verdict"] in ("baseline", "not enough evidence") for s in c["arms"].values()), c
        assert c["best"] is None


def test_clear_difference_with_enough_reach_is_a_winner():
    rows = [row(d, 35 + i % 3, lang="en") for i, d in enumerate(days(10))]
    rows += [row(d, 90 + i % 5, lang="tanglish") for i, d in enumerate(days(10))]
    c = learner.compare(rows, "lang", "reach", baseline="en")
    t = c["arms"]["tanglish"]
    assert t["verdict"] == "winner" and t["p_beats_baseline"] >= 0.9 and c["best"] == "tanglish"
    assert t["ci90"][0] < t["estimate"] < t["ci90"][1]


def test_enough_posts_but_too_little_reach_is_not_enough():
    rows = [row(d, 2, lang="en") for d in days(8)] + [row(d, 9, lang="tanglish") for d in days(8)]
    c = learner.compare(rows, "lang", "reach", baseline="en")
    assert c["arms"]["tanglish"]["p_beats_baseline"] > 0.9
    assert c["arms"]["tanglish"]["verdict"] == "not enough evidence"   # 72 total reach < 300


def test_one_viral_outlier_does_not_decide():
    rows = [row(d, 20, lang="en") for d in days(8)]
    rows += [row(d, 400 if i == 0 else 18, lang="tanglish") for i, d in enumerate(days(8))]
    c = learner.compare(rows, "lang", "reach", baseline="en")
    assert c["arms"]["tanglish"]["verdict"] != "winner"


def test_rate_model_reports_per_thousand():
    rows = [row(d, 100, fmt="carousel", saved=2) for d in days(6)] + [row(d, 100, fmt="reel", saved=0) for d in days(6)]
    c = learner.compare(rows, "format", "saves", baseline="reel")
    assert 10 < c["arms"]["carousel"]["estimate"] < 30
    assert c["arms"]["carousel"]["verdict"] == "winner"


def test_load_posts_uses_most_mature_snapshot_and_skips_backfill(tmp_path):
    p = tmp_path / "m.jsonl"
    rs = [{"date": "2026-12-01", "media_id": "A", "window": "24h", "format": "reel", "metrics": {"reach": 5}},
          {"date": "2026-12-01", "media_id": "A", "window": "72h", "format": "reel", "metrics": {"reach": 9}},
          {"date": "2026-12-01", "media_id": "F", "window": "7d", "platform": "facebook", "format": "fb_post",
           "backfill": True, "metrics": {"fb_reach": 30}}]
    p.write_text("\n".join(json.dumps(r) for r in rs) + "\n")
    assert [r["reach"] for r in learner.load_posts(p)] == [9]
    assert learner.load_posts(p, platform="facebook") == []
    assert learner.load_posts(p, platform="facebook", include_backfill=True)[0]["reach"] == 30


def registry(tmp_path, **override):
    e = {"id": "E2", "variable": "lang", "status": "running", "start": "2026-12-13", "started_on": "2026-12-13",
         "arms": ["en", "tanglish"], "control": "en", "metric": "reach", "scope": {"format": "reel"},
         "max_days": 28, "max_posts_per_arm": 14, "hypothesis": "h"}
    e.update(override)
    d = {"defaults": {"reel_opening": "slide_zoom", "lang_tanglish_share": 0.34}, "experiments": [e,
         {"id": "E9", "variable": "lang", "status": "queued", "start": "2026-12-01", "arms": ["en", "x"], "control": "en",
          "metric": "reach", "hypothesis": "h2"}]}
    path = tmp_path / "exp.json"
    path.write_text(json.dumps(d))
    return path


def test_judge_finishes_winner_and_updates_default(tmp_path, monkeypatch):
    monkeypatch.setattr(experiments, "judge_themes", lambda rows=None: {"decisions": []})
    path = registry(tmp_path)
    rows = [row(d, 35, lang="en") for d in days(10)] + [row(d, 90 + i, lang="tanglish") for i, d in enumerate(days(10))]
    out = experiments.judge(path, rows, today="2026-12-30")
    d = experiments.load(path)
    e2 = d["experiments"][0]
    assert e2["status"] == "finished" and e2["kept"] == "tanglish" and "FINISHED" in out[0]
    assert d["defaults"]["lang_tanglish_share"] == 0.67
    assert d["experiments"][1]["status"] == "running"     # the queued test on the same variable starts next


def test_judge_keeps_control_when_inconclusive(tmp_path, monkeypatch):
    monkeypatch.setattr(experiments, "judge_themes", lambda rows=None: {"decisions": []})
    path = registry(tmp_path)
    rows = [row(d, 20 + i % 4, lang=("en" if i % 2 else "tanglish")) for i, d in enumerate(days(20))]
    experiments.judge(path, rows, today="2026-12-20")
    assert experiments.load(path)["experiments"][0]["status"] == "running"
    experiments.judge(path, rows, today="2027-01-20")
    e = experiments.load(path)["experiments"][0]
    assert e["status"] == "finished" and e["kept"] == "en" and "inconclusive" in e["result"]


def test_lang_plan_balanced_while_testing_and_share_after():
    d = {"experiments": [{"id": "E2", "variable": "lang", "status": "running", "arms": ["en", "tanglish"]}], "defaults": {}}
    plan = experiments.lang_plan(d, 8)
    assert plan.count("en") == plan.count("tanglish") == 4
    d = {"experiments": [], "defaults": {"lang_tanglish_share": 0.67}}
    plan = experiments.lang_plan(d, 6)
    assert plan.count("tanglish") == 4


def test_render_assignment_balances_within_language():
    d = {"experiments": [{"id": "E1", "variable": "reel_opening", "status": "running", "start": "2026-12-13",
                          "arms": ["slide_zoom", "kinetic_hook"]}], "defaults": {}}
    published = [{"date": "2026-12-13", "lang": "en", "variants": {"reel_opening": "slide_zoom"}},
                 {"date": "2026-12-14", "lang": "tanglish", "variants": {"reel_opening": "slide_zoom"}},
                 {"date": "2026-12-15", "lang": "tanglish", "variants": {"reel_opening": "kinetic_hook"}}]
    assert experiments.assign_render(d, {"lang": "en"}, [], published)["reel_opening"] == "kinetic_hook"
    assert experiments.assign_render(d, {"lang": "tanglish"}, [], published)["reel_opening"] == "slide_zoom"
    none = {"experiments": [], "defaults": {"reel_opening": "kinetic_hook"}}
    assert experiments.assign_render(none, {"lang": "en"}, [], [])["reel_opening"] == "kinetic_hook"


def test_strategist_never_exploits_without_a_winner(monkeypatch):
    monkeypatch.setattr(learner, "load_posts", lambda *a, **k: [row(d, 3, hook="hope") for d in days(3)])
    monkeypatch.setattr(experiments, "load", lambda path=None: {
        "experiments": [{"id": "E2", "variable": "lang", "status": "running", "arms": ["en", "tanglish"]}], "defaults": {}})
    monkeypatch.setattr(strategist, "nri_recent", lambda days=30: True)
    out, _ = strategist.plan(8, [], [], rng=random.Random(1))
    assert all(a["mode"] == "rotate" for a in out)
    chennai = [a["lang"] for a in out if a["segment"] == "chennai_tn"]
    assert abs(chennai.count("en") - chennai.count("tanglish")) <= 1


def test_report_has_both_platforms_uncertainty_and_one_question_per_approval(monkeypatch, tmp_path):
    rows = [row(d, 10 + i, lang="tanglish") for i, d in enumerate(days(7, "2026-12-07"))]
    monkeypatch.setattr(learner, "load_posts", lambda *a, **k: rows if k.get("platform", "instagram") == "instagram" else [])
    monkeypatch.setattr(report, "ACCOUNT", tmp_path / "none.jsonl")
    text, this, finished = report.build(today=datetime.date(2026, 12, 14))
    assert "### Instagram" in text and "### Facebook" in text
    assert "90% CI" in text and "Verdict" in text
    assert "## Approvals I need" in text
    assert this == (datetime.date(2026, 12, 7), datetime.date(2026, 12, 13))
