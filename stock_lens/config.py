"""Central configuration: paths, brand tokens, model settings. Everything tunable lives here or in .env."""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:  # python-dotenv is optional in CI (secrets come from env)
    pass

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent
STATE_DIR = ROOT / "data" / "stock_lens"
PUBLIC_DIR = ROOT / "public" / "stock_lens"   # committed, so Meta can fetch images from raw.githubusercontent.com
OUTPUT_DIR = ROOT / "output" / "stock_lens"   # local / dry-run renders (gitignored)
TEMPLATE_DIR = PKG / "templates"
ASSETS_DIR = PKG

HISTORY_FILE = STATE_DIR / "posted_history.json"
CONSTITUENTS_CACHE = STATE_DIR / "constituents_cache.csv"
REPEAT_WINDOW = 250  # no repeat until the whole index has been covered

# ---- Brand -------------------------------------------------------------
BRAND = {
    "name": "K-Invest Lens",
    "parent": "K-Invest",
    "handle": os.getenv("IG_HANDLE", "@kinvest.app"),
    "bg": "#0B0F19",
    "emerald": "#10B981",
    "amber": "#F59E0B",
    "red": "#F43F5E",
}
SLIDE_W, SLIDE_H = 1080, 1350  # 4:5 portrait
REEL_W, REEL_H = 1080, 1920

# "standard" -> Undervalued / Fairly Valued / Overvalued
# "soft"     -> Below model value / Near model value / Above model value (lower regulatory risk)
VERDICT_STYLE = os.getenv("VERDICT_STYLE", "standard").lower()

CAPTION_CTA = os.getenv(
    "CAPTION_CTA",
    "Stock-picking is hard work. Want a diversified SIP instead? DM us \"SIP\" 💬",
)

# ---- LLM ---------------------------------------------------------------
LLM_MODEL = os.getenv("LLM_MODEL", "claude-haiku-5-5")
LLM_MAX_OUTPUT_TOKENS = 900  # input ~450 + output <=900 keeps a run under 1.5k tokens
LLM_PRICE = (0.10, 0.50)  # USD per 1M tokens, for the shared usage log

# ---- Valuation assumptions (India) -------------------------------------
COST_OF_EQUITY = 0.12      # discount rate for DCF
TERMINAL_GROWTH = 0.05     # long-run nominal growth
MAX_STAGE1_GROWTH = 0.18
FAIR_BAND = 0.15           # +/-15% around fair value = "fairly valued"

# Approximate sector median trailing P/E for Indian listed companies (Yahoo sector names).
# yfinance has no industry P/E, so this table stands in for it. Review it every quarter.
SECTOR_PE = {
    "Financial Services": 18,
    "Technology": 28,
    "Healthcare": 32,
    "Consumer Defensive": 45,
    "Consumer Cyclical": 35,
    "Industrials": 38,
    "Basic Materials": 22,
    "Energy": 14,
    "Utilities": 20,
    "Communication Services": 30,
    "Real Estate": 35,
}
DEFAULT_SECTOR_PE = 25
