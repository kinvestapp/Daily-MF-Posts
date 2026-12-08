"""Pick one Nifty LargeMidcap 250 stock at random, never repeating within a 250-post cycle."""
from __future__ import annotations

import csv
import io
import json
import random
from datetime import date
from typing import Optional

import requests

from . import config

NSE_CSV_URLS = [
    "https://www.niftyindices.com/IndexConstituent/ind_niftylargemidcap250list.csv",
    "https://archives.nseindia.com/content/indices/ind_niftylargemidcap250list.csv",
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36",
    "Accept": "text/csv,*/*",
}


def _parse_csv(text: str) -> list[dict]:
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        if r.get("Symbol"):
            rows.append({"symbol": r["Symbol"], "name": r.get("Company Name", r["Symbol"]), "industry": r.get("Industry", "")})
    return rows


def _from_niftystocks() -> list[dict]:
    try:
        from niftystocks import ns  # optional dependency

        syms = ns.get_nifty_largemidcap250()  # type: ignore[attr-defined]
        return [{"symbol": s.replace(".NS", ""), "name": s, "industry": ""} for s in syms]
    except Exception:
        return []


def get_constituents() -> list[dict]:
    """NSE CSV -> niftystocks -> last good cached copy. Refreshes the cache on success."""
    for url in NSE_CSV_URLS:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=20)
            resp.raise_for_status()
            rows = _parse_csv(resp.text)
            if len(rows) >= 200:
                config.STATE_DIR.mkdir(parents=True, exist_ok=True)
                config.CONSTITUENTS_CACHE.write_text(resp.text, encoding="utf-8")
                return rows
        except requests.RequestException:
            continue
    rows = _from_niftystocks()
    if len(rows) >= 200:
        return rows
    if config.CONSTITUENTS_CACHE.exists():
        return _parse_csv(config.CONSTITUENTS_CACHE.read_text(encoding="utf-8"))
    raise RuntimeError("Could not load Nifty LargeMidcap 250 constituents from NSE, niftystocks or cache.")


def load_history() -> dict:
    if config.HISTORY_FILE.exists():
        return json.loads(config.HISTORY_FILE.read_text(encoding="utf-8"))
    return {"posted": []}


def save_history(history: dict) -> None:
    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    config.HISTORY_FILE.write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8")


def record_post(symbol: str, permalink: Optional[str] = None) -> None:
    history = load_history()
    history["posted"].append({"symbol": symbol, "date": date.today().isoformat(), "permalink": permalink})
    save_history(history)


def pick_candidates(n: int = 3, seed: Optional[int] = None) -> list[dict]:
    """Return up to n random, not-recently-posted constituents (extras are fallbacks if data is missing)."""
    universe = get_constituents()
    recent = {p["symbol"] for p in load_history()["posted"][-config.REPEAT_WINDOW:]}
    pool = [s for s in universe if s["symbol"] not in recent] or universe  # whole index covered: new cycle
    rng = random.Random(seed)
    return rng.sample(pool, min(n, len(pool)))
