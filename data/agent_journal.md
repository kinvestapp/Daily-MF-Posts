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

## 2026-12-17: Anjali content series (session addendum to v3)

**Checked first:** Phase 0 is merged and working: Facebook rows carry real values through the Page token, and
lateness_min has stayed under 2 minutes since the clock (the 311-minute rows are the 12 Dec catch-up).

**Built:** the hook (16) and term (12) libraries as data; frozen specs for Anjali and K that point at the existing
reference art; illustration prompts; the 30 s Reel, its 3-episode series, the checklist carousel and the
fund-category explainer as templates; a linter and publish gate for them; the profile disclosure check; the
pending-regulation hold; a tax placeholder; experiments E10 to E14. Every behaviour is behind a flag that is off.

**Why this shape:** the brief says nothing Anjali publishes before the owner reviews the first post and before the
SEBI advertisement-code consultation is resolved, so templates are data and `can_publish` is the only door. Fund
content can only be generic category explainers, so the linter fails names, calls, returns and stray percentages
rather than trusting the copy.

**Found on the way:**
- The frozen v3 linter bans "regulated by SEBI", so the authority line reads "In India, SEBI regulates mutual funds."
  The owner should confirm this wording during review.
- Instagram reports neither follows nor follower/non-follower reach for single Reels. E12 and E14 judge on total
  reach as the proxy (as E2 does); E11 is blocked until the owner chooses a proxy (A7). The 3-second hold for E10
  comes from reels_skip_rate.
- With fund_rules_all_content on, queued posts 027 (ELSS) and 030 (tax) would be skipped as tax content.
- `learnings.md` does not exist in the repository; the compliance rules came from this plan's "Never change".
- The registered name for the profile check is not in the repository (A5).

**Waiting on the owner:** A3 first-post review, A4 SEBI consultation status, A5 registered name, A6 tax format,
A7 metric for E11. Approvals go out in the weekly report email.

## 2026-12-17: Instagram autopilot (`src/`), integrated with the existing pipeline

**Asked:** a scheduled generate, validate, publish pipeline with a post-history ledger, token check and README.
**Built it on the existing safety layers** (owner's choice): the compliance linter and fund rules validate every
caption and slide; the kill switch, profile disclosure check, budget-capped `agent_v2.llm` and alert issues are
reused; images are hosted from `public/autopilot/` on main like the daily posts; secrets fall back to the
existing `META_*` ones, so no new secret is required.
**Safe by default:** live only with `AUTO_POST=true` and `DRY_RUN=false`; in live mode it skips days the daily
pipeline already posted (no double posting); `media_publish` is never retried, and a timeout is recorded as
`unknown_timeout` for a person to check.
**Cost:** one or two Haiku calls a day (about $0.01 a day), inside the shared $6 monthly cap, also in dry run.

## 2026-12-17: owner decisions on A3 to A7

- A3 yes: `reel_anjali_30s` marked approved (auto_publish stays false: a person presses publish). Flag
  `anjali_templates` on. There is no renderer for Anjali Reels yet, so nothing publishes until one is built.
- A4 yes: `compliance/pending_regulation.md` set to resolved by the owner. The other three templates stay
  pending_review until the owner reviews each.
- A5 "my profile": still need the exact registered-name text; the profile check stays off.
- A6 ignore: tax content stays on hold.
- A7 yes: E11 is judged on shares per account reached.
- Fund rules on for all content (`fund_rules_all_content`). The already-published queue posts 027 (ELSS) and 030
  (tax) moved to `content_queue/retired/`, as earlier used posts were, so the frozen queue test keeps passing.
- PR stays single.

## 2026-12-17: Anjali Reel renderer; experiments switched on (owner)

- `agent_v2/anjali_reel.py` renders the approved `reel_anjali_30s`: 1080x1920 frames drawn in code (header and
  logo, the scene illustration, the overlay line in the illustration's reserved bottom quarter, code-drawn split
  bars and labels, the footer and disclaimer on every frame above the Reels caption zone), one ffmpeg clip per
  segment with its exact timing, the E10 opening on the first second, a royalty-free track. Meta goes to
  `public/anjali/<date>.json` with slice `anjali`, so insights collects its metrics and only the Anjali
  experiments judge it (the learner now keeps Anjali rows out of the daily post's hook, theme and timing stats).
- Illustrations come from `tools/anjali_illustrations.py`, outside the agent: the frozen compliance test bans
  image-model clients in `agent_v2`. Gemini (existing `GEMINI_API_KEY`), 8 scenes once, then reused and
  committed in `assets/anjali/scenes/` for the owner to look at.
- Workflow "Anjali Reel" runs only when a person starts it. Step 1 (publish=false): illustrations, render,
  artifact and commit. Step 2 (publish=true): `anjali_gate.can_publish(manual=True)` then upload and a single
  `media_publish`, never retried; a failed upload is safe to re-run.
- Owner asked to switch the experiments on: `anjali_experiments` true, E10 (opening) starts now. E13 and E14 wait
  for the checklist carousel review, E11 for the series review, E12 for E2 to finish.
- Gap: each arm needs at least 5 Reels and 300 reach to call a winner, and there is one approved Anjali story.
  Reposting the same Reel 10 times is not a fair test, so more stories need writing and owner review.

## 2026-12-19: weekly money quiz built (C16, owner turned it on; first quiz Wed 23 Dec)

**Data showed:** the AMC benchmark (37 accounts, 1,110 posts) found that posts asking people to answer in the
comments (A to D, Red flag / Green flag, True or False, Guess the word) got 6x to 62x the engagement of the same
account's typical post. The top ones were prize contests; no-prize quizzes still reached 6x to 12x.

**Changed:** `agent_v2/quiz.py` turns `content/quizzes.json` (10 quizzes, no prizes, every field linted) into a
bright 2-slide carousel: the question with "comment your answer, then swipe", then the answer and one line on why.
On Wednesdays, with `weekly_quiz` on, it replaces the queued carousel, with no Reel (it would give the answer
away). Quiz posts carry slice "quiz" so they do not skew the daily hook statistics.

**Why this one:** the strongest single pattern in the benchmark, it needs no new art, and comments are a
reach signal the daily carousels barely get (0 comments in the last two weekly reports).

## 2026-12-20: self-change decisions (automatic)

- next self-change: C8 Caption length: short vs long useful caption

## 2026-12-20: self-change decisions (automatic)

- next self-change: C8 Caption length: short vs long useful caption

## 2026-12-21: Reels stopped for two days; Reel watchdog (C17)

**What happened:** no Reel went live on 20 or 21 Dec. Instagram refused the direct (resumable) upload with
ProcessingFailedError ("Request processing failed", not retriable), as it had for the Anjali Reel on 19 Dec. The
error was logged as already known, so the runs stayed green and nobody noticed until the owner asked.

**Changed:** the daily run commits reel.mp4 and Instagram fetches it from a jsDelivr URL pinned to the pushed
commit (the way the Anjali Reel got through), with the direct upload as a fallback. The 19:30 run uploads the
Reel itself if the morning left no container. `agent_v2/reel_watchdog.py` asks Instagram whether the day's Reel
is live once it is due (09:00, 13:00, 19:30, 20:15 IST). If it is missing, it rebuilds the video if needed,
reposts it and marks it `reel_repaired`. It tries at most 3 times a day, only 07:00-22:00, never while paused and
never when Instagram cannot be asked. If that fails it raises a fresh `reel_missing` alert. The 21 Dec Reel was
repaired this way at about 17:50 IST.

**Why:** "the run succeeded" was the only check, and it was not enough. The account is checked now, not the
logs. Repaired Reels are late by design: leave them out of the E9 slot comparison.

## 2026-12-22: six more Anjali Reel stories, waiting for owner review (A8)

**Asked:** more stories, so E10 (opening) has different Reels to compare instead of one repeated.
**Wrote:** `reel_anjali_salary_day`, `safety_box`, `bhogi_folder` (post in the week before Pongal), `missed_sip`,
`amma_asks`, `plain_words`. Each is 30 s, English and Tanglish, 8 segments with at most 4.5 words a second
(the first Reel packed some lines too tightly to read). All are `pending_review`, so `can_publish` refuses them.
**Experiments:** `also_templates` lets approved stories join E10, E12 and E14 without an unapproved one blocking a start.
**Needs:** 13 new illustrations (about $0.52 once), made by the "Anjali Reel" workflow when a person renders a story.
**Gap:** with these there are 7 stories; E10 needs 10 Reels and 300 reach per arm within 28 days, and the first Reel
reached 21 accounts on day one, so an inconclusive result is likely.
**Rollback:** delete the six templates and the `also_templates` entries; nothing else reads them.

## 2026-12-22: Anjali pictures redone (owner: K hidden, wants better graphics and a realistic Anjali)

- **K was covered** because frames drew the text panel over the picture's bottom quarter, where K stands. Text now
  sits below a full-width square picture and never on it; a test checks that no pixel under the logo changes.
- **Look:** realistic Anjali, 3D sandstone K, real Chennai settings, made with `gemini-3-pro-image` (Nano Banana
  Pro), the top image model the key lists. Look references are made once and attached to every scene.
- **Because she looks real,** every frame says "Anjali is a fictional character. AI-generated images."
- **Sample first:** 2 references and 3 scenes made (about $0.67). The rest wait for the owner's yes to the look and
  the cost. Until then a render stops with "illustrations missing"; nothing publishes.
- **Rollback:** revert the commits; the flat pictures are still in `assets/anjali/scenes/`.

## 2026-12-22: owner's final look (Anjali A, moulded K), all 22 scenes made

- Owner asked for a different Tamil/Malayali face with a slightly fairer complexion and a K that does not look like
  dough. Five candidates were made; the owner said go ahead, so the recommended pair is in use.
- The model drew K mirrored in 17 of 26 scene pictures. Those were flipped left to right, so K reads correctly but
  stands bottom-right in them. Four pictures were redone (readable calendars, a shrine, a misshapen K).
- Spend today at about $0.134 a picture: 36 pictures, about $4.80.
- **Owner decision (A8):** the look is approved, and all six stories in English. `compliance.languages: [en]` blocks the
  Tanglish versions at render and at publish, and the stories leave E12 (language test). A person still starts each post.

## 2026-12-22: salary-day Anjali Reel published (E10, motion_first)

- Owner approved the preview and had it posted at 7:32 pm IST. It was rendered under the date 30 Dec, so its record was
  renamed to the real date. The video files keep the `2026-12-30` folder name.
## 2026-12-27: self-change decisions (automatic)

- next self-change: C8 Caption length: short vs long useful caption

## 2026-12-26: weekly run (automatic)
**Data showed:** E1 reel_opening: slide_zoom 3.05 [baseline], kinetic_hook 4.39 [not enough evidence]; E2 lang: en 5.33 [baseline], tanglish 11.63 [not enough evidence]; E9 reel_slot: morning 9.07 [baseline], evening 6.15 [not enough evidence]; E10 anjali_opening: slow_intro 38.1 [baseline], motion_first 11.2 [not enough evidence]
**Decided:** nothing cleared the decision rule
**Belief now:** the defaults in data/experiments.json (reel_opening=slide_zoom, lang_tanglish_share=0.34, reel_slot=morning).

## 2026-12-27: self-change decisions (automatic)

- next self-change: C8 Caption length: short vs long useful caption

## 2026-12-26: weekly run (automatic)
**Data showed:** E1 reel_opening: slide_zoom 3.04 [baseline], kinetic_hook 4.16 [not enough evidence]; E2 lang: en 5.69 [baseline], tanglish 11.7 [not enough evidence]; E9 reel_slot: morning 9.12 [baseline], evening 6.61 [not enough evidence]; E10 anjali_opening: slow_intro 38.1 [baseline], motion_first 11.2 [not enough evidence]
**Decided:** nothing cleared the decision rule
**Belief now:** the defaults in data/experiments.json (reel_opening=slide_zoom, lang_tanglish_share=0.34, reel_slot=morning).
