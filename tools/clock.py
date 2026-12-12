"""On-time scheduler for GitHub Actions.

Why: GitHub starts this repository's cron jobs 11-17 hours late (and later every day), so posts meant for 08:00 IST
went out in the evening or after midnight. workflow_dispatch events are not delayed, and GITHUB_TOKEN may dispatch
them. So one long-running job ("a link") sleeps until each event in config/clock.json is due, dispatches it, and
at the end of its window dispatches the next link of itself, passing the exact time its window ended so no event
is fired twice or skipped.

    python tools/clock.py --dry                  # print what this link would fire, fire nothing
    python tools/clock.py --since <ISO time>     # what the workflow passes to each next link
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent_v2.alerts import Alerts  # noqa: E402
from agent_v2.flags import IST, flag, parse_ts  # noqa: E402

CONFIG = ROOT / "config" / "clock.json"
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
LOOKBACK_MIN = 5   # a link started without --since also covers the last few minutes


def occurrences(cfg, start, end):
    """All (fire_at_utc, event, scheduled_for_utc) with fire_at in [start, end), sorted by fire time."""
    out = []
    day = start.astimezone(IST).date() - datetime.timedelta(days=1)
    last = end.astimezone(IST).date() + datetime.timedelta(days=1)
    while day <= last:
        for ev in cfg["events"]:
            if ev.get("days") and DAYS[day.weekday()] not in ev["days"]:
                continue
            for hhmm in ev["at"]:
                h, m = map(int, hhmm.split(":"))
                target = datetime.datetime.combine(day, datetime.time(h, m), IST).astimezone(datetime.timezone.utc)
                fire = target - datetime.timedelta(minutes=ev.get("lead_min", 0))
                if start <= fire < end:
                    out.append((fire, ev, target))
        day += datetime.timedelta(days=1)
    return sorted(out, key=lambda x: x[0])


def catch_ups(cfg, now, start):
    """Events marked catch_up_hours whose last occurrence fell before this link's window (e.g. the chain was down,
    or this is its first link): fire them once, right away. Targets are idempotent and publish_v2 refuses
    anything outside the IST publish window, so a missed post goes out late in the day or not at all."""
    out = []
    for ev in cfg["events"]:
        hrs = ev.get("catch_up_hours")
        if not hrs:
            continue
        missed = [o for o in occurrences({"events": [ev]}, now - datetime.timedelta(hours=hrs), start)]
        if missed:
            fire, _, target = missed[-1]
            out.append((now, ev, target))
    return out


def dispatch(workflow, inputs, ref):
    cmd = ["gh", "workflow", "run", workflow, "--ref", ref]
    for k, v in inputs.items():
        cmd += ["-f", f"{k}={v}"]
    print("[clock] " + " ".join(cmd), flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"dispatch {workflow} failed ({r.returncode}): {r.stderr.strip()[:400]}")


def event_inputs(ev, target):
    inputs = dict(ev.get("inputs", {}))
    if ev.get("scheduled_for"):
        inputs["scheduled_for"] = target.isoformat().replace("+00:00", "Z")
    return inputs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="")
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args(argv)
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    ref = os.environ.get("CLOCK_REF", "main")
    now = datetime.datetime.now(datetime.timezone.utc)
    start = parse_ts(args.since) if args.since else now - datetime.timedelta(minutes=LOOKBACK_MIN)
    start = max(start, now - datetime.timedelta(hours=2))   # never replay a long outage in a burst
    end = now + datetime.timedelta(hours=float(cfg.get("link_hours", 5.25)))
    plan = (catch_ups(cfg, now, start) if not args.since else []) + occurrences(cfg, start, end)
    print(f"[clock] window {start:%Y-%m-%d %H:%M} to {end:%H:%M} UTC; {len(plan)} event(s):")
    for fire, ev, target in plan:
        print(f"  {fire.astimezone(IST):%a %H:%M} IST  {ev['name']} (for {target.astimezone(IST):%H:%M} IST)")
    if args.dry:
        return 0
    al = Alerts("clock")
    enabled = flag("clock_dispatch", True)
    try:
        for fire, ev, target in plan:
            wait = (fire - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
            if wait > 0:
                time.sleep(wait)
            if not enabled:
                print(f"[clock] flag clock_dispatch is off; not firing {ev['name']}")
                continue
            try:
                dispatch(ev["workflow"], event_inputs(ev, target), ref)
            except Exception as e:
                al.error(f"dispatch:{ev['name']}", e)
        wait = (end - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
        if wait > 0:
            time.sleep(wait)
    finally:
        try:   # always hand over to the next link, even after an error
            dispatch("clock.yml", {"since": end.isoformat().replace("+00:00", "Z")}, ref)
        except Exception as e:
            al.error("dispatch:next_link", e)
    al.finish()
    return 0


if __name__ == "__main__":
    sys.exit(main())
