"""No silent failures: every API error is logged, and new errors alert the owner.

Usage:
    al = Alerts("insights")
    try: ...
    except SomeError as e: al.error("fb_page_token", e, post_id=...)
    al.finish()   # exits non-zero if any NEW error was recorded

Every error is appended to data/api_errors.jsonl (committed by the workflows). An error with a key that has not
alerted in the last REALERT_DAYS days is "fresh":
  - the run fails at finish() -> GitHub's failed-workflow email (the owner's existing Gmail alert)
  - an `agent-alert` issue is opened or commented on -> GitHub emails the owner even when the run was
    dispatched by the clock (runs started by GITHUB_TOKEN may not send failure emails to a person)
Repeats inside the window are still logged, just not re-alerted, so a known problem cannot spam the inbox.
"""
import datetime
import json
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ERRORS = ROOT / "data" / "api_errors.jsonl"
RUN_MARKER = ROOT / ".agent_run_errors"   # gitignored; a final workflow step fails the run if it exists
REALERT_DAYS = 7


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _recently_alerted(source, key, now, path=None):
    path = path or ERRORS
    if not path.exists():
        return False
    cutoff = now - datetime.timedelta(days=REALERT_DAYS)
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("source") == source and r.get("key") == key and r.get("alerted"):
            try:
                ts = datetime.datetime.fromisoformat(r["ts"])
            except (KeyError, ValueError):
                continue
            if ts >= cutoff:
                return True
    return False


class Alerts:
    def __init__(self, source, path=None):
        self.source = source
        self.path = path or ERRORS
        self.fresh = []
        self.count = 0

    def error(self, key, err, **context):
        """Record one error. `err` may be an exception or a message. Returns True if it will alert."""
        now = _now()
        fresh = not _recently_alerted(self.source, key, now, self.path)
        row = {"ts": now.isoformat(), "source": self.source, "key": key, "error": str(err)[:1000],
               "type": type(err).__name__ if isinstance(err, BaseException) else "message",
               "context": context, "alerted": fresh,
               "run": os.environ.get("GITHUB_RUN_ID")}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        self.count += 1
        tag = "ALERT" if fresh else "known"
        print(f"[{self.source}] {tag} error {key}: {str(err)[:500]}", file=sys.stderr)
        if isinstance(err, BaseException) and err.__traceback__ is not None:
            traceback.print_exception(type(err), err, err.__traceback__, file=sys.stderr)
        if fresh:
            self.fresh.append(row)
        return fresh

    def summary(self):
        lines = [f"- `{r['key']}`: {r['error'][:300]}" for r in self.fresh]
        return f"{self.source}: {len(self.fresh)} new error(s)\n\n" + "\n".join(lines)

    def _issue(self):
        token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
        if not token or not repo or not self.fresh:
            return
        import requests
        h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
        title = f"Agent alert: {self.source}"
        run = os.environ.get("GITHUB_RUN_ID")
        link = f"\n\nRun: https://github.com/{repo}/actions/runs/{run}" if run else ""
        body = self.summary() + link + "\n\nFull log: `data/api_errors.jsonl`. Close this issue once fixed."
        try:
            r = requests.get(f"https://api.github.com/repos/{repo}/issues", headers=h,
                             params={"state": "open", "labels": "agent-alert", "per_page": 50}, timeout=30)
            r.raise_for_status()
            same = [i for i in r.json() if i.get("title") == title]
            if same:
                r = requests.post(same[0]["comments_url"], headers=h, json={"body": body}, timeout=30)
            else:
                r = requests.post(f"https://api.github.com/repos/{repo}/issues", headers=h,
                                  json={"title": title, "body": body, "labels": ["agent-alert"]}, timeout=30)
            r.raise_for_status()
        except Exception as e:   # the run still fails below, so GitHub's own failure email remains
            print(f"[alerts] could not open the alert issue: {e}", file=sys.stderr)

    def finish(self, exit=True):
        """Call at the end of a run. Fails the run if there were fresh errors."""
        summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary_file and self.count:
            with open(summary_file, "a", encoding="utf-8") as f:
                f.write(f"### {self.source}: {self.count} error(s), {len(self.fresh)} new\n\n{self.summary()}\n\n")
        if not self.fresh:
            return 0
        with open(RUN_MARKER, "a", encoding="utf-8") as f:
            f.write(self.summary() + "\n")
        self._issue()
        print(self.summary(), file=sys.stderr)
        if exit:
            sys.exit(1)
        return 1


def run_guarded(source, fn, *args, **kwargs):
    """Run an entry point; an unhandled exception is logged and alerted (never swallowed), then the run fails."""
    try:
        return fn(*args, **kwargs)
    except SystemExit:
        raise
    except Exception as e:
        al = Alerts(source)
        al.error("unhandled", e)
        al.finish(exit=False)
        raise


def check_run():
    """Final workflow step: fail the run if any step recorded a new error without failing itself."""
    if RUN_MARKER.exists():
        print(RUN_MARKER.read_text(encoding="utf-8"), file=sys.stderr)
        sys.exit(1)
    print("no new errors recorded in this run")


if __name__ == "__main__":
    check_run()
