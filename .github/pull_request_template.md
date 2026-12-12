## What and why

<!-- One change. Which metric should it move (non-follower reach first), and what evidence points to it? -->

## Flag and evaluation

- Flag: `...` in config/flags.json
- Registered in data/changes.json as `C..` (evaluation: experiment `E..` / before_after / none)
- Stopping rule:

## Rollback

<!-- How to switch it off without a code change, and what happens to anything already in flight. -->

## Checks

- [ ] Tests added; pytest passes
- [ ] Sandbox dry run passes
- [ ] Nothing on the never-change list touched (compliance guard)
- [ ] Journal entry in data/agent_journal.md
