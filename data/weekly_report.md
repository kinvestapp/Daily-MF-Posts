# K-Invest weekly report: 05 Dec to 11 Dec 2026

Plain-language summary for the owner. Estimates come with 90% ranges; a "winner" needs at least 90% confidence and enough reach behind it, so most weeks the honest answer is "not enough evidence yet".

## Results this week vs last week

### Instagram

Posts with data: 12 this week, 14 last week.

- reach: 70 (last week 67, +4%)
- non-follower reach: not available yet
- follows: 0 (last week 0)
- saves: 0 (last week 0)
- shares: 0 (last week 0)
- profile visits: 0 (last week 0)

### Facebook

Posts with data: 0 this week, 0 last week.

- reach: not available yet
- non-follower reach: not available yet
- reactions: not available yet
- shares: not available yet
- comments: not available yet
- link clicks: not available yet

## Experiments

- **E1 running** (reel_opening, measured on watch_time): no data yet
- **E2 running** (lang, measured on reach): no data yet

## What I changed this week, and why

- v3 Phase 0: on-time clock, Facebook + follower-split insights, no silent failures, kill switch, compliance guard
- Add K-Invest Lens daily stock carousel (stock_lens)

## What I will test next

- E3 share_to_feed: Reels currently skip the main grid (REEL_SHARE_TO_FEED=false); sharing them to the feed adds follower reach that seeds the Reels algorithm.
- E4 hashtag_set: Chennai-specific tags (#ChennaiMoms #OMR #Velachery) find more local non-followers than generic finance tags.
- E5 location_tag: A Chennai location tag surfaces Reels to nearby accounts. Needs a location id via the Pages search API; check permission first.

## Approvals I need

1. May I keep proposing 2 boosts a month (Rs 300 to 500 each, 3 days, Chennai + 25 km, age 25 to 45, goal: profile visits) on the Reel with the most non-follower reach? You press Boost each time; I never spend. (cost: Rs 600 to 1,000 a month)
2. Stock Lens posts label individual stocks 'Undervalued' or 'Overvalued'. For an AMFI-registered MFD this can read as buy/sell advice. May I switch the label to the softer 'Below / Near / Above model value' (repository variable VERDICT_STYLE=soft), or would you rather pause Stock Lens? (cost: none)

## Learning detail (all variables)

**format (reach)**

- **reel**: 5.36 (90% CI 3.4 to 8.22) over 14 post(s), 108 reached, P(beats carousel) 99%. Verdict: not enough evidence
- **carousel**: 2.42 (90% CI 1.84 to 3.14) over 14 post(s), 34 reached. Verdict: baseline
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**Reel language (reach)**

- **tanglish**: 11.31 (90% CI 5.66 to 21.65) over 4 post(s), 57 reached, P(beats en) 98%. Verdict: not enough evidence
- **en**: 3.86 (90% CI 2.24 to 6.35) over 10 post(s), 51 reached. Verdict: baseline
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**Reel opening (watch time)**

- no data yet

**Reel opening (reach)**

- no data yet

**hook (reach)**

- **community_fomo**: 4.91 (90% CI 1.99 to 10.74) over 4 post(s), 27 reached, P(beats hope) 88%. Verdict: not enough evidence
- **nostalgia**: 4.79 (90% CI 2.01 to 10.35) over 4 post(s), 25 reached, P(beats hope) 88%. Verdict: not enough evidence
- **curiosity**: 4.59 (90% CI 1.59 to 11.07) over 4 post(s), 31 reached, P(beats hope) 84%. Verdict: not enough evidence
- **authority**: 4.34 (90% CI 0.87 to 14.33) over 2 post(s), 12 reached, P(beats hope) 78%. Verdict: not enough evidence
- **start_early**: 4.33 (90% CI 1.6 to 9.81) over 4 post(s), 25 reached, P(beats hope) 83%. Verdict: not enough evidence
- **belonging**: 3.55 (90% CI 0.93 to 10.01) over 2 post(s), 7 reached, P(beats hope) 73%. Verdict: not enough evidence
- **humor**: 2.86 (90% CI 0.59 to 8.48) over 2 post(s), 5 reached, P(beats hope) 63%. Verdict: not enough evidence
- **hope**: 2.19 (90% CI 0.82 to 4.57) over 4 post(s), 8 reached. Verdict: baseline
- **pride**: 1.64 (90% CI 0.0 to 5.84) over 2 post(s), 2 reached, P(beats hope) 38%. Verdict: not enough evidence
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**series (reach)**

- **AMMA'S WAY, OUR WAY**: 4.91 (90% CI 2.06 to 10.34) over 4 post(s), 25 reached, P(beats NAMMA CHENNAI SAVES) 74%. Verdict: not enough evidence
- **60-SECOND MONEY**: 4.67 (90% CI 2.15 to 9.19) over 6 post(s), 43 reached, P(beats NAMMA CHENNAI SAVES) 72%. Verdict: not enough evidence
- **NAMMA CHENNAI SAVES**: 3.38 (90% CI 1.8 to 5.88) over 8 post(s), 36 reached. Verdict: baseline
- **SALARY DAY**: 3.29 (90% CI 1.48 to 6.55) over 6 post(s), 28 reached, P(beats NAMMA CHENNAI SAVES) 48%. Verdict: not enough evidence
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**theme (reach)**

- **midnight_gold**: 3.91 (90% CI 2.89 to 5.21) over 24 post(s), 128 reached. Verdict: baseline
- **warm_saffron**: 2.64 (90% CI 0.78 to 6.4) over 4 post(s), 14 reached, P(beats midnight_gold) 23%. Verdict: not enough evidence
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**posting slot (reach)**

- **22h**: 5.9 (90% CI 0.88 to 24.42) over 2 post(s), 25 reached, P(beats 16h) 65%. Verdict: not enough evidence
- **01h**: 5.09 (90% CI 0.94 to 18.24) over 2 post(s), 17 reached, P(beats 16h) 58%. Verdict: not enough evidence
- **06h**: 4.98 (90% CI 1.84 to 11.85) over 4 post(s), 30 reached, P(beats 16h) 60%. Verdict: not enough evidence
- **20h**: 4.49 (90% CI 0.89 to 14.71) over 2 post(s), 13 reached, P(beats 16h) 52%. Verdict: not enough evidence
- **16h**: 4.3 (90% CI 2.52 to 7.12) over 6 post(s), 29 reached. Verdict: baseline
- **19h**: 3.39 (90% CI 0.78 to 9.91) over 2 post(s), 7 reached, P(beats 16h) 36%. Verdict: not enough evidence
- **11h**: 2.86 (90% CI 0.59 to 8.48) over 2 post(s), 5 reached, P(beats 16h) 27%. Verdict: not enough evidence
- **17h**: 2.4 (90% CI 0.95 to 4.9) over 4 post(s), 9 reached, P(beats 16h) 14%. Verdict: not enough evidence
- **08h**: 1.94 (90% CI 0.64 to 4.24) over 4 post(s), 7 reached, P(beats 16h) 8%. Verdict: not enough evidence
  _unit: accounts per post (typical); winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

**format (saves per 1,000)**

- **carousel**: 6.57 (90% CI 0.06 to 53.91) over 14 post(s), 34 reached. Verdict: baseline
- **reel**: 2.14 (90% CI 0.02 to 17.85) over 14 post(s), 108 reached, P(beats carousel) 33%. Verdict: not enough evidence
  _unit: saves per 1,000 reached; winner needs P >= 90% and >= 300 reach and >= 5 posts per arm_

