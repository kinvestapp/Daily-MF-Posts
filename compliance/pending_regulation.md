# Pending regulation

<!-- Machine-readable. agent_v2/anjali_gate.py reads the first `status:` line. Only the owner may change it to
     `status: resolved` (approval A4 in data/approvals.json). The agent never edits this line. -->
status: resolved

## SEBI consultation: Common Advertisement Code (June 2026)

- **Recorded:** 2026-12-17, from the owner's brief for the Anjali content series.
- **What we know:** SEBI published a consultation in June 2026 on a Common Advertisement Code covering
  advertisements by regulated entities, which would include social-media content by mutual fund distributors.
- **Not verified here:** the paper's number, the comment deadline, whether final rules have been issued, and
  their effective date. sebi.gov.in is not reachable from this repository's automation, so the agent has not
  read the paper. The owner should confirm the current status.
- **Effect until resolved:**
  - every new template is `compliance.status: pending_review` with `auto_publish: false`
    (enforced by `tests/test_anjali_compliance.py`);
  - `agent_v2/anjali_gate.can_publish` refuses every Anjali, explainer and series post;
  - experiments E10 to E14 stay queued (`agent_v2/experiments.start_queued` skips them).
- **To resolve:** the owner reviews the final code (or confirms nothing changed for MFD social content),
  updates the templates if needed, sets `status: resolved` above and adds a line below.

## Log

| Date | Status | By | Note |
|------|--------|----|------|
| 2026-12-17 | open | agent | Recorded from the owner's brief. Details not yet verified. |
| 2026-12-17 | resolved | owner | Owner confirmed in session (approval A4) that the consultation is resolved for MFD social-media content. Templates may leave pending review once the owner reviews each one. |
