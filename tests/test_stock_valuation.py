import math

import pytest

from stock_lens import valuation as V


def test_graham_number_known_value():
    # sqrt(22.5 * 10 * 50) = 106.07
    assert V.graham_number(10, 50) == pytest.approx(106.066, rel=1e-4)


@pytest.mark.parametrize("eps,bvps", [(None, 50), (10, None), (-5, 50), (10, -1), (0, 50)])
def test_graham_number_invalid(eps, bvps):
    assert V.graham_number(eps, bvps) is None


def test_dcf_zero_growth_matches_gordon_formula():
    # With g = terminal = 0 the value is a perpetuity: FCF / r
    val = V.dcf_per_share(fcf=100, shares=10, growth=0.0, discount=0.10, terminal_growth=0.0)
    assert val == pytest.approx(100 / 0.10 / 10, rel=1e-9)


def test_dcf_net_debt_reduces_value_and_growth_increases_it():
    base = V.dcf_per_share(100, 10, 0.10)
    assert V.dcf_per_share(100, 10, 0.10, net_debt=200) == pytest.approx(base - 20)
    assert V.dcf_per_share(100, 10, 0.15) > base


def test_dcf_growth_is_capped():
    assert V.dcf_per_share(100, 10, 0.90) == V.dcf_per_share(100, 10, V.config.MAX_STAGE1_GROWTH)


@pytest.mark.parametrize("kwargs", [
    dict(fcf=-5, shares=10, growth=0.1), dict(fcf=100, shares=0, growth=0.1),
    dict(fcf=100, shares=10, growth=0.1, discount=0.04, terminal_growth=0.05),
    dict(fcf=1, shares=10, growth=0.0, net_debt=1e9),
])
def test_dcf_invalid_inputs(kwargs):
    assert V.dcf_per_share(**kwargs) is None


def test_pe_multiple_averages_and_bounds():
    assert V.pe_multiple_value(10, 20, 30) == pytest.approx(250)
    assert V.pe_multiple_value(10, 200, 200) == pytest.approx(600)   # capped at 60x
    assert V.pe_multiple_value(10, 2, 2) == pytest.approx(80)       # floored at 8x
    assert V.pe_multiple_value(10, None, 25) == pytest.approx(250)
    assert V.pe_multiple_value(-1, 20, 25) is None


def test_blend_drops_outliers():
    b = V.blend({"a": 100, "b": 110, "c": 1000})
    assert b["used"] == ["a", "b"] and b["dropped"] == ["c"]
    assert b["fair_value"] == pytest.approx(105)


def test_blend_ignores_missing_and_handles_empty():
    assert V.blend({"a": None, "b": 0, "c": float("nan")}) is None
    assert V.blend({"a": 100, "b": None})["fair_value"] == 100


@pytest.mark.parametrize("price,fv,key,gap", [(100, 130, "under", 30.0), (100, 105, "fair", 5.0), (100, 70, "over", -30.0)])
def test_verdict(price, fv, key, gap):
    v = V.verdict(price, fv, style="standard")
    assert v["key"] == key and v["gap_pct"] == gap and v["ratio"] == pytest.approx(price / fv)


def test_verdict_soft_labels():
    assert V.verdict(100, 130, style="soft")["label"] == "Below model value"


def _metrics(**over):
    m = dict(price=500, eps=25, bvps=150, sector="Industrials", historical_pe=22,
             fcf=8e9, shares=5e8, net_debt=1e9, earnings_growth=0.12, revenue_growth=0.10, revenue_cagr=0.11)
    m.update(over)
    return m


def test_estimate_fair_value_end_to_end():
    r = V.estimate_fair_value(_metrics())
    assert set(r["used"]) <= {"Graham", "P/E multiple", "DCF"} and len(r["used"]) >= 2
    assert r["fair_value"] > 0 and math.isfinite(r["gap_pct"])
    assert r["growth_assumption"] == pytest.approx(0.11)


def test_financials_skip_dcf():
    r = V.estimate_fair_value(_metrics(sector="Financial Services"))
    assert r["models"]["DCF"] is None and "DCF" not in r["used"]


def test_loss_making_company_returns_none_without_fcf():
    assert V.estimate_fair_value(_metrics(eps=-3, fcf=-1e9)) is None


def test_default_style_is_soft_and_template_follows():
    from stock_lens import config, valuation
    assert config.VERDICT_STYLE == "soft" or __import__("os").getenv("VERDICT_STYLE")
    v = valuation.verdict(100, 150, style="soft")
    assert v["style"] == "soft" and "model value" in v["label"]
    tpl = (config.TEMPLATE_DIR / "slide.html.j2").read_text(encoding="utf-8")
    assert "v.style == 'soft'" in tpl
