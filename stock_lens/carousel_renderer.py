"""Render the 3-slide carousel (HTML/CSS -> Playwright -> JPEG) and, optionally, a 9:16 Reel via ffmpeg.

All graphics (sparkline, gauge, badges, icons) are code-generated SVG, so every number on a slide is exact.
"""
from __future__ import annotations


import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import config

SECTOR_ICONS = {  # 24x24 stroke icons (hand-drawn paths, no external assets)
    "Financial Services": '<path d="M3 10h18L12 4 3 10zM5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18"/>',
    "Technology": '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/><rect x="9.5" y="9.5" width="5" height="5"/>',
    "Healthcare": '<rect x="3" y="3" width="18" height="18" rx="5"/><path d="M12 7v10M7 12h10"/>',
    "Consumer Defensive": '<path d="M4 7h16l-1.5 12a2 2 0 0 1-2 1.8H7.5a2 2 0 0 1-2-1.8L4 7z"/><path d="M9 7a3 3 0 0 1 6 0"/>',
    "Consumer Cyclical": '<path d="M3 13l2-5a2 2 0 0 1 1.9-1.3h10.2A2 2 0 0 1 19 8l2 5v4H3v-4z"/><circle cx="7.5" cy="17" r="1.8"/><circle cx="16.5" cy="17" r="1.8"/><path d="M3 13h18"/>',
    "Industrials": '<path d="M2 20V10l6 4V10l6 4V6h4l2 14H2z"/><path d="M6 17h2M11 17h2"/>',
    "Basic Materials": '<path d="M12 2l9 5v10l-9 5-9-5V7l9-5z"/><path d="M12 22V12M21 7l-9 5-9-5"/>',
    "Energy": '<path d="M13 2L4 14h7l-1 8 9-12h-7l1-8z"/>',
    "Utilities": '<path d="M12 2v6M8 8h8l-2 14h-4L8 8zM5 5l3 3M19 5l-3 3"/>',
    "Communication Services": '<path d="M5 12a7 7 0 0 1 14 0M8 12a4 4 0 0 1 8 0"/><circle cx="12" cy="13" r="1.5"/><path d="M12 14.5V22M9 22h6"/>',
    "Real Estate": '<path d="M3 21V9l6-4v16M9 21V3l12 5v13M3 21h18M13 10h4M13 14h4M13 18h4"/>',
}
DEFAULT_ICON = '<circle cx="12" cy="12" r="9"/><path d="M8 14l3-3 2 2 4-4"/>'


# ---- formatting ----------------------------------------------------------
def inr(x: Optional[float], decimals: int = None) -> str:
    """Indian digit grouping: 12,34,567.89"""
    if x is None:
        return "—"
    decimals = (0 if abs(x) >= 1000 else 2) if decimals is None else decimals
    neg, x = x < 0, abs(x)
    whole, _, frac = f"{x:.{decimals}f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    while len(head) > 2:
        tail = head[-2:] + "," + tail
        head = head[:-2]
    s = (head + "," + tail) if head else tail
    return ("-" if neg else "") + s + ("." + frac if frac else "")


def short_name(name: str) -> str:
    return re.sub(r"\s+(Limited|Ltd\.?|Pvt\.?)$", "", name.strip(), flags=re.I)


def sparkline(prices: list[float], low: float, high: float, w: int = 856, h: int = 250) -> dict:
    lo, hi = min(min(prices), low), max(max(prices), high)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    y = lambda p: h - (p - lo) / (hi - lo) * h  # noqa: E731
    step = w / max(len(prices) - 1, 1)
    pts = [(i * step, y(p)) for i, p in enumerate(prices)]
    line = "M" + " L".join(f"{a:.1f},{b:.1f}" for a, b in pts)
    return {
        "w": w, "h": h, "line": line,
        "area": f"{line} L{w},{h} L0,{h} Z",
        "last_x": pts[-1][0], "last_y": pts[-1][1],
        "high_y": y(high), "low_y": y(low),
        "up": prices[-1] >= prices[0],
    }


def gauge(ratio: float, band: float = config.FAIR_BAND) -> dict:
    lo, hi = 0.4, 1.8
    pos = lambda r: max(0.0, min(100.0, (r - lo) / (hi - lo) * 100))  # noqa: E731
    return {
        "under_end": pos(1 / (1 + band)),
        "fair_end": pos(1 / (1 - band)),
        "fv_pos": pos(1.0),
        "cmp_pos": pos(ratio),
    }


def tone(value, good, ok, higher_is_better=True) -> str:
    if value is None:
        return "muted"
    if not higher_is_better:
        value, good, ok = -value, -good, -ok
    return "good" if value >= good else ("ok" if value >= ok else "bad")


def metric_pills(m: dict) -> list[dict]:
    pe, ipe = m.get("pe"), m.get("industry_pe")
    roe = m["roe"] * 100 if m.get("roe") is not None else None
    rg = m["revenue_growth"] * 100 if m.get("revenue_growth") is not None else None
    de = m.get("debt_to_equity")
    pe_tone = "muted" if not pe else ("good" if pe < ipe * 0.9 else "bad" if pe > ipe * 1.1 else "ok")
    return [
        {"label": "P/E", "value": f"{pe:.1f}x" if pe else "—", "note": f"sector ~{ipe}x", "tone": pe_tone},
        {"label": "ROE", "value": f"{roe:.1f}%" if roe is not None else "—",
         "note": {"good": "strong", "ok": "decent", "bad": "weak"}.get(tone(roe, 15, 10), "n/a"), "tone": tone(roe, 15, 10)},
        {"label": "Revenue growth", "value": f"{rg:+.1f}%" if rg is not None else "—",
         "note": {"good": "fast", "ok": "steady", "bad": "slow"}.get(tone(rg, 12, 5), "n/a"), "tone": tone(rg, 12, 5)},
        {"label": "Debt / Equity", "value": f"{de:.2f}" if de is not None else "—",
         "note": {"good": "low", "ok": "moderate", "bad": "high"}.get(tone(de, 0.5, 1.0, False), "n/a for lenders" if m["sector"] == "Financial Services" else "n/a"),
         "tone": tone(de, 0.5, 1.0, False)},
    ]


def build_context(m: dict, copy: dict) -> dict:
    v = m["valuation"]
    rng = (m["high_52w"] - m["low_52w"]) or 1
    return {
        "brand": config.BRAND,
        "m": m, "v": v, "copy": copy,
        "inr": inr,
        "icon": SECTOR_ICONS.get(m["sector"], DEFAULT_ICON),
        "spark": sparkline(m["prices_1y"], m["low_52w"], m["high_52w"], h=170),
        "short_name": short_name(m["name"]),
        "range_pos": max(0, min(100, (m["price"] - m["low_52w"]) / rng * 100)),
        "gauge": gauge(v["ratio"]),
        "pills": metric_pills(m),
        "disclaimer": "Educational content only • Not SEBI-registered investment advice • DYOR",
    }


# ---- rendering -----------------------------------------------------------
def render_html(ctx: dict, slide: int) -> str:
    env = Environment(loader=FileSystemLoader(config.TEMPLATE_DIR), autoescape=select_autoescape(["html", "j2"]))
    return env.get_template("slide.html.j2").render(slide=slide, total=3, **ctx)


def render_slides(ctx: dict, out_dir: Path = config.OUTPUT_DIR) -> list[Path]:
    from playwright.sync_api import sync_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": config.SLIDE_W, "height": config.SLIDE_H}, device_scale_factor=1)
        for n in (1, 2, 3):
            html = render_html(ctx, n)
            (out_dir / f"slide_{n}.html").write_text(html, encoding="utf-8")
            page.set_content(html, wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            measure = "Math.max(...[...document.querySelectorAll('.wrap > *')].map(e => e.getBoundingClientRect().bottom))"
            for fit in ("tight", "tighter"):  # shrink text step by step until the slide fits
                if page.evaluate(measure) <= config.SLIDE_H + 1:
                    break
                page.evaluate(f"document.body.classList.add('{fit}')")
            bottom = page.evaluate(measure)
            if bottom > config.SLIDE_H + 1:
                print(f"[render] WARNING slide {n} still overflows by {bottom - config.SLIDE_H:.0f}px")
            path = out_dir / f"slide_{n}.jpg"  # Graph API accepts JPEG only
            page.screenshot(path=str(path), type="jpeg", quality=95, clip={"x": 0, "y": 0, "width": config.SLIDE_W, "height": config.SLIDE_H})
            paths.append(path)
        browser.close()
    return paths


def render_reel(slides: list[Path], out: Path, audio: Optional[Path] = None, per_slide: float = 4.0) -> Path:
    """3 slides -> 12 s 1080x1920 MP4 with crossfades. Optional royalty-free audio track."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found: install it (brew install ffmpeg / apt-get install ffmpeg)")
    fade, bg = 0.5, config.BRAND["bg"].lstrip("#")
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for s in slides:
        cmd += ["-loop", "1", "-t", str(per_slide + fade), "-i", str(s)]
    total = per_slide * len(slides) + fade
    cmd += (["-i", str(audio)] if audio else ["-f", "lavfi", "-t", str(total), "-i", "anullsrc=r=44100:cl=stereo"])
    pad = f"scale={config.REEL_W}:-2,pad={config.REEL_W}:{config.REEL_H}:(ow-iw)/2:(oh-ih)/2:0x{bg},setsar=1,fps=30,format=yuv420p"
    f = [f"[{i}:v]{pad}[v{i}]" for i in range(len(slides))]
    f.append(f"[v0][v1]xfade=transition=slideleft:duration={fade}:offset={per_slide}[x1]")
    f.append(f"[x1][v2]xfade=transition=slideleft:duration={fade}:offset={per_slide * 2}[vout]")
    a = len(slides)
    cmd += ["-filter_complex", ";".join(f), "-map", "[vout]", "-map", f"{a}:a",
            "-t", str(per_slide * len(slides)), "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    return out

