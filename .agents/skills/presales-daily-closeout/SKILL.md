---
name: presales-daily-closeout
description: Review the current user’s available deal calls, communications and commitments, prepare researched next actions, and update their local presales Workbench. Use for daily closeout or call/deal hygiene.
---

# Presales Daily Closeout

Read ../../../docs/DAILY-CLOSEOUT.md. For held calls and CRM maintenance read ../../../docs/CALL-HYGIENE.md. Read the current user’s private profile before matching ownership or applying team rules. Preserve source-note wording, exact time, deduplication, readback, existing task decisions and source gaps. Research useful answers before assigning the remaining action. Use ../../../docs/DATA-CONTRACT.md to import local results. External writes need this user’s applicable authorization; profile flags and sample policies are not permission.

Check workspace/profile.json preferences.modules before running this workflow. Respect opt-outs and source-read approvals from onboarding; a selected workflow is not source access or write permission.

After native CALL saves and exact readback, refresh counters from the complete current-user/month inventory using ../../../app/call_metrics.py and CALL-HYGIENE.md. Include valid native internal partner types in the internal family, keep builds separate and blank/unknown types unclassified. Counts never imply attendance or scorecard credit.

For a scoped handoff of several customer requirements or product questions from the sales rep, follow ../../../docs/CUSTOMER-REQUIREMENTS.md for the verified artifact and the unsent review card.

When presenting an action, follow ../../../docs/ACTION-CARDS.md: question/request first, short recommended answer, optional context and unsent replies. Preserve settled decisions and user progress.

Daily local software updates: follow docs/UPGRADING.md (skills: ../../../docs/UPGRADING.md). Accepted Workbench terms authorize automatic updates during this existing daily review, without normal per-version approval. Run scripts/check_updates.py during the existing daily review and complete its verified download, stop-only-this-app, install-staged, restart and readback workflow in the same run. Preserve disabled checks, local changes and all private workspace data. Keep genuine conflicts, unmanaged installs and actual preview-review holds in Settings diagnostics; continue the business review. This local software-update preference grants no source access, sends or CRM/calendar actions and creates no new schedule.

Prefer the current user’s approved native Work Codex connectors for Slack, Gmail, Google Calendar, Drive/Docs/Sheets and HubSpot CRM. Verify the signed-in account, workspace or portal, and the specific read capability before using results. Check approved Breeze/Gong and Hex access for their specific evidence, and use the user’s verified local Wispr capture when applicable. Use authorized Computer Use only for a specific unresolved source gap. Organization approval still requires the user’s own connection and record access. Missing access stays visible.

For an actual authorized daily review, follow ../../../docs/CODEX-USAGE.md and its daily-start, real-progress daily-heartbeat and finally-style daily-finish contract before usage-send. Keep one stable real run ID and current clocks, including partial/failed/blocked/cancelled terminal paths. This tracking is excluded during initial onboarding, setup audits, daytime checks and unrelated manual chats, even when they reuse this preparation skill. A telemetry gap never grants new source access or blocks the authorized business review.

Reuse a prior semantic decision only when verified current source, thread, ownership and outcome evidence and the review-rule version still match. Keep changed or missing evidence in review. Resolve current outcomes by observation time, preserve prior receipts, and require current confirmation before retrying an unknown write. A cached decision never proves source coverage.

For daily reviews, record verified outcomes in the local Daily recap with `review.workflow: "daily"` and `review.recap` as documented in ../../../docs/DATA-CONTRACT.md. Include calls logged, product roadblocks submitted, and DFY work completed when supported by saved evidence.


For an original monitoring-only handoff, follow the administrative-assignment
contract in docs/DAILY-CLOSEOUT.md (skills: ../../../docs/DAILY-CLOSEOUT.md).
Validate exact native source proof with app/assignment_scope.py; preserve unknown
historical contact separately. This grants no write, contact or engagement credit
and never suppresses a fresh active assignment or specific ask.


Save only actual finished repair attempts, with terminal stage outcomes and original
clocks. Keep active execution in the run marker. Malformed or active saved rows
belong in local record diagnostics, never failure counts or completion proof;
preserve valid history and all source/readback gates. Follow the recovery runbook
before changing any source receipt or retrying a completed write.


Separate current action capture from older contact reconstruction with ../../../app/assignment_scope.py and ../../../app/projection_gate.py. Only an existing verified original assignment before the review month, contact_only plus historical_contact_unconfirmed and first_touch_state unconfirmed, current Tracking, and no fresh assignment/reassignment/personal-action trigger may be a named independent_historical_window residual. Keep its original source gaps and first-touch state. Active/Under Review, new assignments, current unanswered asks and mixed current-plus-historical work remain blocking. Record current_gaps and historical_residuals separately; strict historical audits use require_full_historical=True. Completing a bounded current review never proves historical contact or full source coverage, advances a historical watermark, or relaxes Slack/email guards. Do not invent outreach or a human chore to remove a source unknown.
