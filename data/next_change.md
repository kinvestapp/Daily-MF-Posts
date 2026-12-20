# Next self-change (written 2026-12-20 by the weekly improver)

**Pick: C8 Caption length: short vs long useful caption** (priority 0.3: impact 1 x confidence 0.3 / effort 1)

- Flag: `caption_length` (add to config/flags.json; true, with its experiment queued)
- Experiment: E7 (data/experiments.json: arms, control, metric, guard, stopping rule, `flag`, `assign`)
- Spec: Long arm adds 3 short how-to lines (linted) before the footer. Metric: saves per account reached on carousels.
- Definition of done: tests; the sandbox dry run passes; a data/changes.json entry with a rollback note (move it out of the backlog, status evaluating); a journal entry saying why this change; nothing on the never-change list touched (compliance guard).

## Ranked backlog

- C8 Caption length: short vs long useful caption: priority 0.3
- C9 Carousel slide-2 swipe cue redesign: priority 0.3
- C5 Share Reels to the main feed: priority 1.0 (blocked: reel experiment slots full (4 running))
- C3 Reel cover frame with one bold question: priority 0.6 (blocked: reel experiment slots full (4 running))
- C6 Short loop Reel (8 s, seamless loop): priority 0.533 (blocked: reel experiment slots full (4 running))
- C4 Hashtag sets: Chennai-local vs finance-education: priority 0.45 (blocked: reel experiment slots full (4 running))
- C7 Chennai location tag on Reels: priority 0.45 (blocked: reel experiment slots full (4 running))
