"""Anjali series, section 4: experiments E10 to E14 (registry, gate, slice limit, isolation, 3-second hold)."""
import copy
import datetime
import json

from agent_v2 import experiments, learner
from agent_v2.flags import ROOT

REG = json.loads((ROOT / "data" / "experiments.json").read_text())
NEW = {e["id"]: e for e in REG["experiments"] if e["id"] in ("E10", "E11", "E12", "E13", "E14")}


def test_the_five_experiments_are_registered_completely():
    assert set(NEW) == {"E10", "E11", "E12", "E13", "E14"}
    for e in NEW.values():
        for k in ("hypothesis", "arms", "control", "metric", "start", "stopping_rule", "max_days", "templates"):
            assert e.get(k), (e["id"], k)
        assert "result" in e and e["result"] is None
        assert e["status"] in ("queued", "running") and e["flag"] == "anjali_experiments"   # live registry
        assert e["control"] in e["arms"] and len(e["arms"]) == 2       # one variable, two arms
        assert e["scope"]["slice"] == "anjali"
        assert "0.90" in e["stopping_rule"] and "300" in e["stopping_rule"]
    assert NEW["E10"]["metric"] == "hold_3s" and NEW["E13"]["metric"] == "saves"
    assert NEW["E12"]["after"] == ["E2"]                               # one language test at a time
    assert NEW["E11"]["metric"] == "shares"                             # owner's proxy: follows per Reel is not reported


def test_planned_waves_never_run_more_than_two_on_the_slice():
    for day in range(0, 120):
        d = (datetime.date(2027, 1, 1) + datetime.timedelta(days=day)).isoformat()
        live = [e for e in NEW.values() if e["start"] <= d < e["planned_end"]]
        assert len(live) <= 2, (d, [e["id"] for e in live])


def test_only_experiments_on_approved_templates_start():
    """Owner switched the experiments on (2026-12-17). E10 uses only the approved Reel and starts; the others
    still wait for template review (E13, E14, E11) or for E2 (E12)."""
    d = copy.deepcopy(REG)
    experiments.start_queued(d, "2099-01-01")
    started = {e["id"] for e in d["experiments"] if e["id"] in NEW and e["status"] == "running"}
    assert "E10" in started and not started & {"E11", "E12", "E13", "E14"}
    reasons = " ".join(experiments.gate_reasons(NEW["E13"], d))
    assert "template checklist_carousel pending compliance review" in reasons
    with_flag_off = copy.deepcopy(REG)
    import os
    os.environ["FLAG_ANJALI_EXPERIMENTS"] = "0"
    try:
        assert "flag anjali_experiments is off" in " ".join(experiments.gate_reasons(NEW["E10"], with_flag_off))
    finally:
        del os.environ["FLAG_ANJALI_EXPERIMENTS"]


def test_slice_limit_is_two(monkeypatch):
    monkeypatch.setattr(experiments, "gate_reasons", lambda e, d=None: [])
    d = {"experiments": [{"id": f"X{i}", "variable": f"v{i}", "status": "queued", "start": "2027-01-01",
                          "scope": {"slice": "anjali"}} for i in range(3)], "defaults": {}}
    experiments.start_queued(d, "2027-01-02")
    assert [e["status"] for e in d["experiments"]] == ["running", "running", "queued"]


def test_wait_for_another_experiment():
    d = {"experiments": [{"id": "E2", "status": "running"}]}
    assert "waits for E2" in experiments.gate_reasons({"after": ["E2"]}, d)
    d["experiments"][0]["status"] = "finished"
    assert experiments.gate_reasons({"after": ["E2"]}, d) == []


def test_slice_rows_stay_out_of_other_experiments_and_vice_versa():
    rows = [{"date": "2027-01-12", "format": "reel", "variants": {}}, {"date": "2027-01-12", "format": "reel", "slice": "anjali"}]
    general = {"start": "2027-01-11", "scope": {"format": "reel"}}
    anj = {"start": "2027-01-11", "scope": {"format": "reel", "slice": "anjali"}}
    assert experiments.experiment_rows(general, rows) == [rows[0]]
    assert experiments.experiment_rows(anj, rows) == [rows[1]]


def test_hold_3s_is_a_beta_binomial_on_views_not_skipped():
    def row(arm, views, skip):
        return {"variants": {"anjali_opening": arm}, "reach": views, "m": {"views": views, "reels_skip_rate": skip}}
    rows = [row("slow_intro", 100, 90) for _ in range(6)] + [row("motion_first", 100, 60) for _ in range(6)]
    c = learner.compare(rows, "anjali_opening", "hold_3s", baseline="slow_intro")
    assert c["arms"]["slow_intro"]["events"] == 60 and c["arms"]["motion_first"]["events"] == 240
    assert c["arms"]["motion_first"]["p_beats_baseline"] > 0.99
    assert c["best"] == "motion_first"     # 600 views and 6 posts per arm: the v3 evidence rule is met
