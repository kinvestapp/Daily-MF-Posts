"""K-Invest Lens: daily Nifty LargeMidcap 250 stock carousel.

    python -m stock_lens.main render --dry-run   # local preview in output/stock_lens/, prints the caption
    python -m stock_lens.main render             # slides -> public/stock_lens/<date>/ + <date>.json (commit these)
    python -m stock_lens.main publish            # post today's committed slides to Instagram
Options for render: --symbol TATAPOWER  --seed 7  --no-llm  --reel-mode  --audio file.m4a  --force
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import traceback
from pathlib import Path

from . import config


def _today() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date().isoformat()  # IST date


def _meta_path(date: str) -> Path:
    return config.PUBLIC_DIR / f"{date}.json"


def render(args) -> int:
    from .analyzer import analyze, llm_payload
    from .carousel_renderer import build_context, render_reel, render_slides
    from .news_and_copy import fetch_headlines, generate_copy
    from .stock_picker import pick_candidates

    date = _today()
    meta_path = _meta_path(date)
    if not args.dry_run and meta_path.exists() and not args.force:
        print(f"[render] {meta_path.name} already exists (earlier run today); reusing it")
        return 0

    candidates = [{"symbol": args.symbol.upper()}] if args.symbol else pick_candidates(3, args.seed)
    metrics = None
    for c in candidates:
        try:
            print(f"[pick] {c['symbol']}")
            metrics = analyze(c["symbol"])
            break
        except Exception as e:
            print(f"[analyze] {c['symbol']} skipped: {e}")
    if metrics is None:
        print("No candidate could be analysed.", file=sys.stderr)
        return 1

    v = metrics["valuation"]
    print(f"[value] {metrics['name']}: CMP ₹{metrics['price']} | fair ₹{v['fair_value']} "
          f"({v['label']}, {v['gap_pct']:+}%) via {', '.join(v['used'])} | models {v['models']}")

    payload = llm_payload(metrics)
    headlines = fetch_headlines(metrics)
    copy, usage = generate_copy(payload, headlines, use_llm=not args.no_llm)
    print(f"[copy] source={usage.get('source')} tokens in/out={usage.get('input_tokens', 0)}/{usage.get('output_tokens', 0)}")

    out_dir = config.OUTPUT_DIR if args.dry_run else config.PUBLIC_DIR / date
    slides = render_slides(build_context(metrics, copy), out_dir)
    if not args.dry_run:
        for f in out_dir.glob("slide_*.html"):  # debug HTML is not worth committing
            f.unlink()
    reel = render_reel(slides, out_dir / "reel.mp4", args.audio) if args.reel_mode else None

    meta = {
        "date": date,
        "symbol": metrics["symbol"],
        "name": metrics["name"],
        "valuation": v,
        "images": [p.resolve().relative_to(config.ROOT).as_posix() for p in slides],
        "reel": reel.resolve().relative_to(config.ROOT).as_posix() if reel else None,
        "caption_full": copy["caption_full"],
        "copy_source": usage.get("source"),
        "headlines": headlines,
        "published": {},
    }
    target = (config.OUTPUT_DIR / "post.json") if args.dry_run else meta_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(meta, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print("[render] " + ", ".join(meta["images"]) + f" -> {target.relative_to(config.ROOT)}")
    if args.dry_run:
        print("\n===== CAPTION =====\n" + copy["caption_full"] + "\n===================")
    return 0


def publish(args) -> int:
    from .ig_publisher import notify, publish_carousel, publish_reel, trending_audio
    from .stock_picker import record_post

    from agent_v2.alerts import Alerts
    from agent_v2.profile_check import ok_to_publish
    al = Alerts("stock_lens")
    if not ok_to_publish(al):   # SEBI profile disclosure (flag profile_disclosure_check)
        al.finish(exit=False)
        return 3
    date = args.date or _today()
    meta_path = _meta_path(date)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta["published"].get("instagram_media_id"):
        print(f"[publish] already published: {meta['published']}")
        return 0

    v = meta["valuation"]
    try:
        if meta.get("reel"):
            result = publish_reel(config.ROOT / meta["reel"], meta["caption_full"])
        else:
            result = publish_carousel([config.ROOT / p for p in meta["images"]], meta["caption_full"])
    except Exception as e:
        notify(f"❌ K-Invest Lens post failed for {meta['symbol']}: {e}")
        traceback.print_exc()
        return 2

    # Record immediately so a later failure or a backup run can never post twice.
    meta["published"] = {"instagram_media_id": result["media_id"], "permalink": result.get("permalink")}
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    record_post(meta["symbol"], result.get("permalink"))

    track = trending_audio()
    notify(
        f"✅ K-Invest Lens posted: {meta['name']} ({meta['symbol']}), {v['label']} {v['gap_pct']:+}%\n"
        f"{result.get('permalink')}\n\n🎵 Suggested audio: {track['title']} by {track['artist']}"
    )
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render", help="pick, analyse, write copy and render slides")
    r.add_argument("--dry-run", action="store_true", help="render to output/stock_lens/ only; nothing to commit or post")
    r.add_argument("--symbol", help="NSE symbol instead of a random pick")
    r.add_argument("--seed", type=int, help="random seed (reproducible picks)")
    r.add_argument("--no-llm", action="store_true", help="template copy, zero tokens")
    r.add_argument("--reel-mode", action="store_true", help="also build a 12 s 9:16 Reel and publish that instead")
    r.add_argument("--audio", type=Path, help="royalty-free audio to bake into the Reel")
    r.add_argument("--force", action="store_true", help="re-render even if today's post exists")
    p = sub.add_parser("publish", help="post today's committed slides to Instagram")
    p.add_argument("--date", help="YYYY-MM-DD (default: today, IST)")
    args = ap.parse_args(argv)
    return render(args) if args.cmd == "render" else publish(args)


if __name__ == "__main__":
    sys.exit(main())
