"""E1 challenger "kinetic_hook": a full-bleed 9:16 opening frame for Reels.

The control Reel opens on a slow zoom of the 4:5 carousel cover inside a blurred frame: nothing moves enough to
stop a thumb, and the text is small on a phone. This opening:
  - fills the whole 1080x1920 frame with ONE bold line (the hook headline, a question or a number),
  - moves from frame 0 (a fast ease-out zoom "punch", then a slow push),
  - keeps text inside Instagram's Reels safe area (clear of the top bar and the caption/UI at the bottom),
  - is drawn by HTML/CSS like every other image (no image model), with the same hard-coded footer.
Switch off with flag kinetic_reel=false (config/flags.json); the experiment then records only slide_zoom.
"""
import os
from pathlib import Path

from . import themes
from .render import FOOTER_ID, FOOTER_RISK, _emphasis, _font_face, _logo_uri, esc

W, H = 1080, 1920
SAFE_TOP, SAFE_BOTTOM = 250, 420     # Instagram overlays: profile row on top, caption + buttons at the bottom

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:%(W)dpx;height:%(H)dpx;background:#0B1B3F;font-family:'InterK',Arial,sans-serif;-webkit-font-smoothing:antialiased}
.frame{position:relative;width:%(W)dpx;height:%(H)dpx;overflow:hidden;color:#fff;
  background:radial-gradient(1100px 900px at 100%% 0%%, rgba(212,162,76,.30), transparent 60%%),
             radial-gradient(900px 900px at 0%% 100%%, rgba(56,189,248,.16), transparent 60%%),
             linear-gradient(165deg,#0E2250 0%%,#0B1B3F 55%%,#08122B 100%%)}
.safe{position:absolute;left:72px;right:72px;top:%(T)dpx;bottom:%(B)dpx;display:flex;flex-direction:column;justify-content:center}
.kicker{align-self:flex-start;font-weight:800;font-size:34px;letter-spacing:.14em;text-transform:uppercase;color:#0B1B3F;
  background:linear-gradient(145deg,#F7D58E,#D4A24C);border-radius:99px;padding:14px 30px}
.h1{text-wrap:balance;font-weight:800;letter-spacing:-.03em;line-height:1.02;margin-top:48px;font-size:132px;color:#fff}
.h1 em{font-style:normal;color:#F2C879}
.bar{margin-top:56px;width:220px;height:14px;border-radius:99px;background:linear-gradient(90deg,#F7D58E,#D4A24C)}
.brand{position:absolute;left:72px;top:120px;background:#fff;border-radius:18px;padding:10px 16px}
.brand img{height:56px;display:block}
.footer{position:absolute;left:72px;right:72px;bottom:72px;color:rgba(255,255,255,.66);font-size:19px;line-height:1.5}
.footer b{font-weight:700;color:rgba(255,255,255,.78)}
""" % {"W": W, "H": H, "T": SAFE_TOP, "B": SAFE_BOTTOM}

FIT_JS = """
() => {
  const el = document.querySelector('.h1'), safe = document.querySelector('.safe');
  let size = 132;
  const over = () => safe.scrollHeight > safe.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1;
  while (over() && size > 72) { size -= 4; el.style.fontSize = size + 'px'; }
  return {fits: !over(), size};
}
"""


def card_html(slide):
    head = _emphasis(slide["headline"])
    kicker = esc(slide.get("kicker") or "")
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><style>{_font_face()}{CSS}</style></head>'
            f'<body><div class="frame"><div class="brand"><img src="{_logo_uri()}"></div>'
            f'<div class="safe">' + (f'<div class="kicker">{kicker}</div>' if kicker else "") +
            f'<div class="h1">{head}</div><div class="bar"></div></div>'
            f'<div class="footer"><b>{esc(FOOTER_ID)}</b><br>{esc(FOOTER_RISK)}</div></div></body></html>')


def render_hook_card(slide, out_path, theme=None):
    """Render the opening card. Returns (path, issues)."""
    from playwright.sync_api import sync_playwright

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        exe = os.environ.get("CHROMIUM_PATH")
        browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        page = browser.new_page(viewport={"width": W, "height": H})
        page.set_content(themes.apply(card_html(slide), theme), wait_until="load")
        page.evaluate("document.fonts.ready")
        fit = page.evaluate(FIT_JS)
        text = page.evaluate("document.body.innerText")
        page.screenshot(path=str(out_path), type="jpeg", quality=92)
        browser.close()
    issues = [] if fit["fits"] else [f"hook card headline does not fit even at {fit['size']}px"]
    issues += [f"hook card missing footer text {t!r}" for t in (FOOTER_ID, FOOTER_RISK) if t not in text]
    return str(out_path), issues
