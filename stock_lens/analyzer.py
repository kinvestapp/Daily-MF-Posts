"""Pull fundamentals and price history from yfinance (zero LLM tokens) and compute fair value."""
from __future__ import annotations

import time
from statistics import median
from typing import Optional

import pandas as pd
import yfinance as yf

from . import config
from .valuation import estimate_fair_value


def _num(x) -> Optional[float]:
    try:
        x = float(x)
        return None if pd.isna(x) else x
    except (TypeError, ValueError):
        return None


def _row(df: pd.DataFrame, *names: str) -> Optional[pd.Series]:
    if df is None or df.empty:
        return None
    for n in names:
        if n in df.index:
            s = df.loc[n].dropna()
            if not s.empty:
                return s.sort_index()  # oldest -> newest
    return None


def _historical_pe(income: pd.DataFrame, hist: pd.DataFrame) -> Optional[float]:
    """Median P/E at each fiscal year end: price after the year end / that year's diluted EPS."""
    eps = _row(income, "Diluted EPS", "Basic EPS")
    if eps is None or hist.empty:
        return None
    closes = hist["Close"]
    closes.index = closes.index.tz_localize(None)
    pes = []
    for dt, e in eps.items():
        if e <= 0:
            continue
        after = closes[closes.index >= pd.Timestamp(dt)]
        if not after.empty:
            pes.append(float(after.iloc[0]) / float(e))
    pes = [p for p in pes if 0 < p < 200]
    return median(pes) if pes else None


def _cagr(series: Optional[pd.Series]) -> Optional[float]:
    if series is None or len(series) < 2 or series.iloc[0] <= 0 or series.iloc[-1] <= 0:
        return None
    years = len(series) - 1
    return (series.iloc[-1] / series.iloc[0]) ** (1 / years) - 1


def analyze(symbol: str, retries: int = 2) -> dict:
    """Return a compact metrics dict for an NSE symbol (without the .NS suffix)."""
    t = yf.Ticker(f"{symbol}.NS")
    for attempt in range(retries + 1):
        try:
            info = t.info or {}
            hist = t.history(period="5y", auto_adjust=False)
            break
        except Exception:
            if attempt == retries:
                raise
            time.sleep(5 * (attempt + 1))
    if hist.empty:
        raise ValueError(f"No price history for {symbol}")

    income, balance, cashflow = t.income_stmt, t.balance_sheet, t.cashflow
    price = _num(info.get("currentPrice")) or _num(info.get("regularMarketPrice")) or float(hist["Close"].iloc[-1])

    # Free cash flow: mean of the last 3 annual figures smooths capex lumps.
    fcf_row = _row(cashflow, "Free Cash Flow")
    fcf = float(fcf_row.iloc[-3:].mean()) if fcf_row is not None else _num(info.get("freeCashflow"))

    # ROCE = EBIT / (total assets - current liabilities)
    ebit, assets, cur_liab = _row(income, "EBIT"), _row(balance, "Total Assets"), _row(balance, "Current Liabilities")
    roce = None
    if ebit is not None and assets is not None and cur_liab is not None:
        cap_employed = assets.iloc[-1] - cur_liab.iloc[-1]
        roce = float(ebit.iloc[-1] / cap_employed) if cap_employed > 0 else None

    d2e = _num(info.get("debtToEquity"))
    one_year = hist[hist.index >= hist.index[-1] - pd.Timedelta(days=365)]["Close"]
    total_debt, total_cash = _num(info.get("totalDebt")) or 0.0, _num(info.get("totalCash")) or 0.0

    m = {
        "symbol": symbol,
        "name": info.get("longName") or info.get("shortName") or symbol,
        "sector": info.get("sector") or "Unknown",
        "industry": info.get("industry") or "",
        "summary": (info.get("longBusinessSummary") or "")[:600],
        "price": round(price, 2),
        "market_cap_cr": round((_num(info.get("marketCap")) or 0) / 1e7),
        "high_52w": round(_num(info.get("fiftyTwoWeekHigh")) or float(one_year.max()), 2),
        "low_52w": round(_num(info.get("fiftyTwoWeekLow")) or float(one_year.min()), 2),
        "pe": _num(info.get("trailingPE")),
        "eps": _num(info.get("trailingEps")),
        "bvps": _num(info.get("bookValue")),
        "roe": _num(info.get("returnOnEquity")),
        "roce": roce,
        "debt_to_equity": d2e / 100 if d2e is not None else None,  # yfinance reports a percentage
        "revenue_growth": _num(info.get("revenueGrowth")),
        "earnings_growth": _num(info.get("earningsGrowth")),
        "revenue_cagr": _cagr(_row(income, "Total Revenue")),
        "fcf": fcf,
        "shares": _num(info.get("sharesOutstanding")),
        "net_debt": total_debt - total_cash,
        "historical_pe": _historical_pe(income, hist),
        "industry_pe": config.SECTOR_PE.get(info.get("sector"), config.DEFAULT_SECTOR_PE),
        "return_1y": round((float(one_year.iloc[-1]) / float(one_year.iloc[0]) - 1) * 100, 1),
        "prices_1y": [round(float(x), 2) for x in one_year.resample("W").last().dropna()],
    }
    if m["pe"] is None and m["eps"] and m["eps"] > 0:
        m["pe"] = price / m["eps"]
    m["valuation"] = estimate_fair_value(m)
    if m["valuation"] is None:
        raise ValueError(f"Not enough data to value {symbol}")
    return m


def llm_payload(m: dict) -> dict:
    """The only numbers the LLM ever sees: a handful of pre-computed figures."""
    pct = lambda x: None if x is None else round(x * 100, 1)  # noqa: E731
    v = m["valuation"]
    return {
        "company": m["name"],
        "ticker": m["symbol"],
        "sector": m["sector"],
        "industry": m["industry"],
        "business": m["summary"][:300],
        "mcap_cr": m["market_cap_cr"],
        "price": m["price"],
        "ret_1y_pct": m["return_1y"],
        "pe": round(m["pe"], 1) if m["pe"] else None,
        "industry_pe": m["industry_pe"],
        "roe_pct": pct(m["roe"]),
        "rev_growth_pct": pct(m["revenue_growth"]),
        "debt_equity": round(m["debt_to_equity"], 2) if m["debt_to_equity"] is not None else None,
        "fair_value": v["fair_value"],
        "verdict": v["label"],
        "gap_pct": v["gap_pct"],
    }
