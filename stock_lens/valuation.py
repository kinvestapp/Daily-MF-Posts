"""Deterministic fair-value models. Pure functions only: no network, fully unit-tested."""
from __future__ import annotations

import math
from statistics import mean, median
from typing import Optional

from . import config


def graham_number(eps: Optional[float], bvps: Optional[float]) -> Optional[float]:
    """Benjamin Graham's ceiling price: sqrt(22.5 * EPS * book value per share)."""
    if not eps or not bvps or eps <= 0 or bvps <= 0:
        return None
    return math.sqrt(22.5 * eps * bvps)


def dcf_per_share(
    fcf: Optional[float],
    shares: Optional[float],
    growth: float,
    net_debt: float = 0.0,
    discount: float = config.COST_OF_EQUITY,
    terminal_growth: float = config.TERMINAL_GROWTH,
    years: int = 10,
) -> Optional[float]:
    """Two-stage DCF on free cash flow.

    Years 1-5 grow at `growth`, years 6-10 fade linearly to `terminal_growth`,
    then a Gordon-growth terminal value. Returns equity value per share.
    """
    if not fcf or not shares or fcf <= 0 or shares <= 0 or discount <= terminal_growth:
        return None
    growth = max(min(growth, config.MAX_STAGE1_GROWTH), 0.0)
    half = years // 2
    cf, pv = fcf, 0.0
    for t in range(1, years + 1):
        g = growth if t <= half else growth - (growth - terminal_growth) * (t - half) / (years - half)
        cf *= 1 + g
        pv += cf / (1 + discount) ** t
    terminal = cf * (1 + terminal_growth) / (discount - terminal_growth)
    pv += terminal / (1 + discount) ** years
    equity = pv - (net_debt or 0.0)
    if equity <= 0:
        return None
    return equity / shares


def pe_multiple_value(
    eps: Optional[float], historical_pe: Optional[float], sector_pe: Optional[float]
) -> Optional[float]:
    """EPS x the average of the stock's own historical P/E and its sector P/E (bounded 8-60)."""
    if not eps or eps <= 0:
        return None
    pes = [p for p in (historical_pe, sector_pe) if p and p > 0]
    if not pes:
        return None
    fair_pe = min(max(mean(pes), 8.0), 60.0)
    return eps * fair_pe


def blend(values: dict) -> Optional[dict]:
    """Average the usable model values after removing outliers (>2.5x or <0.4x the median)."""
    usable = {k: v for k, v in values.items() if v is not None and v > 0 and math.isfinite(v)}
    if not usable:
        return None
    mid = median(usable.values())
    kept = {k: v for k, v in usable.items() if 0.4 * mid <= v <= 2.5 * mid} if len(usable) >= 3 else usable
    return {"fair_value": mean(kept.values()), "used": sorted(kept), "dropped": sorted(set(usable) - set(kept))}


def verdict(price: float, fair_value: float, band: float = config.FAIR_BAND, style: str = None) -> dict:
    """Margin of safety and label. gap_pct > 0 means upside to fair value."""
    style = style or config.VERDICT_STYLE
    gap = (fair_value - price) / price
    if gap > band:
        key = "under"
    elif gap < -band:
        key = "over"
    else:
        key = "fair"
    style = style if style in ("standard", "soft") else "standard"
    labels = {
        "standard": {"under": "Undervalued", "fair": "Fairly Valued", "over": "Overvalued"},
        "soft": {"under": "Below model value", "fair": "Near model value", "over": "Above model value"},
    }[style]
    return {"key": key, "label": labels[key], "style": style, "gap_pct": round(gap * 100, 1), "ratio": price / fair_value}


def estimate_fair_value(m: dict) -> Optional[dict]:
    """Run every applicable model on an analyzer metrics dict and blend them."""
    is_financial = m.get("sector") == "Financial Services"
    growth_inputs = [g for g in (m.get("earnings_growth"), m.get("revenue_growth"), m.get("revenue_cagr")) if g is not None]
    growth = median(growth_inputs) if growth_inputs else 0.08
    sector_pe = config.SECTOR_PE.get(m.get("sector"), config.DEFAULT_SECTOR_PE)

    models = {
        "Graham": graham_number(m.get("eps"), m.get("bvps")),
        "P/E multiple": pe_multiple_value(m.get("eps"), m.get("historical_pe"), sector_pe),
        # FCF is not meaningful for banks/NBFCs: skip DCF for them.
        "DCF": None if is_financial else dcf_per_share(m.get("fcf"), m.get("shares"), growth, m.get("net_debt") or 0.0),
    }
    b = blend(models)
    if not b or not m.get("price"):
        return None
    v = verdict(m["price"], b["fair_value"])
    return {
        "fair_value": round(b["fair_value"], 2),
        "models": {k: (round(x, 2) if x else None) for k, x in models.items()},
        "used": b["used"],
        "dropped": b["dropped"],
        "growth_assumption": round(max(min(growth, config.MAX_STAGE1_GROWTH), 0.0), 3),
        "sector_pe": sector_pe,
        **v,
    }
