"""Render slides to 1080x1350 (or 1080x1080) JPEGs with Pillow. All on-image text is drawn by code; every image
carries the hard-coded ARN footer and market-risk disclaimer."""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .common import FOOTER, ROOT, SIZES

FONTS = ROOT / "assets" / "fonts"
THEME = json.loads((ROOT / "themes" / "midnight_gold.json").read_text(encoding="utf-8"))["colors"]
LOGO = ROOT / "assets" / "logo.png"
MARGIN = 80


def _font(weight, size):
    return ImageFont.truetype(str(FONTS / f"inter-latin-{weight}-normal.woff2"), size)


def _wrap(draw, text, font, width):
    lines, cur = [], ""
    for word in str(text).split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=font) <= width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _fit(draw, text, weight, start, minimum, width, max_lines):
    size = start
    while size > minimum:
        font = _font(weight, size)
        lines = _wrap(draw, text, font, width)
        if len(lines) <= max_lines:
            return font, lines
        size -= 4
    font = _font(weight, minimum)
    return font, _wrap(draw, text, font, width)[:max_lines]


def render_slide(slide, index, total, out_path, size_name="portrait"):
    w, h = SIZES[size_name]
    im = Image.new("RGB", (w, h), THEME["bg2"])
    d = ImageDraw.Draw(im)
    for y in range(h):   # vertical gradient bg1 -> bg3
        t = y / h
        a, b = THEME["bg1"], THEME["bg3"]
        c = tuple(int(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t) for i in (1, 3, 5))
        d.line([(0, y), (w, y)], fill=c)
    if LOGO.exists():
        logo = Image.open(LOGO).convert("RGBA")
        logo.thumbnail((190, 84))
        x, y = w - MARGIN - logo.width, MARGIN - 24
        d.rounded_rectangle([x - 16, y - 10, x + logo.width + 16, y + logo.height + 10], radius=18, fill="#F7F3EA")
        im.paste(logo, (x, y), logo)
    d.text((MARGIN, MARGIN), f"{index}/{total}" if total > 1 else "K-Invest", font=_font(700, 30), fill=THEME["accent_light"])
    width = w - 2 * MARGIN
    font, lines = _fit(d, slide["headline"], 800, 92, 52, width, 5)
    y = int(h * 0.26)
    for line in lines:
        d.text((MARGIN, y), line, font=font, fill="#FFFFFF")
        y += int(font.size * 1.15)
    d.rectangle([MARGIN, y + 24, MARGIN + 120, y + 32], fill=THEME["accent"])
    if slide.get("body"):
        bfont, blines = _fit(d, slide["body"], 500, 44, 30, width, 4)
        y += 70
        for line in blines:
            d.text((MARGIN, y), line, font=bfont, fill=THEME["accent_lightest"])
            y += int(bfont.size * 1.3)
    ffont = _font(500, 21)
    fy = h - 130
    d.line([(MARGIN, fy - 22), (w - MARGIN, fy - 22)], fill=THEME["accent"], width=2)
    for line in _wrap(d, FOOTER, ffont, width):
        d.text((MARGIN, fy), line, font=ffont, fill="#D8DCE6")
        fy += 30
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, "JPEG", quality=92)
    return out_path


def render_post(post, out_dir, size_name="portrait"):
    slides = post["slides"]
    return [render_slide(s, i + 1, len(slides), Path(out_dir) / f"slide_{i + 1}.jpg", size_name)
            for i, s in enumerate(slides)]
