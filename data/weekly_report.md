# K-Invest weekly report: 06 Dec to 12 Dec 2026

Plain-language summary for the owner. Estimates come with 90% ranges; a "winner" needs at least 90% confidence and enough reach behind it, so most weeks the honest answer is "not enough evidence yet".

## Results this week vs last week

### Instagram

Posts with data: 12 this week, 14 last week.

- reach: 80 (last week 74, +8%)
- non-follower reach: not available yet
- follows: 0 (last week 0)
- saves: 0 (last week 0)
- shares: 0 (last week 0)
- profile visits: 0 (last week 0)
- account reach (all content): 77 (last week 57, +35%)
- account non-follower reach: 61 (last week 40, +52%)
- profile visits (account): 8 (last week 6, +33%)
- enquiries: website taps: 0 (last week 0)
- enquiries: profile link taps: 0 (last week 0)

### Facebook

Posts with data: 6 this week, 7 last week.

- reach: 4 (last week 0)
- non-follower reach: not available yet
- reactions: 0 (last week 0)
- shares: 0 (last week 0)
- comments: 0 (last week 0)
- link clicks: 0 (last week 0)
- page reach: 2 (last week 0)
- page follows: 0 (last week 0)
- page views: 0 (last week 0)

## Experiments

- **E1 running** (reel_opening, measured on watch_time): no data yet
- **E2 running** (lang, measured on reach): no data yet
- **E9 running** (reel_slot, measured on reach): no data yet

## What I changed this week, and why

- Phase 3: self-change loop with automatic flag rollback; first change C2 evening Reel slot
- Fix workflow YAML broken by commit messages containing ': '; test that every workflow parses
- Commit step: rebase and retry instead of git-auto-commit-action; union-merge append-only logs
- v3 Phase 2: kinetic Reel opening (E1 challenger), render-time assignment, journal
- v3 Phase 1: Bayesian learner with uncertainty, experiment registry, honest strategist, weekly owner report
- Clock: catch up a missed daily post once when a chain starts fresh
- Compliance guard: semantic stricter-only check for the linter; run the base branch's guard and tests
- v3 Phase 0: on-time clock, Facebook + follower-split insights, no silent failures, kill switch, compliance guard
- Add K-Invest Lens daily stock carousel (stock_lens)

## Self-changes (code behind flags)

- C1 Kinetic first-second Reel opening: being evaluated by E1 (flag `kinetic_reel`)
- C2 Evening Reel slot (19:30 IST, separate from the 08:00 carousel): being evaluated by E9 (flag `reel_evening_slot`)
- Next code change: Pick: C5 Share Reels to the main feed** (priority 1.0: impact 2 x confidence 0.5 / effort 1)

## What I will test next

- E3 share_to_feed: Reels currently skip the main grid (REEL_SHARE_TO_FEED=false); sharing them to the feed adds follower reach that seeds the Reels algorithm.
- E4 hashtag_set: Chennai-specific tags (#ChennaiMoms #OMR #Velachery) find more local non-followers than generic finance tags.
- E5 location_tag: A Chennai location tag surfaces Reels to nearby accounts. Needs a location id via the Pages search API; check permission first.

## Approvals I need

None this week.

## Learning detail (all variables)

**format (reach)**

- **reel**: 5.79 (90% CI 3.74 to 8.74) over 15 post(s), 124 reached, P(beats carousel) 99%. Verdict: not enough evidence
- **carousel**: 2.62 (90% CI 2.01 to 3.37) over 15 post(s), 40 reached. Verdict: baseline
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**Reel language (reach)**

- **tanglish**: 11.46 (90% CI 5.8 to 21.76) over 4 post(s), 57 reached, P(beats en) 97%. Verdict: not enough evidence
- **en**: 4.43 (90% CI 2.61 to 7.22) over 11 post(s), 67 reached. Verdict: baseline
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**Reel opening (watch time)**

- no data yet

**Reel opening (reach)**

- no data yet

**hook (reach)**

- **belonging**: 5.31 (90% CI 2.32 to 11.26) over 4 post(s), 28 reached, P(beats hope) 90%. Verdict: not enough evidence
- **nostalgia**: 5.21 (90% CI 2.33 to 10.76) over 4 post(s), 26 reached, P(beats hope) 90%. Verdict: not enough evidence
- **community_fomo**: 4.98 (90% CI 2.04 to 10.84) over 4 post(s), 27 reached, P(beats hope) 88%. Verdict: not enough evidence
- **curiosity**: 4.66 (90% CI 1.62 to 11.21) over 4 post(s), 31 reached, P(beats hope) 84%. Verdict: not enough evidence
- **authority**: 4.46 (90% CI 0.91 to 14.73) over 2 post(s), 12 reached, P(beats hope) 79%. Verdict: not enough evidence
- **start_early**: 4.39 (90% CI 1.63 to 9.91) over 4 post(s), 25 reached, P(beats hope) 83%. Verdict: not enough evidence
- **humor**: 2.93 (90% CI 0.61 to 8.73) over 2 post(s), 5 reached, P(beats hope) 63%. Verdict: not enough evidence
- **hope**: 2.23 (90% CI 0.83 to 4.67) over 4 post(s), 8 reached. Verdict: baseline
- **pride**: 1.69 (90% CI 0.01 to 6.1) over 2 post(s), 2 reached, P(beats hope) 38%. Verdict: not enough evidence
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**series (reach)**

- **AMMA'S WAY, OUR WAY**: 5.34 (90% CI 2.4 to 10.77) over 4 post(s), 26 reached, P(beats NAMMA CHENNAI SAVES) 69%. Verdict: not enough evidence
- **60-SECOND MONEY**: 4.72 (90% CI 2.18 to 9.28) over 6 post(s), 43 reached, P(beats NAMMA CHENNAI SAVES) 60%. Verdict: not enough evidence
- **NAMMA CHENNAI SAVES**: 4.13 (90% CI 2.39 to 6.81) over 10 post(s), 57 reached. Verdict: baseline
- **SALARY DAY**: 3.33 (90% CI 1.5 to 6.62) over 6 post(s), 28 reached, P(beats NAMMA CHENNAI SAVES) 34%. Verdict: not enough evidence
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**theme (reach)**

- **midnight_gold**: 4.25 (90% CI 3.19 to 5.59) over 26 post(s), 150 reached. Verdict: baseline
- **warm_saffron**: 2.68 (90% CI 0.8 to 6.51) over 4 post(s), 14 reached, P(beats midnight_gold) 20%. Verdict: not enough evidence
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**posting slot (reach)**

- **00h**: 6.94 (90% CI 1.82 to 21.4) over 2 post(s), 21 reached, P(beats 16h) 74%. Verdict: not enough evidence
- **22h**: 6.04 (90% CI 0.93 to 24.77) over 2 post(s), 25 reached, P(beats 16h) 65%. Verdict: not enough evidence
- **01h**: 5.21 (90% CI 0.99 to 18.54) over 2 post(s), 17 reached, P(beats 16h) 59%. Verdict: not enough evidence
- **20h**: 5.16 (90% CI 1.25 to 15.65) over 2 post(s), 14 reached, P(beats 16h) 60%. Verdict: not enough evidence
- **06h**: 5.06 (90% CI 1.88 to 11.97) over 4 post(s), 30 reached, P(beats 16h) 60%. Verdict: not enough evidence
- **16h**: 4.35 (90% CI 2.55 to 7.18) over 6 post(s), 29 reached. Verdict: baseline
- **19h**: 3.48 (90% CI 0.81 to 10.16) over 2 post(s), 7 reached, P(beats 16h) 37%. Verdict: not enough evidence
- **11h**: 2.93 (90% CI 0.61 to 8.73) over 2 post(s), 5 reached, P(beats 16h) 28%. Verdict: not enough evidence
- **17h**: 2.44 (90% CI 0.96 to 5.0) over 4 post(s), 9 reached, P(beats 16h) 14%. Verdict: not enough evidence
- **08h**: 1.98 (90% CI 0.65 to 4.34) over 4 post(s), 7 reached, P(beats 16h) 9%. Verdict: not enough evidence
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**format (saves per 1,000)**

- **carousel**: 5.59 (90% CI 0.05 to 46.08) over 15 post(s), 40 reached. Verdict: baseline
- **reel**: 1.87 (90% CI 0.02 to 15.53) over 15 post(s), 124 reached, P(beats carousel) 33%. Verdict: not enough evidence
  _unit: saves per 1,000 reached; winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

