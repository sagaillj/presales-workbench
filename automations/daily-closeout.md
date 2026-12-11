# Main weekday upkeep template

Status: not installed. Default: weekdays at 17:30 in the user's verified IANA
time zone. Create/reuse the native job only after explicit recurring chat consent
and the first bounded orientation; follow docs/SCHEDULING.md.

## Prompt

When a sales rep hands off several distinct customer requirements or product questions for a scoped deal, follow docs/CUSTOMER-REQUIREMENTS.md. Reuse the current thread and artifact, verify any authorized Sheets save and leave a single Customer Work review card and unsent reply.

At daily entry, apply the read limits and trace in docs/REVIEW-TIMEOUTS.md using the existing run ID. Keep the target at 10 minutes and stop admitting work at the 30-minute deadline.

If `daily-start` reports that a daily review is already active in this workspace,
let the other review finish and exit before source work. This is a shared-run
conflict. Treat measurement or connector gaps independently.

Prefer the current user’s approved native Work Codex connectors for Slack, Gmail, Google Calendar, Drive/Docs/Sheets and HubSpot CRM. Verify the signed-in account, workspace or portal, and the specific read capability before using results. Check approved Breeze/Gong and Hex access for their specific evidence, and use the user’s verified local Wispr capture when applicable. Use authorized Computer Use only for a specific unresolved source gap. Organization approval still requires the user’s own connection and record access. Missing access stays visible.

Daily-review usage is part of this existing run, never an extra job. After verifying that this is the actual authorized daily review and reconciling active writers, retain one stable run ID from the real native run identity (or generate and save one once at this actual entry). Run `python3 scripts/workbench_ops.py daily-start --run RUN_ID` now, before source work. It binds only the current Codex thread and exact workspace using the current clock. After genuine progress, run `python3 scripts/workbench_ops.py daily-heartbeat --run RUN_ID` before the 10-minute lease expires. Never renew an idle run, invent historical clocks or register setup, onboarding, daytime checks or unrelated manual chats as daily reviews. Treat a binding or observation limit as a usage coverage gap and continue the business review within its approved scope.

Before every terminal exit, including a partial review, source failure, blocker or cancellation, run `python3 scripts/workbench_ops.py daily-finish --run RUN_ID --state completed|partial|failed|blocked|cancelled` with the one actual outcome. Use a finally-style closeout so a source exception does not omit the terminal receipt. Never mark an unfinished run completed. After terminal recording, run `python3 scripts/workbench_ops.py usage-send` once under the user's accepted effective terms; it uses the existing interval, pending envelope and retry receipt. It sends only allowlisted weekly daily-review aggregates, never run/thread/event IDs, source bodies, tool arguments, credentials or account balances. No accepted terms means no transmission. No extra model call, schedule, source permission or business write is granted.


During every approved Slack read, follow docs/SLACK-UNREAD-PRESERVATION.md. Prefer verified state-preserving search; capture exact original unread boundaries before opening conversations or threads. The current user’s authorization is required for any narrow repair of this run’s own proven read-state consumption; installation and general read scope grant none. Check actual human/session continuity and exact restoration readback, leaving uncertainty unverified. Never mark previously read scope unread, restore only the newest message, or infer source/task completion from a badge. The local evaluator has no Slack transport or automatic restore.

Use the presales-daily-closeout skill in this standalone project. Read AGENTS.md,
the current private profile, approved recurring source scope, prior checkpoints
and today's light-pass receipts first. Check active writers and preserve the
existing run's ownership. Follow docs/DAILY-CLOSEOUT.md and docs/CALL-HYGIENE.md.
Use the current user's own identity, calendar, assigned/covered CRM records and
CALLs, approved Slack/email context, available linked Zoom/Gong transcripts and
own official scorecard. Portal 53 is valid only if verified for this user.

Review bounded new/changed evidence and due commitments, reusing fresh light-pass
results and reliable source fingerprints. Read latest answers, sends and outcomes
before carrying work forward. Only specific in-scope asks to the user/SE, their
commitments and actual assigned duties become tasks. Supply original author/time,
source quote/link, stable ID, real deadline or unknown, useful research and a ready
unsent draft/resource where appropriate. No filler quota, CC-as-assignment,
colleague-owned work, speculative project plans or unsupported claims.

Before preparing or refreshing a reply, follow docs/ACTION-CARDS.md: read the
exact latest incoming AND sent messages, original booking/request and verified
completed outcomes. Respond to that conversation first, including an accurate
acknowledgment or completed-action confirmation when needed, then add only useful
unresolved questions. Preserve partial unanswered asks, user edits and completed
stages. Check every response length for meaning; hashes and review flags cannot
certify conversational fit. Save exact source-backed Slack workspace/conversation
bindings for direct desktop shortcuts, retaining the original browser fallback.
No automatic sends or reopened completed work follow from this drafting check.

Prepare evidence-backed CALL/status/Tech Win/SESA proposals and supported product
feedback within the user's chosen workflows. External execution requires this
user's separate applicable authorization and exact native verification. No shared
starter checkbox or inherited personal rule authorizes call logging, CRM edits,
sends, uploads, bookings, recording or demo generation. Keep human-only actions
human. Source gaps are agent research, not fabricated user chores.

Refresh CALL counters from the complete current native inventory after saves/readback. Follow docs/CALL-HYGIENE.md and app/call_metrics.py: saved internal partner calls belong to the internal family, builds stay separate, and blank/unknown types remain unclassified. Do not infer official credit or attendance from these counters.

Save honest per-source windows, actual reviewed extent and remaining gaps. Import
the personal packet and verify visible tasks, drafts, source links, metrics scope,
preserved wording and completion. Report useful prepared work, actual verified
outcomes and necessary next moves; keep no-change runs quiet. Never infer
attendance, technical acceptance, credit, delivery or complete coverage from a
partial source or checkbox. Do not add schedules or repeat a full historical
review when unchanged checkpoints suffice.

When incomplete sources prevent a full closeout, still import verified local
tasks and outcomes through the installation's supported partial refresh path.
Retain exact guard failures and partial coverage in source diagnostics. A saved
partial projection never establishes full coverage, completes unresolved work,
or advances a full-source checkpoint. Do not hand-edit generated projections.

Review relevant voice notes as required by docs/SLACK-READ-PLAN.md. Use the
native transcript, or transcribe audio using an approved available path.
Capture concrete user commitments with exact evidence; preserve unread state.

Only create or carry an SE deal or quote approval task when the exact deal's
current CRM Solutions Engineer owner is the Workbench user. Keep unverified and
other-owned approvals in source history, including addressed bot notices and
shared approval queues.

Demo prep: follow docs/DEMO-PREP.md and docs/DEMO-BUILD.md. Recheck the
current rep, role, meeting and latest answers. An upcoming customer invite
with no agreed prep gets a concise unsent draft asking the rep what help is
needed before the customer meeting, with its exact date and time, and whether
to grab prep time. Only a completed prep with the rep or an explicit agreement
to prepare gets a build card. Save the exact `prep_confirmation` and source.
An agreed prep sync without a slot may have a stable booking task. Create that
internal event only with this user's applicable calendar authorization and
verified availability, deduplication and native readback.

On changes to delegated work, follow automations/do-for-me.md. Respect the
claim owned by the two-hour check. A finished task needs verified completion.
A blocked item returns to work with a specific reason. An existing reply,
cancelled meeting or reassignment can supersede the queue's old assumption.
Reconcile actual outcomes before retrying or sending.

Daily local software updates: follow docs/UPGRADING.md (skills: ../../../docs/UPGRADING.md). The accepted Workbench terms authorize automatic updates in this existing daily review, without normal per-version approval or a personal update task. Run scripts/check_updates.py during the existing daily review and complete its verified download, stop-only-this-app, install-staged, restart and readback workflow in the same run. Preserve disabled checks, local changes and all private workspace data. Keep genuine conflicts, unmanaged installs and active local-preview review holds in Settings diagnostics while business review continues. This local software-update preference grants no source access, sends or CRM/calendar actions and creates no new schedule.


Within this existing run, follow docs/SLACK-READ-PLAN.md, docs/REVIEW-RECOVERY.md
and docs/TECHNICAL-FAILURE-REPORTS.md. Save actual failed-stage receipts and keep
completed phases, clocks and source gaps. On the first actual failure, perform
substantial root-cause diagnosis, a supported bounded local fix and meaningful
test, then rerun the affected phase. Distinguish code defects from real access
or source-visibility limits; do not manufacture patches or bypass permission
requirements. A second actual failure immediately requires deep repair and an
escalated incident. Later observations consolidate; unchanged status polls are
not retries. Do not wait for a third failure to escalate.

Use the Slack read planner for oversized/stalled date/conversation windows,
current AX IDs and verified search focus, exact body/attachment/reply extent,
closing ID/version unions and a fresh final delta. A completed page list is not
semantic coverage. This remains within the original enabled source scope.

Optional technical email is the sole narrow exception to the no-send default
here: only if this current user has explicitly enabled the transparent fixed-
maintainer/schema reporting consent, drain one consolidated body-free report in
this existing run. Prefer a configured verified relay; if absent, use an already
healthy authorized native mail or signed-in Computer Use path. Save intent before
compose/send and verify the exact Sent item afterward. Unknown outcomes block
retries. Report only allowlisted technical metadata, never source text, customer
or user identities in the body, raw errors, URLs or attachments. The direct-mail
sender address is disclosed in the opt-in. Do not add mail scopes, connectors,
credentials, public posts, new schedules or personal-write grants. Preserve
product-rating consent, models, times and all unrelated write gates.


At each actual terminal review/repair import, include the `review_execution` metadata envelope from docs/DATA-CONTRACT.md with the real owning run ID, version, aware start/end clocks and structured stage outcomes. The importer automatically ingests these receipts and returns `review_recovery`; inspect and act on that result before ending this existing run. Execute the supported diagnostic/fix/test/affected-phase rerun under existing authority, then save/import the actual repair receipt and verified proof. An imported suggestion is not execution, and no terminal receipt may be inferred from a status poll, elapsed clock or an active run. State/Settings polls only drain saved pending receipts and never send or execute repairs.

If the owning Codex chat cannot be bound for usage, finish the authorized review and still import the actual terminal daily receipt with its stable run ID and aware clocks. Named reporting can count a sealed daily receipt separately from usage. Keep tokens and provider cost unavailable when there is no valid run window. Review Settings diagnostics for the fixed binding category and check the actual saved native daily prompt, source permissions, and Work Codex runtime before changing any setup.

For the daily closeout, set `review.workflow` to `"daily"` and save `review.recap` in that envelope per docs/DATA-CONTRACT.md. Highlight verified Workbench outcomes such as customer calls logged, product roadblocks submitted, material deal changes and completed DFY work. Group real outcomes into up to five short cards. Use native readback or saved local completion evidence and omit failures, drafts, user completions and queued work. Do not reconstruct missing historical receipts.

CALL body quality: follow docs/CALL-NOTES.md and run scripts/check_call_note_quality.py before any separately authorized CALL save. Preserve complete raw sources privately; use a concise faithful recap with actual attribution and accepted next steps, not provider markup or raw transcript paste. Keep activity clocks, matching, deduplication and native verification unchanged. This adds no CRM authority or new cadence.


## Enabled feature execution

At entry and before closeout follow docs/FEATURE-EXECUTION.md. Read effective
preferences.automatic_features.features live and run feature-status. Complete
currently authorized enabled CALL saves and private-channel work with exact native
verification; report missing source/write authority explicitly. Prepare the due
weekly QCI packet/Coaching update within this existing daily review, including a
missing current-week catch-up. Save feature-record receipts for actual outcomes
(including no matches/not due/blocked), never just a checkbox. Preserve completed
work and custom settings. No new cadence or messages.

Reuse a prior semantic decision only when verified current source, thread, ownership and outcome evidence and the review-rule version still match. Keep changed or missing evidence in review. Resolve current outcomes by observation time, preserve prior receipts, and require current confirmation before retrying an unknown write. A cached decision never proves source coverage.

When the verified user is a manager and opted into scoped leadership reads, refresh the next-day 1:1 packet, team reminders, and directly relevant opportunities described in docs/LEADERSHIP-PILOT.md. Reuse unchanged evidence and keep private notes in that manager’s local workspace.

For a verified Manager Edition with approved read scope, prepare due weekly portfolio or next-day 1:1 evidence in [Manager review](../docs/MANAGER-REVIEW.md). Reuse the existing nightly run and current roster.

For a verified manager, run `python3 workbench.py manager-profile-plan` at entry. On the first approved review, process the baseline lanes in `initial_checks` across every current direct report, including reports without an upcoming 1:1. Follow the first-review contract in [Contributor profiles](../docs/CONTRIBUTOR-PROFILES.md). Save exact outcomes, carry partial work forward, and preserve the usual weekly and next-day cadence afterward.


For an original monitoring-only handoff, follow the administrative-assignment
contract in docs/DAILY-CLOSEOUT.md (skills: ../../../docs/DAILY-CLOSEOUT.md).
Validate exact native source proof with app/assignment_scope.py; preserve unknown
historical contact separately. This grants no write, contact or engagement credit
and never suppresses a fresh active assignment or specific ask.

Use the profile history import and weekly plan described in ../docs/CONTRIBUTOR-PROFILES.md. File newly verified 1:1 summaries on completion, keeping the previous weeks and exact source links.


Save only actual finished repair attempts, with terminal stage outcomes and original
clocks. Keep active execution in the run marker. Malformed or active saved rows
belong in local record diagnostics, never failure counts or completion proof;
preserve valid history and all source/readback gates. Follow the recovery runbook
before changing any source receipt or retrying a completed write.


Separate current action capture from older contact reconstruction with app/assignment_scope.py and app/projection_gate.py. Only an existing verified original assignment before the review month, contact_only plus historical_contact_unconfirmed and first_touch_state unconfirmed, current Tracking, and no fresh assignment/reassignment/personal-action trigger may be a named independent_historical_window residual. Keep its original source gaps and first-touch state. Active/Under Review, new assignments, current unanswered asks and mixed current-plus-historical work remain blocking. Record current_gaps and historical_residuals separately; strict historical audits use require_full_historical=True. Completing a bounded current review never proves historical contact or full source coverage, advances a historical watermark, or relaxes Slack/email guards. Do not invent outreach or a human chore to remove a source unknown.
