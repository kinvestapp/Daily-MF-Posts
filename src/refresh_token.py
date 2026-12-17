"""Check (and, for Instagram-Login tokens, refresh) the Instagram access token before it expires.

    python -m src.refresh_token --check                 # CI: warn the owner if the token expires within 14 days
    python -m src.refresh_token --refresh --out FILE    # local only: refresh an Instagram-Login token into FILE

Token kinds (IG_TOKEN_KIND):
  system_user     (default; what this repository uses) Business Manager system-user token. Usually never expires.
  facebook_login  long-lived user token from Facebook Login, 60 days. Renew it in the Graph API Explorer or
                  with your app; this script only warns.
  instagram_login long-lived token from Instagram Login (graph.instagram.com), 60 days, refreshable once it is
                  at least 24 hours old.

Expiry is read with /debug_token when META_APP_ID and META_APP_SECRET are set. Without them the script checks
that the token still works and, if repository variable IG_TOKEN_ISSUED_ON (YYYY-MM-DD) is set for a 60-day
token, estimates the expiry from it. A warning opens an `agent-alert` issue (emails the owner).

The script never prints a token. A refreshed token is written only to --out; it cannot update the GitHub secret
itself (that would need a new credential with secrets:write). Put the new value in the IG_ACCESS_TOKEN secret.
"""
import argparse
import datetime
import os
import sys
from pathlib import Path

import requests

from .common import redact

GRAPH = os.environ.get("GRAPH_API_BASE", "https://graph.facebook.com/v21.0")
IG_GRAPH = "https://graph.instagram.com"
WARN_DAYS = 14
SIXTY_DAYS = 60


def token():
    t = os.environ.get("IG_ACCESS_TOKEN") or os.environ.get("META_ACCESS_TOKEN")
    if not t:
        raise SystemExit("IG_ACCESS_TOKEN (or META_ACCESS_TOKEN) is not set")
    return t


def debug_expiry(tok, app_id, app_secret, get=None):
    get = get or requests.get
    """(valid, expires_at datetime or None for never)."""
    r = get(f"{GRAPH}/debug_token", params={"input_token": tok},
            headers={"Authorization": f"Bearer {app_id}|{app_secret}"}, timeout=30)
    data = r.json().get("data", {})
    exp = data.get("expires_at", 0)
    if not exp:   # 0 means the token never expires
        return bool(data.get("is_valid")), None
    return bool(data.get("is_valid")), datetime.datetime.fromtimestamp(int(exp), datetime.timezone.utc)


def works(tok, kind, get=None):
    get = get or requests.get
    base = IG_GRAPH if kind == "instagram_login" else GRAPH
    r = get(f"{base}/me", params={"fields": "id"}, headers={"Authorization": f"Bearer {tok}"}, timeout=30)
    return r.status_code == 200 and "id" in r.json()


def status(now=None, get=None):
    """(problem message or None, info message)."""
    get = get or requests.get
    now = now or datetime.datetime.now(datetime.timezone.utc)
    kind = os.environ.get("IG_TOKEN_KIND", "system_user")
    tok = token()
    app_id, secret = os.environ.get("META_APP_ID"), os.environ.get("META_APP_SECRET")
    if app_id and secret:
        valid, exp = debug_expiry(tok, app_id, secret, get)
        if not valid:
            return "the Instagram access token is no longer valid", "debug_token: invalid"
        if exp is None:
            return None, "token never expires"
        days = (exp - now).days
        info = f"token expires on {exp:%Y-%m-%d} ({days} days)"
        return (info if days <= WARN_DAYS else None), info
    if not works(tok, kind, get):
        return "the Instagram access token does not work (check it, or it has expired)", "token check failed"
    issued = os.environ.get("IG_TOKEN_ISSUED_ON", "").strip()
    if kind in ("facebook_login", "instagram_login") and issued:
        exp = datetime.datetime.fromisoformat(issued).replace(tzinfo=datetime.timezone.utc) + datetime.timedelta(days=SIXTY_DAYS)
        days = (exp - now).days
        info = f"token works; estimated expiry {exp:%Y-%m-%d} ({days} days, from IG_TOKEN_ISSUED_ON)"
        return (info if days <= WARN_DAYS else None), info
    if kind in ("facebook_login", "instagram_login"):
        return None, "token works; expiry unknown (set META_APP_ID/META_APP_SECRET or IG_TOKEN_ISSUED_ON to track it)"
    return None, "token works (system-user tokens usually never expire)"


def refresh_instagram_login(tok, get=None):
    get = get or requests.get
    r = get(f"{IG_GRAPH}/refresh_access_token", params={"grant_type": "ig_refresh_token"},
            headers={"Authorization": f"Bearer {tok}"}, timeout=30)
    data = r.json()
    if r.status_code != 200 or "access_token" not in data:
        raise RuntimeError(redact(f"refresh failed: HTTP {r.status_code} {data.get('error', data)}"))
    return data["access_token"], int(data.get("expires_in", 0))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--out", default=None, help="file to write a refreshed token to (local use only)")
    a = ap.parse_args(argv)
    if a.refresh:
        if os.environ.get("IG_TOKEN_KIND") != "instagram_login":
            print("refresh only applies to IG_TOKEN_KIND=instagram_login; other tokens are renewed in Meta's tools")
            return 1
        if not a.out or os.environ.get("CI"):
            print("--refresh writes the new token to --out and is for local use only (never in CI logs)")
            return 1
        new, expires_in = refresh_instagram_login(token())
        Path(a.out).write_text(new, encoding="utf-8")
        os.chmod(a.out, 0o600)
        print(f"refreshed; valid for {expires_in // 86400} days. Written to {a.out}: put it in the IG_ACCESS_TOKEN secret.")
        return 0
    try:
        problem, info = status()
    except Exception as e:
        problem, info = f"token check failed: {redact(e)}", "error"
    print(f"[token] {info}")
    if problem:
        from agent_v2.alerts import Alerts
        al = Alerts("ig_token")
        al.error("ig_token_expiry", f"{problem}. Renew the Instagram access token and update the IG_ACCESS_TOKEN "
                 "(or META_ACCESS_TOKEN) secret. See README: Instagram autopilot, token.")
        return al.finish(exit=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
