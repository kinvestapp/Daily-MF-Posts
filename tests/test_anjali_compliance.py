"""Anjali series, section 3: compliance linter, publish gate, pending regulation, profile disclosure check.

These fail the build if: a named fund or AMC appears in content, a return percentage or growth figure appears,
a template lacks the footer, the disclaimer or the 'For illustration only' note, a scarcity line does not name
onboarding or a webinar, or a template is set to auto-publish while still pending compliance review.
"""
import copy
import json

import pytest

from agent_v2 import alerts, anjali, anjali_gate, compliance, fund_rules, profile_check
from agent_v2.flags import ROOT

TEMPLATES = anjali.load_all()
REEL = TEMPLATES["reel_anjali_30s"]


def reel():
    return copy.deepcopy(REEL)


def issues_with(mutate, tpl=None):
    t = tpl or reel()
    mutate(t)
    return " | ".join(anjali_gate.lint_template(t))


# ---------------------------------------------------------------- the real templates
@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_every_template_is_clean(name):
    assert anjali_gate.lint_template(TEMPLATES[name]) == []


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_templates_stay_pending_while_the_regulation_is_open(name):
    c = TEMPLATES[name]["compliance"]
    if anjali_gate.regulation_status() == "open":
        assert c["status"] == "pending_review" and c["auto_publish"] is False


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_templates_carry_the_hard_coded_footer_and_disclaimer(name):
    legal = TEMPLATES[name]["legal"]
    assert legal["footer"] == "ARN-366802 | AMFI-registered Mutual Fund Distributor | www.assetplus.in/mfd/ARN-366802"
    assert legal["disclaimer"] == ("Mutual Fund investments are subject to market risks, read all scheme related "
                                   "documents carefully")
    assert legal["illustration_note"] == "For illustration only"
    assert set(compliance.REQUIRED_FOOTER) <= set(legal["footer"].split(" | ") + [legal["disclaimer"]] +
                                                  [legal["footer"].split(" | ")[0]])


def test_regulation_record_and_owner_resolution():
    text = (ROOT / "compliance" / "pending_regulation.md").read_text(encoding="utf-8")
    assert "Common Advertisement Code" in text and "June 2026" in text
    if anjali_gate.regulation_status() == "resolved":
        assert "| resolved | owner |" in text, "only the owner resolves it, and the log says so"


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_approved_templates_name_their_reviewer_and_never_auto_publish_unreviewed(name):
    c = TEMPLATES[name]["compliance"]
    if c["status"] == "approved":
        assert c["reviewed_by"] and c["reviewed_on"]
    else:
        assert c["auto_publish"] is False


# ---------------------------------------------------------------- each required failure
@pytest.mark.parametrize("line", ["Start with HDFC Flexi Cap.", "Parag Parikh holds this mix.", "#NipponIndiaMF"])
def test_named_fund_or_amc_fails(line):
    assert "names an AMC or scheme" in issues_with(lambda t: t["segments"][4].update(on_screen=line))


def test_amc_name_in_caption_alt_text_or_hashtags_fails(tmp_path):
    assert "names an AMC or scheme" in issues_with(lambda t: t.update(caption=t["caption"] + " Like SBI MF."))
    assert "names an AMC or scheme" in issues_with(lambda t: t.update(alt_text="Kotak fund jars"))


@pytest.mark.parametrize("line", ["This mix returned 12% a year.", "Category CAGR: 14%.",
                                  "Rs 500 a month could grow to Rs 5 lakh.", "Past performance: steady."])
def test_return_percentage_or_growth_figure_fails(line):
    out = issues_with(lambda t: t["segments"][9].update(on_screen=line))
    assert any(k in out for k in ("returns or performance", "growth projection", "percentage", "banned:"))


@pytest.mark.parametrize("key,msg", [("footer", "footer missing"), ("disclaimer", "disclaimer missing"),
                                     ("illustration_note", "'For illustration only' note missing")])
def test_template_without_footer_disclaimer_or_illustration_note_fails(key, msg):
    assert msg in issues_with(lambda t: t["legal"].pop(key))
    assert msg in issues_with(lambda t: t["legal"].update({key: "something else"}))


@pytest.mark.parametrize("line", ["Only 20 seats left, join now.", "Limited spots: DM us.", "Last chance this week."])
def test_scarcity_without_onboarding_or_webinar_fails(line):
    assert "scarcity" in issues_with(lambda t: t["segments"][8].update(on_screen=line))


def test_scarcity_hook_must_name_onboarding_or_webinar():
    out = issues_with(lambda t: t["segments"][8].update(on_screen="Free session this month, link in bio.",
                                                        tanglish="Free session indha maasam, link in bio."))
    assert "scarcity hook must mention one of ['onboarding', 'webinar']" in out
    assert issues_with(lambda t: t["segments"][8].update(
        on_screen="Free webinar this month, link in bio.", tanglish="Free webinar indha maasam, link in bio.")) == ""


@pytest.mark.parametrize("status", ["pending_review", None])
def test_auto_publish_while_pending_review_fails(status):
    def m(t):
        t["compliance"]["auto_publish"] = True
        t["compliance"]["status"] = status
    assert "auto_publish is on while the template is pending compliance review" in issues_with(m)


def test_approved_status_is_refused_while_the_regulation_is_open():
    t = reel()
    t["compliance"].update(status="approved", reviewed_by="owner", reviewed_on="2027-01-05")
    assert any("must stay pending_review" in i for i in anjali_gate.lint_template(t, regulation="open"))
    assert anjali_gate.lint_template(t, regulation="resolved") == []
    t["compliance"]["auto_publish"] = True
    assert any("auto_publish must be false" in i for i in anjali_gate.lint_template(t, regulation="open"))


def test_split_without_labels_fails():
    out = issues_with(lambda t: t["segments"][5].update(labels=[]))
    assert "without the label" in out and "without 'For illustration only'" in out


def test_number_example_without_illustration_note_in_the_same_segment_fails():
    out = issues_with(lambda t: t["segments"][7].update(labels=["Your contributions only"]))
    assert "number example without 'For illustration only' in the same segment" in out


def test_percentage_outside_the_split_fails():
    assert "percentage outside" in issues_with(lambda t: t["segments"][4].update(on_screen="Usually 70% equity."))


def test_retention_curve_cannot_be_on_screen_or_placed():
    assert "retention curve" in issues_with(lambda t: t["segments"][1].update(on_screen="Watch the retention curve!"))
    assert "analytics measure" in issues_with(lambda t: t["segments"][1]["terms"].append("retention_curve"))


@pytest.mark.parametrize("line", ["Save tax with ELSS.", "Section 80C explained."])
def test_tax_content_is_on_hold(line):
    assert "tax content is on hold" in issues_with(lambda t: t["segments"][9].update(on_screen=line))


@pytest.mark.parametrize("line", ["Join 10,000 families who started.", "Thousands of investors in Chennai agree."])
def test_social_proof_numbers_fail(line):
    assert "social-proof number" in issues_with(lambda t: t["segments"][2].update(on_screen=line))


def test_testimonial_claims_fail():
    assert "testimonial" in issues_with(lambda t: t["segments"][6].update(on_screen="Anjali invested in this last year."))
    assert "testimonial" in issues_with(lambda t: t["segments"][6].update(on_screen="A real customer story."))


def test_authority_hook_only_states_allowed_facts():
    out = issues_with(lambda t: t["segments"][5].update(on_screen="Experts agree this is the safest mix.",
                                                        tanglish="Experts agree this is the safest mix."))
    assert "allowed regulatory fact" in out
    assert "banned:" in issues_with(lambda t: t["segments"][5].update(on_screen="Regulated by SEBI.",
                                                                      tanglish="Regulated by SEBI."))


def test_envy_hook_must_be_framed_as_contributions():
    out = issues_with(lambda t: t["segments"][7].update(on_screen="Start at 25 and beat your friends.",
                                                        tanglish="25-la start pannunga.", labels=[]))
    assert "envy hook must mention" in out


def test_tanglish_versions_are_linted_too():
    assert "[tanglish]" in issues_with(lambda t: t["segments"][3].update(tanglish="Best fund idhu dhaan."))


def test_template_without_a_flag_fails():
    assert "no feature flag" in issues_with(lambda t: t.pop("flag"))


# ---------------------------------------------------------------- publish gate
def test_only_owner_approved_templates_can_publish_and_never_automatically():
    for t in TEMPLATES.values():
        ok, reasons = anjali_gate.can_publish(t, manual=True)
        if t["compliance"]["status"] != "approved":
            assert not ok and "template is pending compliance review" in " ".join(reasons)
        assert not anjali_gate.can_publish(t, manual=False)[0] or t["compliance"]["auto_publish"] is True
        assert not anjali_gate.can_publish(t, manual=True, regulation="open")[0]


def test_gate_opens_only_when_every_condition_holds(tmp_path, monkeypatch):
    approvals = tmp_path / "a.json"
    approvals.write_text(json.dumps([{"id": "A3", "status": "approved"}]))
    t = reel()
    t["compliance"].update(status="approved", reviewed_by="owner", reviewed_on="2027-01-05")
    monkeypatch.setenv("FLAG_ANJALI_TEMPLATES", "1")
    monkeypatch.setenv("FLAG_PROFILE_DISCLOSURE_CHECK", "0")
    monkeypatch.delenv("AGENT_PAUSED", raising=False)
    ok, reasons = anjali_gate.can_publish(t, manual=True, approvals_path=approvals, regulation="resolved")
    assert ok, reasons
    ok, reasons = anjali_gate.can_publish(t, manual=False, approvals_path=approvals, regulation="resolved")
    assert not ok and "auto_publish is off" in reasons[0]
    monkeypatch.setenv("FLAG_ANJALI_TEMPLATES", "0")
    assert not anjali_gate.can_publish(t, manual=True, approvals_path=approvals, regulation="resolved")[0]
    monkeypatch.setenv("FLAG_ANJALI_TEMPLATES", "1")
    monkeypatch.setenv("FLAG_PROFILE_DISCLOSURE_CHECK", "1")
    assert not anjali_gate.can_publish(t, manual=True, approvals_path=approvals, regulation="resolved")[0]
    assert anjali_gate.can_publish(t, manual=True, approvals_path=approvals, regulation="resolved", profile_ok=True)[0]
    monkeypatch.setenv("AGENT_PAUSED", "true")
    assert not anjali_gate.can_publish(t, manual=True, approvals_path=approvals, regulation="resolved", profile_ok=True)[0]


def test_regulation_status_reads_the_first_status_line(tmp_path):
    p = tmp_path / "r.md"
    p.write_text("# x\nstatus: resolved\n")
    assert anjali_gate.regulation_status(p) == "resolved"
    p.write_text("# x\nstatus: open\n")
    assert anjali_gate.regulation_status(p) == "open"
    assert anjali_gate.regulation_status(tmp_path / "missing.md") == "open"


# ---------------------------------------------------------------- profile disclosure check
def test_profile_missing_name_or_arn():
    good = "K Invest | Mutual fund basics for Chennai | Registered Name Here | ARN-366802"
    assert profile_check.missing(good, "Registered Name Here") == []
    assert profile_check.missing("ARN 366802 | registered  name here", "Registered Name Here") == []
    assert profile_check.missing("Registered Name Here", "Registered Name Here") == ["ARN-366802 not shown"]
    assert "not shown" in profile_check.missing("ARN-366802", "Registered Name Here")[0]
    assert "not configured" in profile_check.missing(good, None)[0]


def test_profile_check_is_a_no_op_while_its_flag_is_off(monkeypatch, tmp_path):
    monkeypatch.setenv("FLAG_PROFILE_DISCLOSURE_CHECK", "0")
    called = []
    assert profile_check.ok_to_publish(alerts.Alerts("t", path=tmp_path / "e.jsonl"), fetcher=lambda *a: called.append(1))
    assert not called


def test_profile_check_blocks_and_alerts_when_disclosure_is_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("FLAG_PROFILE_DISCLOSURE_CHECK", "1")
    monkeypatch.setenv("META_ACCESS_TOKEN", "x")
    monkeypatch.setenv("META_IG_USER_ID", "1")
    monkeypatch.setenv("META_PAGE_ID", "2")
    monkeypatch.setattr(profile_check, "config", lambda path=None: {"registered_name": "Reg Name", "arn": "ARN-366802"})
    al = alerts.Alerts("t", path=tmp_path / "e.jsonl")
    ok = profile_check.ok_to_publish(al, fetcher=lambda *a: {"instagram": "Reg Name ARN-366802", "facebook": "K Invest"})
    assert not ok and al.fresh and "facebook" in al.fresh[0]["error"]
    al = alerts.Alerts("t2", path=tmp_path / "e2.jsonl")
    assert profile_check.ok_to_publish(al, fetcher=lambda *a: {"instagram": "Reg Name | ARN-366802",
                                                               "facebook": "Reg Name, ARN: 366802"})

    def boom(*a):
        raise RuntimeError("network down")
    al = alerts.Alerts("t3", path=tmp_path / "e3.jsonl")
    assert not profile_check.ok_to_publish(al, fetcher=boom) and "could not read" in al.fresh[0]["error"]


def test_profile_registered_name_is_unset_until_the_owner_gives_it():
    cfg = json.loads((ROOT / "config" / "profile_disclosure.json").read_text())
    flags = json.loads((ROOT / "config" / "flags.json").read_text())
    assert cfg["arn"] == "ARN-366802"
    if not cfg["registered_name"]:
        assert flags["profile_disclosure_check"] is False


# ---------------------------------------------------------------- fund rules on all content (flag)
def test_fund_rules_reach_daily_posts_only_when_flagged(monkeypatch):
    post = {"caption": "Start with HDFC Flexi Cap.", "slides": []}
    monkeypatch.setenv("FLAG_FUND_RULES_ALL_CONTENT", "0")
    assert compliance.lint_post(post) == []
    monkeypatch.setenv("FLAG_FUND_RULES_ALL_CONTENT", "1")
    assert any("AMC" in i for i in compliance.lint_post(post))


def test_tax_placeholder_is_flagged_for_review():
    text = (ROOT / "content" / "placeholders" / "tax_explainer.md").read_text(encoding="utf-8")
    assert "needs owner review" in text.lower()
    approvals = {a["id"]: a for a in json.loads((ROOT / "data" / "approvals.json").read_text())}
    assert approvals["A6"]["status"] in ("pending", "declined")
    assert "tax content is on hold" in " ".join(fund_rules.content_issues("Save tax with ELSS."))
