"""Render (and, on a person's request, publish) an Anjali Reel from an approved template.

    python -m agent_v2.anjali_reel --template reel_anjali_30s [--date D]             # render only
    python -m agent_v2.anjali_reel --template reel_anjali_30s --date D --publish     # publish what was rendered

Steps:
  1. Illustrations: one per scene in content/image_prompts.yaml, read from assets/anjali/scenes_v2/<scene>.jpg.
     They are made beforehand, outside the agent, by tools/anjali_illustrations.py (no text in them).
  2. Frames: 1080x1920, composed in code (Pillow): the picture full width with the K-Invest logo in its corner,
     the segment's text below it (never on it), labels and code-drawn split bars, and the legal band (footer,
     disclaimer, fictional-character note) on every frame, kept above the area the Reels caption covers.
  3. Video: ffmpeg, one clip per segment with its exact duration, the E10 opening on the first second,
     a royalty-free track from assets/audio.
  4. Meta: public/anjali/<date>.json with slice "anjali", the template, variants (E10 opening, E12 language,
     E14 hashtag set, E13 format, E11 packaging) so insights and the learner judge the experiments.

Publishing goes through anjali_gate.can_publish (flag, kill switch, owner approval, regulation, first-post
approval, profile check, clean lint) and only with --publish, which the workflow passes only when a person
starts it with publish=true. media_publish is called once and never retried.
"""
import argparse
import glob
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import anjali, anjali_gate, experiments, fund_rules
from .flags import ROOT, is_paused, pause_reason, today_ist

SCENES = ROOT / "assets" / "anjali" / "scenes_v2"
OUT = ROOT / "public" / "anjali"
FONTS = ROOT / "assets" / "fonts"
LOGO = ROOT / "assets" / "logo.png"
W, H, FPS = 1080, 1920, 30
ART = (1080, 1080)                    # square picture, full width
EMERALD, DEEP, GOLD, LIGHT_GOLD, PAPER = "#0E3B2E", "#082A20", "#D4A24C", "#F2C879", "#F7F3EA"
# Bright theme (owner, 19 Dec 2026): white page, emerald text and caption panel, gold accents.
BG, BG_EDGE, INK, MUTED = "#FFFFFF", "#EEF7F2", "#0E3B2E", "#3D4A45"
SPLIT_COLOURS = [GOLD, "#3FA27A", EMERALD]
# Layout (px). The picture is full width and nothing is ever drawn over it except the logo chip in its calm
# top-right corner: K stands at its bottom-left and was being covered by the old text panel (owner, 22 Dec 2026).
# Reels overlay the caption and buttons on roughly the bottom 200 px, so the legal band sits above that.
ILLU = (0, 0, W, 1080)
ACCENT = (0, 1080, W, 1090)
TITLE_Y = 1114
TEXT = (60, 1166, 1020, 1424)
LABELS = (60, 1436, 1020, 1556)
LEGAL = (60, 1570, 1020, 1712)
FICTION_NOTE = "Anjali is a fictional character. AI-generated images."   # the look is realistic, so say it on screen
ANJALI_VARIABLES = ("anjali_opening", "anjali_lang", "anjali_hashtags")
DEFAULTS = {"anjali_opening": "slow_intro", "anjali_lang": "en", "anjali_hashtags": None,
            "anjali_format": "reel", "anjali_packaging": "single_30s"}


# ---------------------------------------------------------------- illustrations
def scene_path(scene_id, root=None):
    return (Path(root) if root else SCENES) / f"{scene_id}.jpg"


def segment_scenes(tpl):
    return [s["visual"]["image"] for s in tpl.get("segments") or []]


def illustration_prompt(scene_id):
    ip = anjali.image_prompts()
    scene = next(s for s in ip["scenes"] if s["id"] == scene_id)
    return f"{ip['base']} Scene: {scene['scene']} Square 1:1 composition."


def ensure_illustrations(tpl, generate=None, root=None):
    """Paths of every scene the template needs. The agent never calls an image model (frozen compliance rule):
    illustrations are made beforehand by tools/anjali_illustrations.py and committed for review. `generate` is a
    hook for tests only."""
    paths, missing = {}, []
    for sid in dict.fromkeys(segment_scenes(tpl)):
        p = scene_path(sid, root)
        if not p.exists() and generate:
            generate(sid, p)
        (paths.__setitem__(sid, p) if p.exists() else missing.append(p.name))
    if missing:
        raise RuntimeError(f"illustrations missing: {missing}. Run tools/anjali_illustrations.py first.")
    return paths


# ---------------------------------------------------------------- frames
def _font(weight, size):
    return ImageFont.truetype(str(FONTS / f"inter-latin-{weight}-normal.woff2"), size)


def _wrap(draw, text, font, width):
    lines, cur = [], ""
    for word in str(text).split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=font) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    return lines + ([cur] if cur else [])


def _fit(draw, text, weight, start, minimum, width, max_lines):
    for size in range(start, minimum - 1, -2):
        font = _font(weight, size)
        lines = _wrap(draw, text, font, width)
        if len(lines) <= max_lines:
            return font, lines
    raise ValueError(f"text does not fit in {max_lines} lines at {minimum}px: {text[:60]!r}")


def _fit_box(draw, text, weight, start, minimum, width, height, spacing=1.18):
    """Largest size whose wrapped lines fit inside width x height."""
    for size in range(start, minimum - 1, -2):
        font = _font(weight, size)
        lines = _wrap(draw, text, font, width)
        if len(lines) * int(size * spacing) <= height:
            return font, lines
    raise ValueError(f"text does not fit in {width}x{height} at {minimum}px: {text[:60]!r}")


def _cover(im, size):
    tw, th = size
    scale = max(tw / im.width, th / im.height)
    im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    left, top = (im.width - tw) // 2, (im.height - th) // 2
    return im.crop((left, top, left + tw, top + th))


def _text_block(d, lines, font, x, y, fill, spacing=1.18):
    for line in lines:
        d.text((x, y), line, font=font, fill=fill)
        y += int(font.size * spacing)
    return y


def compose_frame(tpl, seg, illustration, lang="en"):
    """One 1080x1920 frame for a segment. Raises ValueError if any text does not fit (QA gate)."""
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im, "RGBA")
    for y in range(ACCENT[3], H):   # white, with a faint mint wash towards the bottom
        t = (y - ACCENT[3]) / (H - ACCENT[3])
        c = tuple(int(int(BG[i:i + 2], 16) * (1 - t) + int(BG_EDGE[i:i + 2], 16) * t) for i in (1, 3, 5))
        d.line([(0, y), (W, y)], fill=c)
    # picture, full width, never covered by text
    with Image.open(illustration) as ill:
        im.paste(_cover(ill.convert("RGB"), (ILLU[2] - ILLU[0], ILLU[3] - ILLU[1])), ILLU[:2])
    if LOGO.exists():
        logo = Image.open(LOGO).convert("RGBA")
        logo.thumbnail((170, 76))
        x, y = W - 64 - logo.width, 64
        d.rounded_rectangle([x - 18, y - 12, x + logo.width + 18, y + logo.height + 12], radius=20, fill=(255, 255, 255, 238))
        im.paste(logo, (x, y), logo)
    d.rectangle(ACCENT, fill=GOLD)
    # story title, then the overlay line
    title_font, title = _fit(d, tpl.get("title", ""), 700, 32, 24, TEXT[2] - TEXT[0], 1)
    d.text((TEXT[0], TITLE_Y), title[0], font=title_font, fill="#8A6112")
    main = seg.get("tanglish") if lang == "tanglish" and seg.get("tanglish") else seg["on_screen"]
    font, lines = _fit_box(d, main, 800, 84, 30, TEXT[2] - TEXT[0], TEXT[3] - TEXT[1])
    _text_block(d, lines, font, TEXT[0], TEXT[1], INK)
    # labels, split bars, series overlay
    y = LABELS[1]
    small = []
    if seg.get("hypothetical_split"):
        total = sum(seg["hypothetical_split"].values())
        x = LABELS[0]
        for (name, share), colour in zip(seg["hypothetical_split"].items(), SPLIT_COLOURS):
            w = round((LABELS[2] - LABELS[0]) * share / total)
            d.rectangle([x, y, x + w, y + 26], fill=colour)
            x += w
        y += 36
        small.append(seg["split_text"])
    small += list(seg.get("labels") or [])
    if seg.get("overlay_series"):
        small.append(seg["overlay_series"])
    if small:
        lf, ll = _fit_box(d, "  |  ".join(small), 700, 28, 20, LABELS[2] - LABELS[0], LABELS[3] - y, 1.3)
        _text_block(d, ll, lf, LABELS[0], y, INK, 1.3)
    # legal band on every frame
    d.line([(LEGAL[0], LEGAL[1]), (LEGAL[2], LEGAL[1])], fill=EMERALD, width=2)
    ff, fl = _fit_box(d, f"{fund_rules.FOOTER} | {fund_rules.DISCLAIMER}", 500, 22, 18, LEGAL[2] - LEGAL[0], 90, 1.32)
    y = _text_block(d, fl, ff, LEGAL[0], LEGAL[1] + 12, MUTED, 1.32)
    d.text((LEGAL[0], y + 4), FICTION_NOTE, font=_font(500, 20), fill=MUTED)
    return im


def render_frames(tpl, illustrations, out_dir, lang="en"):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for seg in tpl["segments"]:
        p = out_dir / f"{seg['id']}.png"
        compose_frame(tpl, seg, illustrations[seg["visual"]["image"]], lang).save(p, "PNG")
        paths.append(p)
    return paths


# ---------------------------------------------------------------- video
def _clip_filter(i, d, opening=None):
    frames = max(1, round(d * FPS))
    if opening == "motion_first":     # frame 0 already moving: fast ease-out zoom punch, as E1's kinetic hook
        z = f"1+0.06*pow(max(0,1-on/12),3)+0.0006*on"
        extra = ""
    elif opening == "slow_intro":     # gentle zoom, fade in from the background colour
        z = "1+0.0004*on"
        extra = f",fade=t=in:st=0:d=0.8:color={BG}"
    else:
        z = "1+0.0003*on"
        extra = ""
    return (f"[{i}:v]scale=2160:3840,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}"
            f":s={W}x{H}:fps={FPS},format=yuv420p,setsar=1{extra},trim=end_frame={frames},setpts=PTS-STARTPTS[v{i}]")


def build_video(frames, durations, out_path, opening="slow_intro", track=None, ffmpeg="ffmpeg"):
    """One clip per frame with its exact duration; the first clip carries the opening variant."""
    from .reel import pick_track
    track = track if track is not None else pick_track()
    total = sum(durations)
    cmd = [ffmpeg, "-y", "-loglevel", "error"]
    for f in frames:
        cmd += ["-loop", "1", "-framerate", str(FPS), "-i", str(f)]
    if track:
        cmd += ["-i", str(track)]
    parts = [_clip_filter(i, d, opening if i == 0 else None) for i, d in enumerate(durations)]
    parts.append("".join(f"[v{i}]" for i in range(len(frames))) + f"concat=n={len(frames)}:v=1:a=0[v]")
    if track:
        parts.append(f"[{len(frames)}:a]apad,atrim=0:{total},afade=t=in:d=0.5,afade=t=out:st={max(0, total - 1.5)}:d=1.5,"
                     f"asetpts=PTS-STARTPTS[a]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[v]"]
    if track:
        cmd += ["-map", "[a]", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2"]
    # Instagram only processes 8-bit 4:2:0 H.264 (High profile). Without -pix_fmt the fade filter left the
    # stream in 4:4:4, and the 19 Dec container never finished processing.
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-profile:v", "high",
            "-r", str(FPS), "-t", f"{total}",
            "-movflags", "+faststart", str(out_path)]
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(cmd, check=True)
    return Path(out_path), (str(Path(track).relative_to(ROOT)) if track else None)


def duration_of(path, ffprobe="ffprobe"):
    out = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


# ---------------------------------------------------------------- experiment variants
def published_metas(out_dir=None):
    metas = []
    for f in sorted(glob.glob(str(Path(out_dir or OUT) / "*.json"))):
        try:
            m = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (m.get("published") or {}).get("instagram_reel_id"):
            metas.append(m)
    return metas


def approved_languages(tpl):
    """Languages the owner approved for this story (`compliance.languages`); without the field, every version."""
    return (tpl.get("compliance") or {}).get("languages") or anjali.languages(anjali.posts(tpl)[0])


def assign_variants(d, tpl, metas):
    """Arms for this Reel. Each running Anjali experiment (by id order) picks its least-used arm among earlier
    published Anjali Reels in the same cell (same arms of the experiments assigned before it): a balanced
    factorial, so concurrent tests are not confounded. Variables with no running test get the control."""
    out, ran = {}, []
    for e in sorted(experiments.running(d), key=experiments._order):
        var = e["variable"]
        if (e.get("scope") or {}).get("slice") != "anjali" or var not in ANJALI_VARIABLES:
            continue
        # also_templates: further stories that join a running test once the owner approves them (publishing is
        # gated per template), without holding up the start as an unapproved entry in `templates` would
        if tpl["id"] not in (e.get("templates") or []) + (e.get("also_templates") or []):
            continue
        if var == "anjali_lang" and not set(e["arms"]) <= set(approved_languages(tpl)):
            continue      # never render a language the owner has not approved
        since = e.get("started_on") or e.get("start")
        c = {a: 0 for a in e["arms"]}
        for m in metas:
            mv = m.get("variants") or {}
            if m.get("date", "") < since or any(mv.get(k) != v for k, v in out.items()):
                continue
            if mv.get(var) in c:
                c[mv[var]] += 1
        out[var] = min(e["arms"], key=lambda a: (c[a], e["arms"].index(a)))
        ran.append(e["id"])
    variants = {**DEFAULTS, "anjali_hashtags": tpl.get("hashtag_set"), **out}
    if variants["anjali_lang"] == "tanglish" and "tanglish" not in anjali.languages(anjali.posts(tpl)[0]):
        variants["anjali_lang"] = "en"
    return variants, ran


def caption_for(tpl, variants):
    from .pipeline import CAPTION_FOOTER
    cap = tpl["caption_tanglish"] if variants["anjali_lang"] == "tanglish" and tpl.get("caption_tanglish") else tpl["caption"]
    tags = anjali.hashtag_sets()[variants["anjali_hashtags"] or tpl["hashtag_set"]]
    return cap.strip(), f"{cap.strip()}\n\n{' '.join(tags)}{CAPTION_FOOTER}"


# ---------------------------------------------------------------- render + publish
def public_video_url(reel_path, env=None):
    """jsDelivr URL of the committed Reel at this exact commit (served as video/mp4), or None outside Actions."""
    env = os.environ if env is None else env
    repo, sha = env.get("GITHUB_REPOSITORY"), env.get("GITHUB_SHA")
    if not repo or not sha:
        return None
    rel = Path(reel_path)
    rel = rel.relative_to(ROOT) if rel.is_absolute() and rel.is_relative_to(ROOT) else rel
    return f"https://cdn.jsdelivr.net/gh/{repo}@{sha}/{rel.as_posix()}"


def _upload(publish_v2, ig, token, reel, caption):
    """Instagram fetches the committed Reel from a public URL (the resumable upload was refused with
    ProcessingFailedError on 19 Dec); outside Actions, fall back to the resumable upload."""
    url = public_video_url(reel)
    if url:
        return publish_v2.upload_reel_url(ig, token, url, caption, tries=120)   # up to 10 min
    return publish_v2.upload_reel(ig, token, reel, caption, tries=120)
def load(name):
    return anjali.load_template(ROOT / "templates" / f"{name}.yaml")


def render(name, date_str, generate=None, exp_path=None, out_dir=None):
    tpl = load(name)
    if tpl.get("format") != "reel" or not tpl.get("segments"):
        raise ValueError(f"{name} is not a single Reel template")
    issues = anjali_gate.lint_template(tpl)
    if issues:
        raise RuntimeError(f"{name} fails the compliance linter: {issues[:3]}")
    out_dir = Path(out_dir or OUT)
    d = experiments.load(exp_path)
    experiments.start_queued(d, date_str)
    experiments.save(d, exp_path)
    variants, ran = assign_variants(d, tpl, published_metas(out_dir))
    illustrations = ensure_illustrations(tpl, generate)
    day = out_dir / date_str
    frames = render_frames(tpl, illustrations, day / "frames", variants["anjali_lang"])
    durations = [s["end"] - s["start"] for s in tpl["segments"]]
    seed = int(hashlib.sha256(f"{date_str}{name}".encode()).hexdigest(), 16)
    from .reel import pick_track
    import random
    reel, audio = build_video(frames, durations, day / "reel.mp4", variants["anjali_opening"],
                              track=pick_track(random.Random(seed)))
    got = duration_of(reel)
    if abs(got - sum(durations)) > 0.25:
        raise RuntimeError(f"Reel is {got:.2f} s, expected {sum(durations)} s")
    cover = day / "cover.jpg"
    Image.open(frames[0]).convert("RGB").save(cover, "JPEG", quality=90)
    caption, caption_full = caption_for(tpl, variants)
    first = tpl["segments"][0]
    meta = {"date": date_str, "template": name, "slice": "anjali", "format": "reel", "segment": tpl.get("segment"),
            "lang": variants["anjali_lang"], "hook": first["hooks"][0], "series": "ANJALI", "topic": tpl["title"],
            "variants": variants, "experiments": ran, "caption": caption, "caption_full": caption_full,
            "reel": str(reel.relative_to(ROOT)) if reel.is_relative_to(ROOT) else str(reel),
            "cover": str(cover.relative_to(ROOT)) if cover.is_relative_to(ROOT) else str(cover),
            "reel_audio": audio, "duration_s": round(got, 2), "published": {}}
    path = out_dir / f"{date_str}.json"
    if path.exists():   # a re-render keeps what was already published
        meta["published"] = json.loads(path.read_text(encoding="utf-8")).get("published") or {}
    _save(path, meta)
    print(f"[anjali] rendered {name} for {date_str}: {meta['reel']} ({got:.1f} s) variants={variants} experiments={ran}")
    return meta


def _save(path, meta):
    Path(path).write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def publish(name, date_str, upload=None, publish_fn=None, out_dir=None, profile_ok=None):
    """Publish the rendered Reel once. Returns the media id, or None when the gate refuses or a call fails.

    The upload (container + processing) may be re-run safely: nothing is live until media_publish. media_publish
    is called at most once per Reel: publish_attempted is written before the call, so a timeout is never retried
    (a person checks Instagram and clears it)."""
    import datetime
    from .alerts import Alerts
    from .profile_check import ok_to_publish
    path = Path(out_dir or OUT) / f"{date_str}.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    pub = meta.setdefault("published", {})
    if pub.get("instagram_reel_id") or pub.get("publish_attempted"):
        print(f"[anjali] {date_str} already published or attempted ({pub}); not publishing again")
        return pub.get("instagram_reel_id")
    al = Alerts("anjali_reel")
    if profile_ok is None:
        profile_ok = ok_to_publish(al)
    ok, reasons = anjali_gate.can_publish(load(name), manual=True, profile_ok=profile_ok)
    langs = (load(name).get("compliance") or {}).get("languages")
    if ok and langs and meta.get("lang", "en") not in langs:
        ok, reasons = False, [f"the owner has not approved the {meta.get('lang')} version"]
    if not ok:
        print("[anjali] not publishing:\n" + "\n".join(f"- {r}" for r in reasons))
        return None
    if upload is None or publish_fn is None:
        import publish_v2
        ig, token = os.environ["META_IG_USER_ID"], os.environ["META_ACCESS_TOKEN"]
        upload = upload or (lambda reel, cap: _upload(publish_v2, ig, token, reel, cap))
        publish_fn = publish_fn or (lambda cid: publish_v2.publish_container(ig, token, cid))
    reel = meta["reel"] if Path(meta["reel"]).is_absolute() else str(ROOT / meta["reel"])
    try:
        container = upload(reel, meta["caption_full"])
    except Exception as e:
        al.error("anjali_reel_upload", e, date=date_str, note="nothing went live; safe to run again")
        al.finish(exit=False)
        return None
    pub["publish_attempted"] = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
    pub["container_id"] = container
    _save(path, meta)
    try:
        media_id = publish_fn(container)
    except Exception as e:
        pub["error"] = str(e)[:300]
        _save(path, meta)
        al.error("anjali_reel_publish", e, date=date_str,
                 note="not retried: check Instagram, then record the id or clear publish_attempted")
        al.finish(exit=False)
        return None
    pub["instagram_reel_id"] = media_id
    pub["reel_published_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
    _save(path, meta)
    print(f"[anjali] published {media_id}")
    return media_id


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", default="reel_anjali_30s")
    ap.add_argument("--date", default=None)
    ap.add_argument("--publish", action="store_true")
    a = ap.parse_args(argv)
    date_str = a.date or today_ist()
    if a.publish:
        if is_paused():
            print(f"[anjali] PAUSED ({pause_reason()}): nothing published")
            return 0
        return 0 if publish(a.template, date_str) else 1
    render(a.template, date_str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
