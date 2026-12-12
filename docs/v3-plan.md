# K-Invest growth agent v3: plan

Owner: K-Invest.app (ARN-366802). Agent: this repository's automation plus Claude Code sessions.
Status is tracked at the bottom of this file and in `data/agent_journal.md` (the agent's long-term memory).

## Mission and how success is measured

Grow a real Chennai / Tamil Nadu investor audience. Metrics, in priority order:

1. Reach to non-followers
2. Follows and profile visits
3. Saves and shares
4. Link clicks and enquiries to K-Invest.app

Likes are a weak signal and are never optimised on their own. Audience priority: Chennai, rest of Tamil Nadu,
rest of South India, North India. NRI content is capped at one post a month (enforced in `strategist.nri_recent`).

## Starting point (27 Nov to 10 Dec 2026)

- 28 Instagram posts: carousels reached 2 to 5 accounts, Reels 1 to 23. 7 likes, zero saves, shares, comments,
  follows or profile visits. **Reach is the bottleneck.**
- Reels reached about 2.6x more accounts than carousels (108 vs 41). Tanglish Reels did best (23, 15, 10).
- Reel average watch time fell from about 20 s to 1 to 4 s: the first second does not hold viewers.
- The old planner's rankings were noise (one like on 2 to 5 accounts made a "winner"; Tanglish scored 0).
- Facebook: 15 posts, zero `fb_*` metrics ever logged.
- `published_at` drifted from about 08:00 to past midnight IST.

### Root causes found in Phase 0

- **Publish drift:** the timestamps are correct. The posts really went out late. GitHub Actions runs scheduled
  jobs for this repository 11 to 17 hours after their cron time, and the delay has grown by about 1.5 hours a day
  (the 02:30 UTC cron ran at 13:30 UTC on 8 Dec and 18:28 UTC on 11 Dec). Every workflow is affected, including
  insights (snapshot windows were being taken late) and comment replies (every 2 h became 1 or 2 runs a day).
  The pipeline also used the UTC date, so a late run near midnight IST could label a post with the wrong day.
- **Facebook metrics:** `fb_stats` read Page post fields with the system-user token. Page post engagement needs a
  Page access token, so every call returned an error, and the function silently returned `{}`.

## Phase 0: measurement first

1. **Clock.** `.github/workflows/clock.yml` + `tools/clock.py` + `config/clock.json`. One job sleeps on a runner and
   fires `workflow_dispatch` events on time, then re-dispatches itself every ~5.5 h (GitHub allows a
   `GITHUB_TOKEN`-triggered dispatch to start a run). Dispatch is not subject to the scheduler delay. The repo
   is public, so runner minutes are free. An hourly cron restarts the chain if it ever breaks, and the
   concurrency group keeps it single. The old crons stay as late fallbacks. They are idempotent and will not
   publish outside 07:00 to 22:00 IST.
2. **Publish time.** `publish_v2.py` gets `SCHEDULED_FOR` and waits for it if it is early. It logs `scheduled_for`,
   per-platform publish times and `lateness_min`. Dates use IST everywhere.
3. **Facebook insights.** Derive the Page token. Log reactions, comments, shares, and reach-type insights (with
   per-metric fallback across the metric names Meta has used) as their own `platform: facebook` rows. Backfill all
   15 existing posts. A backfilled row carries `backfill: true` and its real `age_hours`.
4. **Follower vs non-follower reach.** Try the media-level `follow_type` breakdown. Also log a daily account row
   (`data/account_metrics.jsonl`) with Instagram reach split by `follow_type`, plus the Facebook Page equivalents
   where the API allows. Metrics the API rejects are recorded in `data/meta_capabilities.json`, so they are probed
   monthly, not every run.
5. **No silent failures.** `agent_v2/alerts.py`: every API error is written to `data/api_errors.jsonl`. A new
   error makes the run fail, which triggers GitHub's failure email, and opens or updates an `agent-alert` issue,
   which emails the owner even for clock-dispatched runs. The same error alerts again at most once every 7 days.
   It stays in the log every time.
6. **Kill switch.** A `PAUSE` file in the repo root, or repository variable `AGENT_PAUSED=true`, stops every
   publishing path (posts, Reels, comment replies, Stock Lens).
7. **Tests + CI.** `tests.yml` runs pytest on every PR and push. `compliance-guard.yml` fails any agent-authored PR
   that touches the protected compliance and brand files (section "Never change").

## Phase 1: honest learning

`agent_v2/learner.py` replaces per-1,000-reach mean scoring.

- **Reach** (per post): normal model on `log(1 + reach)` with unknown variance and a weak prior centred on the
  pooled mean. This is robust to one viral outlier, and wide when n is small.
- **Rates** (saves, shares, follows, profile visits per account reached): Beta-Binomial, prior Beta(0.5, 0.5).
- **Reel watch time:** normal model on `log(avg watch seconds)`.
- Every arm reports: posts, total reach, posterior median, 90% credible interval, P(best arm), P(beats baseline).
- **Decision rule (applies to every variable):**
  - *Winner* only if P(beats baseline) >= 0.90 **and** each compared arm has >= 300 total reach and >= 5 posts.
  - *Loser* if P(beats baseline) <= 0.10 under the same evidence rule.
  - *Inconclusive* after 28 days or 14 posts per arm: stop, keep the control (or the cheaper arm), log it.
  - Nothing is exploited before it is a winner. Until then, assignment is balanced for the active experiment and
    Thompson-sampled for everything else.
- Variables tracked: format, language, hook, series, theme, posting slot, Reel opening (first-second style).
- One main variable at a time. Two orthogonal factors may run together only in a balanced 2x2 schedule.
- `data/experiments.json` is the registry: hypothesis, start, arms, metric, assignment, stopping rule, result.
- `data/agent_journal.md` is the long-term memory: belief, evidence, change, reason. It is read at the start of
  every weekly run.

## Phase 2: reach first (until average reach per post passes about 100)

- Reels are the main format; carousels stay as a secondary format aimed at saves.
- Tanglish first for Chennai content, still tested against English.
- New Reel opening ("kinetic hook"): full-bleed 9:16 frame, motion from frame 0, a bold on-screen question or
  number, no slow intro. Main Reel metrics: average watch time (3-second hold when the API exposes it).
- Queued experiments, one at a time after the first two: hashtag sets, location tag, cover frame, caption length,
  Reel share-to-feed.
- Comment replies resume when `instagram_manage_comments` is granted. The rules are in section "Never change".
- Boost plan is proposed (2 a month, best non-follower-reach Reel, Chennai), never spent without approval.
- Weekly trend scan turns into experiments, never copies.

### First two experiments (queued in `data/experiments.json`)

| id | variable | arms | metric | stopping rule |
|----|----------|------|--------|---------------|
| E1 | `reel_opening` | `slide_zoom` (control) vs `kinetic_hook` | Reel avg watch time; guard: reach | decision rule above |
| E2 | `lang` (Reels, Chennai) | `en` (control) vs `tanglish` | Reel reach (non-follower reach when available) | decision rule above |

They run together as a balanced 2x2 Latin square by publish day (`day % 2` for E1, `(day // 2) % 2` for E2), so
each is balanced against the other.

## Phase 3: self-improvement

- Each week ships the one change most likely to raise non-follower reach, as a PR with tests, a sandbox dry run
  (`sandbox.yml`) and a rollback note.
- Every new behaviour sits behind a flag in `config/flags.json`.
- If a shipped change makes its key metric worse over its evaluation window (the same decision rule, loser
  verdict), the weekly run turns its flag off and logs why in the journal.

## Autonomy and approvals

Free to do: content, hooks, topics, language mix, series, formats, posting times, visual themes, templates, code,
experiments, comment replies, bug fixes.

Ask the owner first, and wait (approval requests go out as GitHub issues labelled `needs-approval`, which email the
owner): spending money, raising API spend above $6/month, adding or changing any Meta, GitHub or API
permission or secret, deleting published posts or historical data.

API use: the daily run makes no model call. The weekly planner makes a few capped calls. Every call is logged in
`data/api_usage.jsonl`, and calls stop before the cap.

## Never change (enforced by `tests/test_compliance_guard.py` + `compliance-guard.yml`)

- AMFI/SEBI: no buy/sell advice, no guaranteed or implied returns, no return percentages, no NAV updates, no
  market timing, no testimonials, no attacks on named AMCs, no hard-sell urgency.
- "For illustration only" on any projection or number example.
- Footer and disclaimer are hard-coded template text, never AI-generated.
- `BANNED_PATTERNS` may only grow (the frozen baseline must remain a subset).
- Emotional hooks positive only; no lust, greed, hard fear or anger.
- No face-to-camera videos of the Chennai director.
- Comment replies educational only; personal questions get an invitation to contact K-Invest.app.
- All text in images is rendered by code.

## Reporting

Every Sunday `agent_v2/report.py` writes `data/weekly_report.md` and opens a `weekly-report` issue (emailed to
the owner): Instagram and Facebook week-on-week (reach, non-follower reach, follows, saves, shares, profile visits,
enquiries), finished experiments with confidence, what changed and why, what is next, and approvals needed (one
question per decision).

## Status

| Phase | State |
|-------|-------|
| 0 measurement | PR #18: clock, Facebook + follower-split insights, alerts, kill switch, guard |
| 1 honest learning | learner, registry, honest strategist, weekly report |
| 2 reach first | E1 kinetic Reel opening + E2 language test running from 13 Dec; E3 to E8 in backlog |
| 3 self-improvement | flags, sandbox, guard and auto-rollback via experiments in place; weekly change PRs start next week |

Not built yet (next sessions): weekly trend scan (needs a source the network policy allows), location tags (E5
needs a Pages search permission check), automatic comment replies until `instagram_manage_comments` is confirmed.

See `data/agent_journal.md` for the running log.
