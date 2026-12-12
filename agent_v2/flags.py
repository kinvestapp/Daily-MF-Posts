"""Kill switch, feature flags and IST time helpers.

Kill switch: a `PAUSE` file in the repo root, or the repository variable AGENT_PAUSED=true (passed to every
publishing workflow as an env var), stops all publishing. Rendering, measuring and reporting continue.

Feature flags live in config/flags.json ({"name": true|false}) so any new behaviour can be switched off with a
one-line commit, or for a single run with env FLAG_<NAME>=0|1.
"""
import datetime
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FLAGS = ROOT / "config" / "flags.json"
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def is_paused(root=None):
    root = Path(root) if root else ROOT
    if (root / "PAUSE").exists():
        return True
    return os.environ.get("AGENT_PAUSED", "").strip().lower() in ("1", "true", "yes", "on")


def pause_reason(root=None):
    root = Path(root) if root else ROOT
    if (root / "PAUSE").exists():
        return "PAUSE file in repo root"
    if is_paused(root):
        return "repository variable AGENT_PAUSED is true"
    return None


def flag(name, default=False, path=None):
    env = os.environ.get(f"FLAG_{name.upper()}")
    if env is not None and env.strip() != "":
        return env.strip().lower() in ("1", "true", "yes", "on")
    path = Path(path) if path else FLAGS
    try:
        return bool(json.loads(path.read_text(encoding="utf-8")).get(name, default))
    except (OSError, ValueError):
        return default


def now_ist():
    return datetime.datetime.now(IST)


def today_ist():
    return now_ist().date().isoformat()


def parse_ts(s):
    """ISO timestamp -> aware datetime (naive strings and a trailing Z are treated as UTC)."""
    s = str(s).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    d = datetime.datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)
