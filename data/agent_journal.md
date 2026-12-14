# Agent journal

Long-term memory of the K-Invest growth agent. Read it at the start of every run. Each week records: what I
believed, what the data showed, what I changed and why. Newest entry at the bottom.

## 2026-12-12: taking ownership (v3, Phase 0)

**Believed (inherited from v2):** hooks were the lever. The weekly planner ranked hooks, themes and language by
score per 1,000 reached and exploited the "winners".

**Data showed (27 Nov to 11 Dec, 28 Instagram items with insights):**
- Reach is the bottleneck: carousels 2 to 5 accounts each, Reels 1 to 23. 7 likes in total, zero saves,
  shares, comments, follows or profile visits.
- Reels out-reach carousels about 2.6x. Tanglish Reels: 15, 10, 9, 23. English Reels: mostly under 10, with two
  exceptions (16 on 3 Dec, 11 on 9 Dec). This is suggestive, not proven: n is tiny.
- Reel average watch time fell from about 20 s (27 and 28 Nov, 2 to 3 viewers) to 1 to 4 s. The opening is a slow
  zoom on a static slide, which gives a scrolling viewer no reason to stay past the first second.
- The old rankings were noise. Every "winner" was one like on 2 to 5 accounts. Tanglish scored 0 because likes
  were the only non-zero signal, although Tanglish led on reach.
- Facebook: 15 posts, no metrics ever logged. Cause: `fb_stats` used the system-user token for Page post fields
  (a Page token is required), and returned `{}` on error without a word.
- Publish drift: GitHub's scheduler started this repo's cron jobs 11 to 17 hours late, growing about 1.5 h a day.
  The published_at stamps were accurate. Posts went out between 13:30 and 00:00 IST, when the Chennai audience
  is least likely to be scrolling. This alone may explain part of the low reach, and it confounds every comparison
  so far (later posts also had less time inside their 24h window before the late insights run).

**Changed (PR: Phase 0):**
- On-time clock workflow (dispatch is not delayed; cron kept only as a late fallback that never posts at night).
- IST dates everywhere; scheduled vs actual publish time logged per platform.
- Facebook insights through the Page token, with a backfill of all existing posts (marked `backfill: true`).
- Follower / non-follower reach: media-level where Meta allows it, plus a daily account-level split.
- Every API error is logged in `data/api_errors.jsonl`. New errors fail the run and open an `agent-alert` issue.
- Kill switch (`PAUSE` file / `AGENT_PAUSED`), feature flags, CI tests, sandbox dry run, compliance guard.
- Linter made stricter: buy/sell-now, "right time to invest", fund predictions, NAV updates, and a check that
  any rupee arithmetic example carries "For illustration only".

**Why:** none of the learning in Phase 1 is honest until the inputs are complete and on time.

**Next:** Phase 1 (Bayesian learner, uncertainty in the report), then the first two reach experiments: Reel
opening redesign (E1) and Tanglish vs English Reels (E2).

## 2026-12-12: Phase 1 and Phase 2 shipped (same session)

**Changed:** the Bayesian learner replaces the score-per-1,000 rankings. Re-reading the history with it: Reels beat
carousels on reach (P = 99%), Tanglish Reels beat English Reels (P = 98%, about 11 vs 4 accounts per Reel), but
neither clears the evidence bar (300 reach and 5 posts per arm). They stay hypotheses, not winners. The theme
test is paused: one main variable at a time.

**Experiments started (13 Dec):**
- E1 `reel_opening`: slide_zoom (control) vs kinetic_hook. The new opening is a full-bleed 9:16 card with one bold
  line, a zoom punch from frame 0, and text in the Reels safe area. Both arms last exactly 13.0 s, so average
  watch time is comparable. Assigned at render time, balanced within each language.
- E2 `lang` (Chennai Reels): en (control) vs tanglish, alternated in pairs by the planner.

**Why these first:** reach is the bottleneck. Watch time collapsing to 1 to 4 s points at the first second.
Tanglish is the strongest early reach signal. Both are free.

**Watch next week:** that the clock fires on time (lateness_min near 0), that Facebook rows appear in
metrics.jsonl, and which Meta metrics ended up in data/meta_capabilities.json as unsupported.

## 2026-12-12: first live runs after merging Phase 0 to 2

**Data showed:** the clock started on merge and dispatched the missed 12 Dec post at once (catch-up worked).
The Facebook collector authenticated with the Page token. The only errors were three post metrics Meta no longer
offers (`post_impressions_organic_unique`, `_paid_unique`, `_fan_unique`), now cached as unsupported.
Both runs then failed at the commit step: `main` had moved during the run (my own merges), and
git-auto-commit-action does not rebase, so the slides were not pushed and the post was skipped.

**Changed:** every workflow commits through `tools/commit_push.sh` (rebase + retry), and append-only logs
merge with the union driver. The clock fires several workflows close together, so this race would have recurred.

## 2026-12-12: owner approvals
- A1 approved: keep proposing 2 Chennai boosts a month on the Reel with the most non-follower reach. Proposals only; the owner presses Boost.
- A2 approved: Stock Lens switches to "Below / Near / Above model value". The slide CTA ("Swipe to see the model value") and meter zones (Below / Near / Above) follow, so no "overvalued / cheap / pricey" wording remains in soft mode.

## 2026-12-12: Phase 3 started (self-improvement loop)

**Believed:** reach is still the bottleneck, and the Reel is the main format, but it goes out at 08:00 next to the
carousel, so both compete for the same first audience. Nothing measured yet says 08:00 suits Chennai.

**Changed:**
- `data/changes.json` registers every self-change with its flag, evaluation and rollback note. The weekly improver
  now flips flags automatically: kept if the change's arm wins, off if it loses (reverted) or shows no clear gain
  (not adopted). `before_after` covers changes that cannot be randomised.
- The improver writes `data/next_change.md`: the backlog ranked by impact on non-follower reach x confidence /
  effort, skipping formats with no free experiment slot. A weekly coding session implements the pick as one PR.
- Render-time tests are now assigned in a balanced factorial (language x opening x slot), so E1, E2 and E9 can run
  together without confounding each other.
- First self-change C2 (flag `reel_evening_slot`, experiment E9 from 13 Dec): on evening days the Reel is uploaded
  in the morning and published at 19:30 IST by `reel-evening.yml`.

**Why this one first:** it is the cheapest change that can move non-follower reach on the main format without
touching the content or the Reel itself, so E1 stays a clean test of the opening.

**Next pick (brief):** C5, share Reels to the main feed (E3), once the brief is re-ranked on Sunday.

## 2026-12-13: self-change decisions (automatic)

- next self-change: C5 Share Reels to the main feed

## 2026-12-12: weekly run (automatic)
**Data showed:** E1 reel_opening: no data yet; E2 lang: no data yet; E9 reel_slot: no data yet
**Decided:** nothing cleared the decision rule
**Belief now:** the defaults in data/experiments.json (reel_opening=slide_zoom, lang_tanglish_share=0.34, reel_slot=morning).

## 2026-12-14: self-change decisions (automatic)

- next self-change: C5 Share Reels to the main feed

## 2026-12-13: weekly run (automatic)
**Data showed:** E1 reel_opening: no data yet; E2 lang: no data yet; E9 reel_slot: no data yet
**Decided:** nothing cleared the decision rule
**Belief now:** the defaults in data/experiments.json (reel_opening=slide_zoom, lang_tanglish_share=0.34, reel_slot=morning).
