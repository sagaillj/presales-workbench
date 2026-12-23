# Daily closeout

On both editions follow [Private review inputs](PRIVATE-BRIEF.md) within this
run. Save only changed evidence under existing grants and feature switches.
Reuse the verified Calendar read, [QCI ledger](QCI.md) and current
[deal assignments](DEAL-DOSSIERS.md). Keep private drafts out of tasks and
shared coaching. Do not add agent turns or replay unchanged conversations.

For opted-in local CRM checks, use `python3 scripts/crm_changes.py --day YYYY-MM-DD` with the verified local date and [CRM changes](SCHEDULING.md#crm-changes). Check changed IDs first. Preserve the final delta, membership checks and all gaps.

The **Run daily review** button in the Workbench footer starts the current
review on demand through the signed-in Codex runner, using the existing
checkpoints and the user's selected sources and permissions. Run immediately
with the normal daily receipt and closeout. If `daily-start` finds another
review active, exit before source work and let that review finish. Browser-only
and interactive approval gaps remain visible. Scheduled upkeep stays on its
existing cadence.

Use [Daily-review time limits and trace](REVIEW-TIMEOUTS.md) for the current daily run, including terminal partial closeout.

Follow ONBOARDING.md for the first bounded orientation. Run this recurring workflow only after the current user explicitly approved its read-only scope and upkeep; a profile flag alone is not authorization. Reuse the light-check receipts and checkpoints instead of repeating unchanged source reads. Run only when the relevant workflow is enabled in workspace/profile.json and its required sources are approved. Report skipped or inaccessible sources without silently expanding scope.
For actual daily-review execution, begin the current-clock daily-start / real-progress daily-heartbeat / finally-style daily-finish contract in CODEX-USAGE.md, preserving one stable actual run ID. Initial onboarding and setup audits do not register daily windows. Record the real terminal state on all exit paths, then usage-send once under the effective accepted terms. A usage-source gap does not stop the approved business review.

Read the private profile and existing workspace first. Use the current user’s identity, ownership, territory, timezone and permissions. Use [local polling](LOCAL-POLLING.md) for pending IDs, exact daily readback and the Gmail cutoff. Continue Gmail from the last proven cutoff with at most a one-second boundary guard. Use bounded overlap and a fresh final delta for Slack and CRM. See [scheduling](SCHEDULING.md) for CRM polling. Do not re-read all historical transcripts when unchanged evidence and checkpoints are reliable.

For every Slack read, follow SLACK-UNREAD-PRESERVATION.md alongside SLACK-READ-PLAN.md. Prefer verified state-preserving search. Opening a conversation or thread requires the original unread-boundary snapshot; restoring this run’s own proven consumption requires this user’s applicable authorization, uninterrupted ownership and exact original-boundary readback. Do not restore after a newer or uncertain human read. app/slack_unread_state.py evaluates saved evidence only; no transport or automatic restore is supplied. Keep unread preservation separate from source coverage and task completion.

Review available completed meetings/recordings, current owned deals, newly sent and received communications, replies on pending promises, new assignments and upcoming meetings. Invitations and RSVP do not establish attendance. A failed source is a gap, not an empty successful search. Record per-source query/window, pages or extent and successful cutoff; never advance a complete audit watermark across a gap.

Use [internal answer research](INTERNAL-ANSWER-RESEARCH.md) for rep questions
that need internal product or process knowledge. Use the
[worksheet workflow](CUSTOMER-REQUIREMENTS.md) for verified formal RFPs,
bundles of six or more distinct questions, and exchanges of ten or more
substantive emails on one deal issue. Check the current fast-intake
ledger and saved intents before any new-deal action, and reconcile pending
readbacks before repeating a write.

For deal calls follow CALL-HYGIENE.md. Identify unanswered customer questions and owned promises independently from demo-build tasks. Check the latest replies so a resolved question does not become a fresh task. Do the available research first: use current primary sources, preserve product limits, prepare a referenced response and name the actual recipients. Keep internal-only material out of customer-ready wording.

For new assignments, confirm the current owner, stage, amount, SE owner and next known meeting using the CRM. Assignment and a status flag alone are not substantive engagement. Read the exact latest incoming and sent conversation before choosing whether the useful remaining action is an introduction, direct acknowledgment or substantive answer. Follow ACTION-CARDS.md: acknowledge the actual booking/request and communicate a verified completed outcome first; add only useful unresolved prep questions. Preserve completed assignment and distinct unsent reply stages; avoid duplicate first touches after verified contact. Routing rules must come from the new user’s team policy.

Keep only concrete user-owned actions in External work or Internal work. Each needs a stable ID, why, source/date, owner, real deadline or unknown, remaining action and done condition. Attach the prepared draft/resources. Waiting on others, speculative ideas and source gaps stay in Insights. Verify upcoming meetings before claiming a demo is booked. Use DEMO-PREP.md for internal alignment and DEMO-BUILD.md to capture source-backed demo_requests for build/flow/tab cards.

Immediately after each new or changed business-call transcript and matched CALL, review source-backed product feedback, including minor usability friction, workarounds and migration/account workflow seams. Record the transcript fingerprint, reviewed extent and each candidate’s disposition, or the specific reason no feedback was found. Submit externally only with the user’s applicable authorization and completion standard; distinguish a completed Submit from a prepared payload or genuinely unknown action, and prevent duplicate submissions. Otherwise prepare the proposal locally. Do not impose a submission quota. Review SE status, Tech Win and leadership-readable notes against current evidence and the user’s verified team definitions. Do not change sales stage, ownership, amount or credit as a side effect.

Reconcile completed work before suggesting more. Preserve user edits, original added dates, accepted prep and saved completion. Copying a draft or checking a box is not proof it was sent, that a presentation happened, or that the customer accepted the technical scope. New follow-through on a completed action gets a new phase ID.

Publish a small source-backed import packet and a short closeout: useful work prepared, verified calls/changes, next workday priorities, internal commitments and material coverage gaps. Use DATA-CONTRACT.md. Capture new feedback for Friday without performing another daily call-scoring exercise. Keep reruns incremental; no useful change should not produce duplicate tasks or a new journal chore.

Prefer the current user’s approved native Work Codex connectors for Slack, Gmail, Google Calendar, Drive/Docs/Sheets and HubSpot CRM. Verify the signed-in account, workspace or portal, and the specific read capability before using results. Check approved Breeze/Gong and Hex access for their specific evidence, and use the user’s verified local Wispr capture when applicable. Use authorized Computer Use only for a specific unresolved source gap. Organization approval still requires the user’s own connection and record access. Missing access stays visible.

## Action presentation

For a new or changed sales handoff with several customer requirements or product questions, follow CUSTOMER-REQUIREMENTS.md. Consolidate and research it in the same approved review, and leave one Customer Work card with the worksheet and an unsent reply.

Follow ACTION-CARDS.md. Lead with the exact ask and recommended answer; keep supporting context optional.

For notes-review tasks, supply the actual material as `review_notes: {title, why, sections: [{title, text}], as_of, presentation, limit}` in the task or its decision brief. The focused card opens Notes for review directly below the title; compact cards collapse it. Avoid repeating the title as a reason or adding an instruction to review above the notes. Keep supporting meeting details and completion scope in More context, and retain the notes' actual source date.

Deal replies include the verified direct CRM record URL exactly once in each response length, copied message and Gmail draft. Supply the current task's active deal links in the import packet. Remove tracking parameters while preserving the verified portal and record; do not guess missing links or add unrelated deals for the same recipient. Preserve user-saved wording and completed work.

Before long housekeeping, run `python3 scripts/check_updates.py`. Automatic updates default ON. Follow its workflow_action in this same run: stop only this verified Workbench, run `python3 scripts/check_updates.py --install-staged`, restart and read back version plus progress. No per-version confirmation is needed while enabled. Follow docs/UPGRADING.md for verification, local journal replay, conflict diagnostics and preserved explicit preferences. Never create a normal update approval task. No new schedule or source/external-action authority. If current, do nothing.

Dashboard refresh: keep source-backed monthly revenue/call snapshots, calendar booking allocations and current workload/capacity evidence. Forecast current-month pipeline only from verified matching deals and current quote options, clearly label AI timing assumptions, and keep potential deal MRR separate from earned personal credit. Preserve unavailable prices/currencies/history instead of filling zeros. Personal calendar availability follows the user's actual holidays and own PTO/OOO, not coworkers' leave or assumed public-holiday closures. Scheduled time is not attendance; allocate overlaps once. Record optional historical time-saving assumptions separately from progress, only if the user requests an estimate.

## Cost and value metrics

With the user's local automation-usage scope approved, configure private workspace/personal/automation-cost-scope.json with only the IDs of their Workbench operating workflows. Exclude release/product-building jobs. Run `python3 scripts/refresh_costs.py` during this existing workflow's metrics refresh. Read run/model/token metadata, not chat bodies. Initial scheduled turns count; later manual chat turns do not. No recorded usage remains a coverage gap, not zero cost. Model-token estimates use the source-dated published rate card and must remain separate from billed automation-only cost. Never use account-wide usage for automation ROI. Exact ROI needs verified cost and matching benefit scope; gross labor value uses the person's clearly labeled hourly assumption or approved local compensation basis.

Keep iMRR/call as official credited revenue divided by same-period completed customer-facing CALL counts. Missing/zero-call months stay unavailable; use the ratio of totals across selected months and disclose credit lag.

Demo-prep coverage: follow DEMO-PREP.md and DEMO-BUILD.md. Match the rep,
the actual occurrence and the latest conversation. Without prep agreement,
draft a coverage check-in with the future meeting time. Only agreement or
completed rep prep justifies a build card. If a prep sync was agreed but no
time was chosen, retain the applicable booking task. Automatic internal prep
booking is off by default and remains subject to the exact user's grant,
verified availability, deduplication and saved event readback.

# User settings and additional sources

Read `workspace/profile.json` preferences, including `automatic_features`, before
each existing review. Honor off switches, current modules and approved source
scope. Routine preparation, call-logging and private-channel preferences default on; other external actions remain off. An enabled preference is
not approval, a connector installation or a native schedule. If the user requests
other sources, such as Asana or Fellow, check actual capability and agree the read
scope before adding them. Capture app/workflow edits with
`python3 workbench.py capture-changes`; keep the private Markdown journal out of
shared material.



## Quiet deals still receive changed-evidence review

During the existing approved review, include the user’s current assigned/covered
open deals even when they have no recent SE CALL or active Workbench card. Reuse
the same CRM roster, approved rep/customer email threads, channel replies and
Calendar delta; do not add a schedule or duplicate source reads. Compare the
latest substantive state with the prior source-backed position. Inspect changed
rep/customer conversations for a renewed technical ask, changed evaluation
requirement, blocker removed/introduced, accepted validation or changed next
meeting. Save the exact author, time, excerpt, link, source fingerprint and affected
deal in private evidence, including unchanged/no-action dispositions where checked.
Missing access stays an explicit gap; silence never proves no current work.

Only a specific new SE duty creates or reopens a sourced task. Commercial updates
and context can stay background. Prepare a concise deal-note proposal when new
substantive evidence changes the technical position or remaining path to close;
apply only the current user’s actual write authority and exact readback. Do not
write a fresh note solely to update a date, describe Workbench housekeeping or
claim engagement. Never auto-complete, reject or reactivate support because two
weeks passed or another team uses that rule. Keep any desired long-term support
policy personal and explicit. Existing accepted tasks, user edits and completion
history survive the review.


For oversized, partial or stalled Slack UI reviews, use docs/SLACK-READ-PLAN.md and the local scripts/slack_read_plan.py helper. It plans saved UI evidence only: current AX IDs/verified Query focus, readable bodies and replies, stable closing ID/version unions and an independent fresh delta are all required. Preserve completed work and old gaps; a plan never grants access or proves full coverage.


Optional body-free technical reporting: follow docs/TECHNICAL-FAILURE-REPORTS.md. Generic default OFF and no relay configured. A transparent explicit Settings opt-in naming the fixed maintainer and exact diagnostic content records the narrow reporting consent; do not ask again for that same scope. Record actual failure receipts, diagnose/test/rerun substantially on the first failure, escalate to deep repair on the second, preserve completed phases, and send at most one eligible batch during the existing review through the verified fixed relay. Unknown outcomes block retries. This grants no source access, arbitrary logs, customer messages, CRM writes, new cadence or public publication. Product-rating consent remains separate.


At each actual terminal review/repair import, include the `review_execution` metadata envelope from docs/DATA-CONTRACT.md with the real owning run ID, version, aware start/end clocks and structured stage outcomes. The importer automatically ingests these receipts and returns `review_recovery`; inspect and act on that result before ending this existing run. Execute the supported diagnostic/fix/test/affected-phase rerun under existing authority, then save/import the actual repair receipt and verified proof. An imported suggestion is not execution, and no terminal receipt may be inferred from a status poll, elapsed clock or an active run. State/Settings polls only drain saved pending receipts and never send or execute repairs.

For daily reviews, record verified outcomes in the local Daily recap with `review.workflow: "daily"` and `review.recap` as documented in DATA-CONTRACT.md. Include calls logged, product roadblocks submitted, and DFY work completed when supported by saved evidence.

Save verified new to-do IDs and their before-and-after proof in `review.tasks_added`.
Save the exact source limits in `review.coverage_limits` so the run log can put
them before the stage history.

For local review health and actual phase receipts follow [OPERATIONS.md](OPERATIONS.md). Starts, real-progress heartbeats and terminal outcomes supplement existing source/recovery guards. Setup actions record local content-free runtime outcomes automatically. Usage exports require a separate explicit user sharing decision and create no background reporting.


## Enabled feature execution

At entry and before closeout follow docs/FEATURE-EXECUTION.md. Read effective
preferences.automatic_features.features live and run feature-status. Complete
currently authorized enabled CALL saves and private-channel work with exact native
verification; report missing source/write authority explicitly. Prepare the due
weekly QCI packet/Coaching update within this existing daily review, including a
missing current-week catch-up. Save feature-record receipts for actual outcomes
(including no matches/not due/blocked), never just a checkbox. Preserve completed
work and custom settings. No new cadence or messages.

## Recheck older tasks

Run `python3 scripts/task_recheck.py due` during the existing closeout. Because it uses the original creation or recorded addition clock, an unchanged card becomes due after 24 hours and again 24 hours after a verified recheck. Reuse current evidence from the delta where it covers the exact task, then read only the remaining task's current CRM assignment or latest conversation. Retain the stable task ID and original dates. Refresh the saved recommendation and source-bound wording through the normal import when the ask remains relevant. A reply that says the rep will reach out when ready is a waiting item. If a rep confirms no help is needed or the deal was reassigned, record the decisive source and retire the task.

Save verified outcomes with `python3 scripts/task_recheck.py record <local-evidence.json>`. This takes a JSON array of objects with `task_id`, `decision` (`current`, `obsolete` or `source_unavailable`), `checked_at` (an ISO timestamp with timezone), `source` and `reason`. A source gap leaves the task due. Never retire work from absence alone. On rerun, start at each source's verified checkpoint and keep unresolved ranges open.

### Internal introductions

When a manager conversation contains a specific accepted request to book an
introduction, use the approved calendar and Slack sources to identify the
colleague and verify their internal work address. Create the card with
`python3 scripts/do_for_me.py capture-intro --evidence FILE`. The private JSON
contains `name`, `email`, `identity_source` and `source` with the exact `id`,
`speaker`, `quote`, zoned `at` and optional secure `url` and `meeting_label`.
Supply current `availability` only when the verified organizer and attendee
have bounded calendar coverage. It contains `organizer`, `attendee`, `start`,
`end`, `checked_at`, both participant busy arrays (`organizer_busy` and
`attendee_busy`) and optional `organizer_events`. Every busy interval has an
exact zoned `start` and `end`. Organizer events also have a title. Record a
specific `availability_blocker` when the source cannot establish availability.

For a source-backed Slack draft, supply `outreach` with `email`, `workspace`,
`verified_by` and `body`. For the manual Slack shortcut, include a verified
`slack_profile` containing that same workspace as `team_id` and the exact
`member_id`. Keep optional native calendar crops in the local
`workspace/personal/intro-calendar-crops/` directory. Its `index.json` binds
the recipient email and exact offered ISO start to a local JPEG filename and
the native frame geometry (`width`, `height`, `start_x`, `start_y`,
`slot_height` and `divider`). Keep neighboring meeting details private.
Preparation creates a local card only. A booking needs the user's selection,
the installed runner and its approved sources.

Reuse a prior semantic decision only when verified current source, thread, ownership and outcome evidence and the review-rule version still match. Keep changed or missing evidence in review. Resolve current outcomes by observation time, preserve prior receipts, and require current confirmation before retrying an unknown write. A cached decision never proves source coverage.

For a verified manager who authorized the leadership source reads, refresh the
locally scoped next-day 1:1 and team continuity evidence under
[Leadership](MANAGER-REVIEW.md). Reuse previously verified
notes and decisions when their sources have not changed.

Verified local progress must remain reviewable when sources are partial. Use the supported partial import/refresh, retain exact coverage and guard failures, and preserve full-closeout/checkpoint requirements. Never hand-edit generated projections or label a partial import complete.

For a verified Manager Edition with approved read scope, prepare due weekly portfolio or next-day 1:1 evidence in [Manager review](MANAGER-REVIEW.md). Reuse the existing nightly run and current roster. Start the parallel HubSpot and Hex intake there while other due sources are checked.


## Original administrative handoffs

A source-backed original assignment can require monitoring only. Keep that scope
separate from historical contact: do not invent a sent introduction, conversation,
engagement credit or a completed task to reconcile it. Preserve the unknown contact
record and original clocks, record the monitoring owner and a concrete reactivation
trigger, and capture any later specific ask as its own duty. Silence, stale notes,
a missing CALL or a boolean preference cannot establish this exception.

For an existing historical contact-only row that remains Tracking, the coordinator
may verify `assignment_scope_verification` as `administrative_monitoring_only`
from the original native NOTE handoff. Use the installation's `assignment_scope.py`
validator before treating that assignment obligation as handled. Require the exact
matched-deal association, complete native NOTE receipt, record ID, owner, original
clock, exact quote and URL, local source path and SHA256, coordinator review time,
`source_kind: original_assignment_handoff`, `applies_to_historical_assignment_only: true`
and the reactivation trigger. The receipt contains `query` (native objectType and
association filters) and `response` (complete results and total). Keep the raw native
read linked privately. The validator fails closed on missing, edited, unscoped or
mismatched proof. It never establishes contact or relaxes communication/source
coverage gates, permits a CRM write, or handles a new/Active/Under Review assignment.
Do not add this scope to positive-contact or engagement states.

See [Contributor profiles](CONTRIBUTOR-PROFILES.md) for the runnable plan and import, history merge, and weekly coverage.

For a contributor’s own verified deals, use the existing weekly or pre-1:1
review to capture only a specific manager action that could remove a blocker.
Keep a source-backed draft in their own Workbench until they choose to raise
it. Reuse the existing task identity and suppress settled or duplicate asks.
The manager’s independent check still follows the same evidence and scope
rules. See [Contributor and manager evidence](CONTRIBUTOR-PROFILES.md#manager-and-contributor-evidence).


Separate current action capture from older contact reconstruction with app/assignment_scope.py and app/projection_gate.py. Only an existing verified original assignment before the review month, contact_only plus historical_contact_unconfirmed and first_touch_state unconfirmed, current Tracking, and no fresh assignment/reassignment/personal-action trigger may be a named independent_historical_window residual. Keep its original source gaps and first-touch state. Active/Under Review, new assignments, current unanswered asks and mixed current-plus-historical work remain blocking. Record current_gaps and historical_residuals separately; strict historical audits use require_full_historical=True. Completing a bounded current review never proves historical contact or full source coverage, advances a historical watermark, or relaxes Slack/email guards. Do not invent outreach or a human chore to remove a source unknown.

A footer must distinguish verified terminal execution with retained source limits from an unfinished partial review. Use completion wording only from matching saved terminal receipts, retain the source limits in Records & sources, and preserve failed/unfinished labels.

Hourly comparison receipts: reconcile a stale ready/pending occurrence against the saved call-audit source result using the exact meeting, source fingerprint and Calendar occurrence. A reasoned matching exclusion clears that stale flag without logging a CALL. Changed evidence, missing reasons and unmatched occurrences remain pending. Use `scripts/workbench-hourly-week.py`; counts and source coverage remain separate.
### Individual-contributor Slack intake

Use `python3 app/slack_daily_scan.py --run RUN_ID --email EMAIL --start FROM --end TO --scope SCOPE.json --output reports/RUN/slack-native.json`
with the cutoff and verified current `channels` and unresolved `roots` as
`[channel_id, message_ts]` pairs. Run one bounded Slack pass near closeout while
other independent sources finish. Save that pass as the final delta receipt.
If its cutoff becomes stale before publication, read only the newly arrived tail.
Use the last verified cutoff for each scope. Look for new messages and replies
to older threads within the delta. Retrieve older context when it helps explain
a current message or a saved open request. If no cutoff is available, prioritize
the most recent 24 to 72 hours and record the actual range covered.

Use the existing signed-in Slack Computer Use fallback if the connector is
unavailable or leaves an active channel gap. Use search-only reads where
possible and preserve unread boundaries. Consult older history where relevant
and available. A zero-result search or an older visibility limit belongs in
the run's source notes. Record a current channel gap only when the channel is
verified active and its bounded contents remain unread. Skip a channel
confirmed missing, superseded, or archived before the window. A connector
error alone cannot establish that disposition.

Reserve failure alerts for a required source that remains inaccessible after
available approved fallbacks. Keep historical gaps at their own cutoffs,
independent of current delta coverage. Use the indexed shards, bounded thread
evidence and exact per-channel receipts in the existing decision, final-delta
and save guards. Current volume and historical coverage are separate.

Resume incomplete pages with the original output path, scope, and bounds.

Use the [local signal pilot](SIGNAL-PILOT.md) only as directed by the main daily template. Leave mandatory closeout and its deadlines intact.

When a confirmed held call remains unlogged, or other explicitly required work
is unfinished, save the exact owning stage in the run with
`required_work_unfinished: true`, scoped evidence, the reason, and the next
action. Surface it as required work unfinished. A scheduled call without
attendance or held-call evidence stays in verification. Missing optional Slack
history remains a source note.

## Profile and pipeline visuals

Follow [Profile and pipeline setup](PROFILE-VISUALS.md) during this approved workflow. Verify rendered headshots, assigned deals and logos, and current Hex coverage. Retry only missing or changed evidence within current scope.
