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
| E9 | `reel_slot` (self-change C2) | `morning` (control, with the 08:00 carousel) vs `evening` (19:30 IST) | Reel reach; guard: watch time | decision rule above |

E1, E2 and E9 run together as a balanced 2x2x2: languages alternate in pairs, and each render-time test picks its
least-used arm within the cell of the tests assigned before it, so no two tests are confounded.

They run together as a balanced 2x2 Latin square by publish day (`day % 2` for E1, `(day // 2) % 2` for E2), so
each is balanced against the other.

## Phase 3: self-improvement

The loop, every week:

1. **Sunday 17:15 IST, weekly improver (free):** judges experiments, then `agent_v2/self_changes.py` syncs every
   self-change under evaluation and flips its flag:
   - experiment finished and the change's arm won: **kept** (flag stays on);
   - the challenger lost: **reverted** (flag off: it made things worse);
   - inconclusive: **not adopted** (flag off: no clear gain; the code stays for a re-test);
   - changes that cannot be randomised use `before_after` (14 days each side, same decision rule): reverted
     if the after-window is a loser, otherwise kept.
   Every decision goes to the journal. It then ranks the backlog in `data/changes.json` by
   impact on non-follower reach x confidence / effort, skips items whose format has no free experiment slot
   (Reels: 4 concurrent, carousels: 2) or that wait for an approval, and writes the week's pick to
   `data/next_change.md`.
2. **Weekly coding session (a scheduled Claude Code task):** reads the journal, the plan, the report and the brief;
   runs the trend scan (Indian personal-finance formats, topics and audio styles; findings become backlog
   candidates, never copies); implements the pick as one PR with a flag, a queued experiment, tests, a
   `data/changes.json` entry with a rollback note and a journal entry. It merges only when pytest, the sandbox dry
   run and the compliance guard pass.
3. **Sunday 18:00 IST, report:** a "Self-changes" section lists what is being evaluated, what was kept or
   reverted, and the next pick.

Rules enforced by tests (`tests/test_phase3.py`, run on every PR): every flag in `config/flags.json` has a
registered change with a metric, an evaluation and a rollback note; experiment-evaluated changes point at an
experiment carrying the same flag. A flag that is off always yields the control arm. Kill switch: `PAUSE` file or
`AGENT_PAUSED`, checked by every publishing path including the evening Reel.

**First self-change, C2 (13 Dec): evening Reel slot.** On evening days the 08:00 run uploads the Reel and keeps the
finished container; `reel-evening.yml`, fired by the clock at 19:30 IST, publishes it (containers last 24 h, so no
re-render and no video file). Why first: the Reel is the main format, and today it competes with the carousel for
the same first audience at 08:00; Chennai's after-work scroll is the other obvious slot. Rollback:
`reel_evening_slot=false`.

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

## Anjali content series and compliant growth experiments (added 2026-12-17)

Character-led content (Anjali, a fictional mascot-style lead; K supporting), built as data: hook library
(`content/hooks.yaml`, 16 positive hooks), storytelling terms (`content/terms.yaml`, 12), frozen character specs
(`content/characters.md`), illustration prompts, hashtag sets, and templates in `templates/`: the 30 s Reel
"Where does the Rs 500 go?", its 3-episode series, the checklist carousel (4 topics) and the fund-category
explainer (the only approved format for fund content). `content/post_map.json` maps every post to its hooks and terms.

Compliance additions (enforced by `agent_v2/anjali_gate.py` + `agent_v2/fund_rules.py`, tests in
`tests/test_anjali_*.py`, `tests/test_fund_rules.py`): no AMC or scheme names anywhere (hashtags included); no
buy/sell/pick/recommend/best/top about funds; no returns, CAGR, projections or past performance; percentages only
inside a hypothetical split carrying both labels; contributions-only number examples with "For illustration only"
in the same segment; authority hooks state only allowed regulatory facts; no social-proof numbers or testimonials;
scarcity only for onboarding or webinars; tax content on hold; "retention curve" never on screen. Every template is
`pending_review` with `auto_publish: false` while `compliance/pending_regulation.md` (SEBI Common Advertisement Code
consultation, June 2026) is open. `can_publish` also needs the owner's first-post review (A3). The profile
disclosure check (registered name + ARN on both home pages) stops all publishing when it fails (flag off until A5).

### Anjali experiments (queued; slice `anjali`, at most two at once)

| id | variable | arms (control first) | metric | planned window | gate |
|----|----------|----------------------|--------|----------------|------|
| E10 | `anjali_opening` | `slow_intro` vs `motion_first` | 3-second hold (1 - skip rate, Beta-Binomial) | 11 Jan to 8 Feb 2027 | review, A3, A4 |
| E13 | `anjali_format` | `reel` vs `checklist_carousel` | saves per account reached | 11 Jan to 8 Feb 2027 | review, A3, A4 |
| E12 | `anjali_lang` | `en` vs `tanglish` | non-follower reach (total reach as proxy) | 8 Feb to 8 Mar 2027 | also waits for E2 |
| E14 | `anjali_hashtags` | `finance_education_only` vs `chennai_local_plus_education` | non-follower reach (proxy) | 8 Feb to 8 Mar 2027 | review, A3, A4 |
| E11 | `anjali_packaging` | `single_30s` vs `series_3ep` | shares per account reached (owner's proxy for follows, A7) | 8 Mar to 5 Apr 2027 | review of the series template |

Windows are the latest end dates (28 days); a test ends earlier if the decision rule is met. Nothing starts before
the gates open, so real dates move with the owner's reviews.

**Publishing (2026-12-17):** `agent_v2/anjali_reel.py` renders the approved Reel; the person-started "Anjali Reel"
workflow renders first (artifact plus commit for review), then publishes with publish=true through
`anjali_gate.can_publish`. Experiments are switched on; E10 is the first to run.

## Status

| Phase | State |
|-------|-------|
| 0 measurement | PR #18: clock, Facebook + follower-split insights, alerts, kill switch, guard |
| 1 honest learning | learner, registry, honest strategist, weekly report |
| 2 reach first | E1 kinetic Reel opening + E2 language test running from 13 Dec; E3 to E8 in backlog |
| Anjali series | 17 Dec: owner approved the first Reel (A3) and resolved the SEBI review (A4); other templates await review; fund rules on for all content; E10 to E14 queued (flag anjali_experiments off) |
| 3 self-improvement | self-change registry + automatic flag rollback, weekly pick (`data/next_change.md`), weekly coding session; first change C2 evening Reel slot (E9) from 13 Dec |

Not built yet (next sessions): weekly trend scan (needs a source the network policy allows), location tags (E5
needs a Pages search permission check), automatic comment replies until `instagram_manage_comments` is confirmed.

See `data/agent_journal.md` for the running log.
