# Next self-change (written 2026-12-12 by the weekly improver)

**Pick: C5 Share Reels to the main feed** (priority 1.0: impact 2 x confidence 0.5 / effort 1)

- Flag: `reel_share_to_feed` (add to config/flags.json; true, with its experiment queued)
- Experiment: E3 (data/experiments.json: arms, control, metric, guard, stopping rule, `flag`, `assign`)
- Spec: Per-post share_to_feed arm (false control, true) assigned at render time; upload_reel reads it from meta variants instead of the REEL_SHARE_TO_FEED env.
- Definition of done: tests; the sandbox dry run passes; a data/changes.json entry with a rollback note (move it out of the backlog, status evaluating); a journal entry saying why this change; nothing on the never-change list touched (compliance guard).

## Ranked backlog

- C5 Share Reels to the main feed: priority 1.0
- C3 Reel cover frame with one bold question: priority 0.6
- C6 Short loop Reel (8 s, seamless loop): priority 0.533
- C4 Hashtag sets: Chennai-local vs finance-education: priority 0.45
- C7 Chennai location tag on Reels: priority 0.45
- C8 Caption length: short vs long useful caption: priority 0.3
- C9 Carousel slide-2 swipe cue redesign: priority 0.3
