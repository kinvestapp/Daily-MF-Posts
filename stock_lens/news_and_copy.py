"""Headlines from Google News RSS (free) + ONE structured Claude call for all slide copy and the caption."""
from __future__ import annotations

import json
import os
import re
from urllib.parse import quote_plus

import feedparser

from . import config

DISCLAIMER = "Educational content only • Not SEBI-registered investment advice • DYOR"


def _rss(query: str, n: int) -> list[str]:
    url = f"https://news.google.com/rss/search?q={quote_plus(query)}+when:7d&hl=en-IN&gl=IN&ceid=IN:en"
    feed = feedparser.parse(url)
    titles = []
    for e in feed.entries:
        title = re.sub(r"\s+-\s+[^-]+$", "", e.get("title", "")).strip()  # drop " - Publisher"
        if len(title.split()) >= 6 and title not in titles:  # skip junk like "Press Releases"
            titles.append(title[:100])
        if len(titles) >= n:
            break
    return titles


def fetch_headlines(m: dict) -> dict:
    """Top 5 headlines total: 2 company, 2 sector, 1 macro. Failures just yield fewer headlines."""
    short = re.sub(r"\b(Limited|Ltd\.?|Industries)\b", "", m["name"]).strip()
    try:
        company = _rss(f'"{short}" share', 2)
        sector = _rss(f"{m['industry'] or m['sector']} India", 2)
        macro = _rss("India economy OR RBI OR Sensex OR global markets", 1)
    except Exception:
        company, sector, macro = [], [], []
    return {"company": company, "sector": sector, "macro": macro}


# ---- One LLM call ------------------------------------------------------
SYSTEM = (
    "You write Instagram carousel copy for K-Invest Lens, an Indian fintech page for Gen-Z/millennial investors. "
    "Voice: punchy, smart, plain English, light Gen-Z slang, no cringe, max 1 emoji per field. "
    "Use ONLY the numbers given; never invent figures, targets or buy/sell calls. "
    "Tie the hook to the most relevant headline. Slides form one arc: hook -> numbers -> big picture. "
    "Tailwinds = industry or macro trends (use the news), never restated metrics. Risk = one concrete business/industry risk. "
    "Hard length limits: hook<=110 chars, each bullet<=70, bridges<=60, tailwinds/risk<=90, tldr<=120, "
    "caption<=300 chars without hashtags, 8-10 hashtags without '#'. No disclaimer (added later)."
)

SCHEMA = {
    "type": "object",
    "properties": {
        "hook": {"type": "string"},
        "what_they_do": {"type": "array", "items": {"type": "string"}},
        "slide2_bridge": {"type": "string"},
        "slide3_bridge": {"type": "string"},
        "tailwinds": {"type": "array", "items": {"type": "string"}},
        "risk": {"type": "string"},
        "tldr": {"type": "string"},
        "caption": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["hook", "what_they_do", "slide2_bridge", "slide3_bridge", "tailwinds", "risk", "tldr", "caption", "hashtags"],
    "additionalProperties": False,
}


def _budget_guard():
    try:
        from agent_v2 import llm  # the repo's shared API guard (usage log, monthly cap)
        return llm
    except ImportError:
        return None


def _clean(copy: dict) -> dict:
    """House style + compliance: no em/en dashes; reject hard-sell language."""
    def fix(s):
        return re.sub(r"\s*[\u2014\u2013]\s*", ", ", s) if isinstance(s, str) else s
    copy = {k: ([fix(x) for x in v] if isinstance(v, list) else fix(v)) for k, v in copy.items()}
    try:
        from agent_v2.compliance import lint_text
    except ImportError:
        return copy
    # % figures are inherent to stock data, so the MF-specific "% growth/returns" rules are skipped here.
    text = " ".join(str(x) for v in copy.values() for x in (v if isinstance(v, list) else [v]))
    bad = [p for p in lint_text(text) if "%" not in p]
    if bad:
        raise ValueError(f"copy failed compliance lint: {bad}")
    return copy


def generate_copy_llm(payload: dict, headlines: dict) -> tuple[dict, dict]:
    import anthropic

    guard = _budget_guard()
    if guard:
        guard._check_limits()  # shared per-run cap + MONTHLY_BUDGET_USD with agent_v2
    client = anthropic.Anthropic()
    user = json.dumps({"stock": payload, "news": headlines}, separators=(",", ":"), ensure_ascii=False)
    resp = client.messages.create(
        model=config.LLM_MODEL,
        max_tokens=config.LLM_MAX_OUTPUT_TOKENS,
        system=SYSTEM,
        thinking={"type": "disabled"},  # short copywriting: spend the output budget on the JSON
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": user}],
    )
    usage = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}
    print(f"[llm] {config.LLM_MODEL} in={usage['input_tokens']} out={usage['output_tokens']} stop={resp.stop_reason}")
    if guard:
        guard._calls_this_run += 1
        guard._log(config.LLM_MODEL, "stock_lens_copy", usage["input_tokens"], usage["output_tokens"])
    if resp.stop_reason != "end_turn":
        raise RuntimeError(f"LLM stopped with {resp.stop_reason}")
    text = next(b.text for b in resp.content if b.type == "text")
    return _clean(json.loads(text)), usage


def generate_copy_template(payload: dict, headlines: dict) -> dict:
    """Zero-token fallback used when no API key is set or the call fails."""
    v = payload
    name = re.sub(r"\s+(Limited|Ltd\.?)$", "", payload["company"])
    moved = "up" if v["ret_1y_pct"] >= 0 else "down"
    hook = (f"{name} is {moved} {abs(v['ret_1y_pct'])}% in a year. Our fair-value model says "
            f"{v['verdict'].lower()} ({v['gap_pct']:+}%). Hype or legit? 👀")
    return {
        "hook": hook,
        "what_they_do": [
            f"A ₹{v['mcap_cr']:,} Cr player in {v['industry'] or v['sector']}",
            f"Stock moved {v['ret_1y_pct']:+}% in the last 12 months",
        ],
        "slide2_bridge": "Vibes are free. Let's check the numbers.",
        "slide3_bridge": "Can the industry justify that price?",
        "tailwinds": [
            f"Sector headlines are active: {(headlines.get('sector') or ['demand trends in India'])[0][:70]}",
            "India's long-term consumption and capex cycle supports earnings growth",
        ],
        "risk": "Valuation, earnings misses or a market-wide correction can hit the stock hard",
        "tldr": f"{v['verdict']} on our blended model ({v['gap_pct']:+}%). Great story ≠ great price. Track, don't chase.",
        "caption": (
            f"{name} ({v['ticker']}) under the K-Invest Lens 🔍\n\n"
            f"CMP ₹{v['price']:,} vs model fair value ₹{v['fair_value']:,} → {v['verdict']} ({v['gap_pct']:+}%).\n"
            "Swipe for the story, the numbers and the big picture."
        ),
        "hashtags": ["KInvestLens", "StockMarketIndia", "NSE", "Nifty", "StocksToWatch", "ValueInvesting",
                     "PersonalFinance", "InvestingForBeginners", "FinanceReels", "MutualFunds"],
    }


def build_caption(copy: dict, payload: dict) -> str:
    tags = " ".join("#" + re.sub(r"[^A-Za-z0-9_]", "", h) for h in copy["hashtags"][:12])
    return (
        f"{copy['caption'].strip()}\n\n"
        f"📊 CMP ₹{payload['price']:,} | Fair value (model) ₹{payload['fair_value']:,} | {payload['verdict']}\n\n"
        f"{config.CAPTION_CTA}\n\n"
        f"⚠️ {DISCLAIMER}. Fair value is a mechanical model estimate, not a price target or recommendation.\n\n"
        f"{tags}"
    )[:2200]  # Instagram caption limit


def generate_copy(payload: dict, headlines: dict, use_llm: bool = True) -> tuple[dict, dict]:
    """Returns (copy, usage). Falls back to the template if the LLM is off or fails."""
    if use_llm and (os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN") or os.getenv("ANTHROPIC_PROFILE")):
        try:
            copy, usage = generate_copy_llm(payload, headlines)
            usage["source"] = "llm"
        except Exception as e:  # never let copywriting break the daily post
            print(f"[copy] LLM failed ({type(e).__name__}: {e}); using template copy")
            copy, usage = generate_copy_template(payload, headlines), {"source": "template"}
    else:
        copy, usage = generate_copy_template(payload, headlines), {"source": "template"}
    # Normalise list lengths so the slide layout never breaks.
    copy["what_they_do"] = (copy["what_they_do"] + ["", ""])[:2]
    copy["tailwinds"] = (copy["tailwinds"] + ["", ""])[:2]
    copy["caption_full"] = build_caption(copy, payload)
    return copy, usage
