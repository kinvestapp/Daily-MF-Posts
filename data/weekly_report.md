# K-Invest weekly report: 20 Dec to 26 Dec 2026

Plain-language summary for the owner. Estimates come with 90% ranges; a "winner" needs at least 90% confidence and enough reach behind it, so most weeks the honest answer is "not enough evidence yet".

## Results this week vs last week

### Instagram

Posts with data: 11 this week, 14 last week.

- reach: 32 (last week 215, -85%)
- non-follower reach: not available yet
- follows: 0 (last week 0)
- saves: 0 (last week 0)
- shares: 0 (last week 0)
- profile visits: 0 (last week 0)
- account reach (all content): 64 (last week 144, -56%)
- account non-follower reach: 26 (last week 125, -79%)
- profile visits (account): 4 (last week 3, +33%)
- enquiries: website taps: 0 (last week 0)
- enquiries: profile link taps: 0 (last week 0)

### Facebook

Posts with data: 6 this week, 6 last week.

- reach: 0 (last week 2, -100%)
- non-follower reach: not available yet
- reactions: 0 (last week 0)
- shares: 0 (last week 0)
- comments: 0 (last week 0)
- link clicks: 0 (last week 0)
- page reach: 1 (last week 1, +0%)
- page follows: 0 (last week 0)
- page views: 6 (last week 0)

## Experiments

- **E1 running** (reel_opening, measured on watch_time): slide_zoom: 3.05 (90% range 1.57 to 5.4, 6 posts, baseline); kinetic_hook: 4.39 (90% range 2.2 to 8.06, 6 posts, not enough evidence)
- **E2 running** (lang, measured on reach): en: 5.33 (90% range 2.62 to 10.14, 7 posts, baseline); tanglish: 11.63 (90% range 3.66 to 32.88, 5 posts, not enough evidence)
- **E9 running** (reel_slot, measured on reach): morning: 9.07 (90% range 3.72 to 20.57, 6 posts, baseline); evening: 6.15 (90% range 2.23 to 14.78, 6 posts, not enough evidence)
- **E10 running** (anjali_opening, measured on hold_3s): slow_intro: 38.1 (90% range 24.4 to 53.2, 1 posts, baseline); motion_first: 11.2 (90% range 3.1 to 26.3, 1 posts, not enough evidence)

## What I changed this week, and why

- Reel watchdog (agent v3)
- Reel watchdog (agent v3)
- Autopilot post history 2026-12-26 [skip ci]
- Reel watchdog (agent v3)
- Reel watchdog (agent v3)
- Reel watchdog (agent v3)
- Reel watchdog (agent v3)
- Autopilot post history 2026-12-25 [skip ci]
- Reel watchdog (agent v3)
- Record evening Reel id (agent v3)
- Autopilot post history 2026-12-24 [skip ci]
- Reel watchdog (agent v3)
- Record evening Reel id (agent v3)
- Autopilot post history 2026-12-23 [skip ci]
- Autopilot post history 2026-12-22 [skip ci]

## Self-changes (code behind flags)

- C1 Kinetic first-second Reel opening: being evaluated by E1 (flag `kinetic_reel`)
- C2 Evening Reel slot (19:30 IST, separate from the 08:00 carousel): being evaluated by E9 (flag `reel_evening_slot`)
- C16 Weekly no-prize money quiz (2-slide carousel: question, then answer) every Wednesday in place of the queued post: being evaluated (flag `weekly_quiz`)
- Next code change: Pick: C8 Caption length: short vs long useful caption** (priority 0.3: impact 1 x confidence 0.3 / effort 1)

## What I will test next

- E3 share_to_feed: Reels currently skip the main grid (REEL_SHARE_TO_FEED=false); sharing them to the feed adds follower reach that seeds the Reels algorithm.
- E4 hashtag_set: Chennai-specific tags (#ChennaiMoms #OMR #Velachery) find more local non-followers than generic finance tags.
- E5 location_tag: A Chennai location tag surfaces Reels to nearby accounts. Needs a location id via the Pages search API; check permission first.

## Approvals I need

1. What is the exact registered name to check for on the Instagram and Facebook home pages (with ARN-366802)? Once you give it, may I turn on profile_disclosure_check, which stops all publishing and emails you whenever either profile does not show both? (cost: none)

## Learning detail (all variables)

**format (reach)**

- **reel**: 6.39 (90% CI 4.46 to 9.02) over 28 post(s), 342 reached, P(beats carousel) 100%. Verdict: not enough evidence
- **carousel**: 2.59 (90% CI 2.17 to 3.08) over 29 post(s), 79 reached. Verdict: baseline
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**Reel language (reach)**

- **tanglish**: 12.09 (90% CI 6.25 to 22.75) over 9 post(s), 220 reached, P(beats en) 98%. Verdict: not enough evidence
- **en**: 4.66 (90% CI 3.18 to 6.68) over 19 post(s), 122 reached. Verdict: baseline
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**Reel opening (watch time)**

- **kinetic_hook**: 4.43 (90% CI 2.23 to 8.12) over 6 post(s), 29 reached, P(beats slide_zoom) 67%. Verdict: not enough evidence
- **slide_zoom**: 3.54 (90% CI 1.95 to 6.02) over 7 post(s), 189 reached. Verdict: baseline
  _unit: seconds (typical Reel); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**Reel opening (reach)**

- **slide_zoom**: 10.36 (90% CI 3.99 to 25.1) over 7 post(s), 189 reached. Verdict: baseline
- **kinetic_hook**: 4.57 (90% CI 2.45 to 7.98) over 6 post(s), 29 reached, P(beats slide_zoom) 10%. Verdict: not enough evidence
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**hook (reach)**

- **belief**: 12.12 (90% CI 2.95 to 42.79) over 4 post(s), 158 reached, P(beats curiosity) 89%. Verdict: not enough evidence
- **belonging**: 5.35 (90% CI 2.35 to 11.32) over 4 post(s), 28 reached, P(beats curiosity) 66%. Verdict: not enough evidence
- **nostalgia**: 5.24 (90% CI 2.35 to 10.84) over 4 post(s), 26 reached, P(beats curiosity) 65%. Verdict: not enough evidence
- **scarcity_of_time**: 5.16 (90% CI 0.52 to 23.46) over 2 post(s), 23 reached, P(beats curiosity) 58%. Verdict: not enough evidence
- **community_fomo**: 5.02 (90% CI 2.06 to 10.91) over 4 post(s), 27 reached, P(beats curiosity) 61%. Verdict: not enough evidence
- **authority**: 4.51 (90% CI 0.93 to 14.88) over 2 post(s), 12 reached, P(beats curiosity) 53%. Verdict: not enough evidence
- **start_early**: 4.42 (90% CI 1.65 to 9.98) over 4 post(s), 25 reached, P(beats curiosity) 53%. Verdict: not enough evidence
- **myth_buster**: 4.35 (90% CI 0.92 to 13.68) over 2 post(s), 11 reached, P(beats curiosity) 51%. Verdict: not enough evidence
- **curiosity**: 4.26 (90% CI 2.32 to 7.27) over 8 post(s), 48 reached. Verdict: baseline
- **surprise_fact**: 4.18 (90% CI 2.1 to 7.63) over 4 post(s), 17 reached, P(beats curiosity) 48%. Verdict: not enough evidence
- **empathy**: 3.47 (90% CI 1.47 to 7.17) over 4 post(s), 15 reached, P(beats curiosity) 36%. Verdict: not enough evidence
- **humor**: 2.98 (90% CI 0.62 to 8.86) over 2 post(s), 5 reached, P(beats curiosity) 30%. Verdict: not enough evidence
- **awe**: 2.8 (90% CI 0.83 to 6.8) over 3 post(s), 8 reached, P(beats curiosity) 25%. Verdict: not enough evidence
- **hope**: 2.25 (90% CI 0.84 to 4.72) over 4 post(s), 8 reached, P(beats curiosity) 14%. Verdict: not enough evidence
- **relief**: 2.19 (90% CI 0.77 to 4.73) over 4 post(s), 8 reached, P(beats curiosity) 13%. Verdict: not enough evidence
- **pride**: 1.72 (90% CI 0.02 to 6.2) over 2 post(s), 2 reached, P(beats curiosity) 14%. Verdict: not enough evidence
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**series (reach)**

- **SALARY DAY**: 6.03 (90% CI 2.86 to 11.93) over 12 post(s), 209 reached, P(beats 60-SECOND MONEY) 88%. Verdict: not enough evidence
- **AMMA'S WAY, OUR WAY**: 5.34 (90% CI 2.39 to 10.77) over 4 post(s), 26 reached, P(beats 60-SECOND MONEY) 82%. Verdict: not enough evidence
- **MYTH OR FACT**: 4.42 (90% CI 0.98 to 13.91) over 2 post(s), 11 reached, P(beats 60-SECOND MONEY) 64%. Verdict: not enough evidence
- **NAMMA CHENNAI SAVES**: 3.9 (90% CI 2.56 to 5.78) over 14 post(s), 72 reached, P(beats 60-SECOND MONEY) 66%. Verdict: not enough evidence
- **60-SECOND MONEY**: 3.46 (90% CI 2.55 to 4.62) over 21 post(s), 93 reached. Verdict: baseline
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**theme (reach)**

- **midnight_gold**: 4.28 (90% CI 3.39 to 5.35) over 53 post(s), 407 reached. Verdict: baseline
- **warm_saffron**: 2.7 (90% CI 0.8 to 6.57) over 4 post(s), 14 reached, P(beats midnight_gold) 19%. Verdict: not enough evidence
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**posting slot (reach)**

- **00h**: 7.02 (90% CI 1.85 to 21.62) over 2 post(s), 21 reached, P(beats 08h) 84%. Verdict: not enough evidence
- **22h**: 6.87 (90% CI 1.31 to 25.85) over 2 post(s), 26 reached, P(beats 08h) 80%. Verdict: not enough evidence
- **01h**: 5.27 (90% CI 1.01 to 18.65) over 2 post(s), 17 reached, P(beats 08h) 70%. Verdict: not enough evidence
- **20h**: 5.22 (90% CI 1.28 to 15.77) over 2 post(s), 14 reached, P(beats 08h) 72%. Verdict: not enough evidence
- **06h**: 5.09 (90% CI 1.9 to 12.0) over 4 post(s), 30 reached, P(beats 08h) 74%. Verdict: not enough evidence
- **19h**: 5.01 (90% CI 2.2 to 10.25) over 8 post(s), 82 reached, P(beats 08h) 76%. Verdict: not enough evidence
- **16h**: 4.37 (90% CI 2.56 to 7.22) over 6 post(s), 29 reached, P(beats 08h) 71%. Verdict: not enough evidence
- **08h**: 3.56 (90% CI 2.45 to 5.03) over 24 post(s), 187 reached. Verdict: baseline
- **11h**: 2.97 (90% CI 0.62 to 8.84) over 2 post(s), 5 reached, P(beats 08h) 39%. Verdict: not enough evidence
- **17h**: 2.47 (90% CI 0.97 to 5.06) over 4 post(s), 9 reached, P(beats 08h) 22%. Verdict: not enough evidence
- **07h**: 2.18 (90% CI -0.27 to 13.05) over 1 post(s), 1 reached, P(beats 08h) 31%. Verdict: not enough evidence
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**format (saves per 1,000)**

- **carousel**: 2.83 (90% CI 0.02 to 23.56) over 29 post(s), 79 reached. Verdict: baseline
- **reel**: 0.68 (90% CI 0.01 to 5.64) over 28 post(s), 342 reached, P(beats carousel) 29%. Verdict: not enough evidence
  _unit: saves per 1,000 reached; winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

