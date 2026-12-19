"""Anjali series, section 2: the fund-category explainer rules (agent_v2/fund_rules.py)."""
import pytest
import yaml

from agent_v2 import anjali, fund_rules
from agent_v2.flags import ROOT

RULES = yaml.safe_load((ROOT / "content" / "fund_category_rules.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("text", [
    "HDFC Flexi Cap Fund is a good start.",
    "Start with Parag Parikh.",
    "#ICICIPrudentialMutualFund",
    "#HDFCMutualFund",
    "#hdfcmf",
    "SBI Small Cap",
    "Nippon India Index Fund",
    "Quant Mutual Fund",
    "LIC MF large cap fund",
    "Mirae Asset Large Cap",
    "The best fund for beginners.",
    "Our top 5 funds this year.",
    "Top performing mutual funds",
    "Buy this fund before Friday.",
    "Time to sell your fund units.",
    "Pick a fund from this list.",
    "We recommend this scheme.",
    "Here is our recommended SIP.",
    "This category gave 12% returns.",
    "CAGR of 14 over five years.",
    "Past performance shows steady gains.",
    "Your SIP could grow to Rs 10 lakh.",
    "Rs 500 a month can become Rs 5 lakh.",
    "A corpus of Rs 25 lakh by 60.",
    "It grew 3x in ten years.",
    "Mixed-asset funds outperform FDs.",
    "60% equity is ideal.",
])
def test_fund_rules_catch(text):
    assert fund_rules.lint_text(text), text


@pytest.mark.parametrize("text", [
    "Rs 500 a month. Where does it go?",
    "A mixed-asset category fund usually holds more than one asset type.",
    "In India, SEBI regulates mutual funds.",
    "Rs 500 x 12 = Rs 6,000 invested in a year. Your contributions only. For illustration only.",
    "Questions to ask before choosing any fund:",
    "Pick a date just after salary day.",
    "Pick an amount that fits after rent and essentials.",
    "Small monthly amounts can become part of something much bigger.",
    "Hypothetical category split, not any fund or recommendation",
    "Save this before your next SIP.",
    "Amma kept her savings in LIC policies and gold.",      # LIC without a fund word is the insurer
    "We had a union meeting at work.",
    "Free onboarding session this month, link in bio.",
    "#Navigate #Routine #SIPBasics #NammaChennai #Taxis",
])
def test_fund_rules_allow(text):
    assert fund_rules.lint_text(text) == [], (text, fund_rules.lint_text(text))


def test_percentages_only_inside_a_labelled_split():
    text = "70% equity, 20% debt, 10% gold"
    assert "percentage outside a labelled hypothetical split" in fund_rules.lint_text(text)
    assert fund_rules.lint_text(text, allow_percent=True) == []
    full = text + "\n" + fund_rules.SPLIT_LABEL + "\n" + fund_rules.ILLUSTRATION_NOTE
    assert fund_rules.split_problems(full, {"equity": 70, "debt": 20, "gold": 10}) == []
    assert len(fund_rules.split_problems(text, {"equity": 70, "debt": 20, "gold": 10})) == 2
    assert fund_rules.split_problems(full, {"equity": 70, "debt": 20}) == ["hypothetical split does not add up to 100"]


def test_split_label_is_not_read_as_a_recommendation():
    assert fund_rules.lint_text(fund_rules.SPLIT_LABEL) == []
    assert fund_rules.lint_text("This fund is our recommendation.")


def test_category_rules_data_is_itself_clean():
    for c in RULES["categories"].values():
        assert fund_rules.lint_text(c["name"] + ". " + c["usually_holds"]) == [], c
        assert "usually" in c["usually_holds"].lower() or c["usually_holds"].split()[0] in ("Shares", "Gold,", "Very", "The")
    for q in RULES["questions_before_choosing_any_fund"]:
        assert fund_rules.lint_text(q) == [], q
    assert RULES["labels"]["split"] == fund_rules.SPLIT_LABEL
    assert RULES["labels"]["illustration"] == fund_rules.ILLUSTRATION_NOTE


def test_explainer_template_uses_only_approved_patterns():
    tpl = anjali.load_template(ROOT / "templates" / "fund_category_explainer.yaml")
    assert anjali.structure_problems(tpl) == []
    (post,) = anjali.posts(tpl)
    splits = [u for u in post["units"] if u["hypothetical_split"]]
    assert len(splits) == 1
    assert fund_rules.split_problems(anjali.unit_text(splits[0]), splits[0]["hypothetical_split"]) == []
    for label, text in anjali.post_texts(post):
        is_split = any(anjali.unit_text(u) == text for u in splits)
        assert fund_rules.lint_text(text, allow_percent=is_split) == [], label
    questions = [lbl for u in post["units"] for lbl in u["labels"] if lbl.endswith("?")]
    assert questions == RULES["questions_before_choosing_any_fund"]


def test_amc_list_has_the_large_fund_houses():
    names = {n for n, _ in fund_rules._amc_patterns()}
    for must in ("HDFC", "ICICI Prudential", "SBI", "Nippon", "Kotak", "Axis", "Aditya Birla", "UTI", "Mirae",
                 "DSP", "Parag Parikh", "Motilal Oswal", "Tata", "Bandhan", "Edelweiss", "Quant"):
        assert must in names, must


def test_amc_list_parses_the_same_without_pyyaml():
    """The frozen compliance-guard workflow has no PyYAML; the fallback parser must read the same names."""
    import yaml
    text = fund_rules.AMC_YAML.read_text(encoding="utf-8")
    assert fund_rules._simple_lists(text) == yaml.safe_load(text)
