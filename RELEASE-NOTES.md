# Workbench v0.9.0

- Automatically ingest actual terminal review/repair receipts on imports and reopen, without turning polls or elapsed time into failures. Keep an interrupted receipt pending until processed; actual stalled stages require explicit terminal status and clocks.
- Add recovery checks in Settings that distinguish execution failures, source visibility gaps and steps needing user action. The first failure requires substantive diagnosis, a supported fix/test and an affected-phase rerun; a second failure escalates to deep repair immediately. Suggested plans remain separate from verified repairs.
- Add optional technical failure reporting to the fixed Workbench maintainer. Reports contain only allowlisted diagnostic metadata, retain uncertain send outcomes and consolidate repeats. New installs start off; an explicitly consented existing mail path can work without a new relay or mail permission.
- Add resumable Slack read planning with bounded date/conversation partitions, exact message/body/thread evidence, stable closing ID/version checks and a separate fresh final delta. Verified conversation-ID filters also cover group DMs and reject drift to a person-name filter. Missing rows or unreadable bodies remain explicit coverage gaps.

Private progress, source evidence and existing schedules are preserved. Reporting consent stays separate from product ratings, and no source access, customer sends, CRM writes or public publication is granted by installing this release.
