# Manager review

Use the current verified manager's Workbench and current direct-report roster.
Reuse the existing evening review, connector approvals, budgets and unread
preservation. Read only authorized HubSpot, Slack and recording sources.
Compare actual decisions and commitments across sources. Capture only the
few changes that need the manager. Keep this evidence in the manager's local
workspace. It does not submit CRM changes, send messages, or grant access.

For the manager's own work follow [Private review inputs](PRIVATE-BRIEF.md)
and [QCI](QCI.md) during the existing review. Reuse changed personal Calendar
and [deal evidence](DEAL-DOSSIERS.md) for coverage. Treat direct-report evidence
as separate from the manager's own contributions. Never ingest another
person's private 1:1 brief, QCI ledger or self-review draft.

## Verify team headshots and metrics

Use the approved directory or org chart to identify each current direct report.
Record the report's exact work email and Slack user ID when verified. Read the
photo from that same Slack profile. Store its direct Slack CDN URL in that
report's local roster row as `avatar_url`. Reuse a previously verified matching
email and Slack ID from the private directory. When the connector does not
return a photo, an approved existing signed-in Slack profile is the fallback.
A missing or unreachable photo uses initials. Leave that source gap visible.
Never interpolate a photo URL or copy a photo from a name-only match.

Reopen the manager's normal Workbench URL and check Manager Edition, the actual
direct reports and their displayed pictures. Confirm the manager's current Hex
scorecard and capacity in Metrics. Keep any unmatched or inaccessible Hex rows
visible as gaps and preserve the last verified date for retained figures.

## Worked Closed Won revenue

Each teammate's Metrics view starts a bounded background read using the signed-in
manager's approved HubSpot connection. The report must be in the current verified
roster. Workbench verifies the exact owner and keeps complete monthly snapshots.
Only Closed Won deals with attributed PreSales work enter the count. Revenue
uses HubSpot net MRR in USD. An incomplete or failed read leaves the last
verified figures available. The worked-wins list links directly to HubSpot.

During the existing team review use approved Hex history and detailed deal rows
to cross-check attribution and reporting month. Check the upstream refresh time
separately from the observation clock. Refresh stale data when permitted and
retain the exact gap for differences after 48 hours. Keep the HubSpot revenue
basis when Hex catches up. Historical months without a saved CRM inventory can
use the existing Hex snapshots.

## Parallel team intake

Run this in the manager's own verified Workbench during the existing evening review.
Build the approved Calendar receipt from the contributor profile runbook, then run
`python3 workbench.py manager-profile-plan CALENDAR_RECEIPT.json`.
The result gives the due reports and a single Hex group. Keep both lanes in flight:

- Start `python3 workbench.py manager-profile-plan CALENDAR_RECEIPT.json --read-team-pipeline`
  as a background command. It uses up to three independent HubSpot connector
  sessions for disjoint groups of due reports. Each session verifies the signed-in
  manager and portal, resolves the verified roster identities, then pages a
  narrow open Active/Tracking inventory. It saves complete per-report snapshots
  using the existing profile format, with no model turns for the inventory.
  Reuse those snapshots to compare material changes against the prior review.
- If the plan marks the Hex group approved, give one read-only worker the
  authorized team scorecard and capacity read for the group, while HubSpot runs.
  Check the signed-in account and exact roster matches, and reuse the last
  verified export when its source revision is current. Return one team snapshot
  for the coordinator to verify and save in `workspace/leadership/hex.json`.
  When workers are unavailable, do one team read in the current run. If Hex is
  unavailable, record the gap and retain previously verified figures with their
  original observation date. Never substitute sample data for a live snapshot.

The ordinary scoped team delta targets two minutes, including reconciliation.
The HubSpot intake stops requesting pages after 85 seconds. Keep completed
per-report results and report any partial or unavailable reports by lane.
Initial baselines and recording backfills can take longer. An empty verified
deal inventory is valid. A capped search or incomplete owner match is partial.
Compare exact deal stage or owner changes and verify the actual live request
before creating any manager intervention. Leave the existing intervention
and weekly completion receipts to the coordinator. Record wall time, coverage
gaps and actual usage where available in the normal run log.

### Local preview validation

A nine-report preview verified the full open Active/Tracking inventory through
three parallel HubSpot batches in 8.1 seconds. The direct connector recovered
coverage while the first app-server attempt was blocked by the test shell's
sandbox. A permitted read-only native retry returned the same deal IDs.

Hex exposed a scorecard row for each report and omitted the manager from the
SE-only capacity table. The team read took about 76 seconds. The full preview
verification took 3 minutes 24 seconds, including recovery and readback.
That leaves the two-minute end-to-end target unverified. The source workers
made no additional model turns. Total provider cost was unavailable. The
preview used the operator's verified access. Manager-owned interventions
and coaching coverage still require an authorized manager session.

## Deal interventions

During the scheduled weekly contributor review or on the evening before a verified 1:1, pull the latest changed open deals assigned
to the verified direct reports. Join exact HubSpot IDs and SE owner identities
with authorized related threads and requests addressed to this manager. Use
incremental checkpoints with the existing final delta. Verify newest exact
responses, alternate owners, handoffs, customer decisions and current stages.
A stale deal, a manager mention, a routine next step, or a proposed draft alone
does not qualify.

Capture a pending intervention only when the named manager owns an actionable
decision, coverage change, escalation, alignment, resource ask or approval,
the exact request reached them, and the latest sources verify it is still open.
State what changed and what the SE needs in plain language. Link the specific
request, change, and current deal. Use the manager's exact known review time
when available. Fresh observation of unchanged evidence keeps the ask current
without claiming a new change. Keep terminal receipts for resolved, withdrawn,
reassigned, superseded or closed cases so an earlier result cannot revive them.

Save the scoped manager packet as `workspace/leadership/manager-review.json`
with `owner_email`, `verified: true`, and aware `observed_at`. Preserve unrelated
sections and write atomically. Use:
- `interventions.checked_at` and `interventions.coverage` of `verified`,
  `partial` or `unavailable`. Missing thread or deal coverage means partial.
- `interventions.items` rows with string `portal_id`, `deal_id`, `deal_name`,
  `deal_url`, roster `member`, exact `target_email`, `action_kind` from
  `coverage`, `escalation`, `approval`, `alignment`, or `resources`,
  `action`, `change`, `checked_at`, `request_at`, `changed_at`, `request_url`,
  `change_url`, and `status`. A pending row includes `verified: true`,
  `deal_open: true`, `request_delivered: true`, and `current_owner_verified: true`.
  Set `action_expired: true` if a missed time makes it unactionable. Optional
  fields are `manager_last_review_at` and `due_at`. All clocks use aware ISO
  timestamps. New terminal rows retain the original identity, target and
  request fields and latest confirmed readback timestamp.
- The manager's local **Mark reviewed** action saves the exact decision and
  change version separately. It never approves or resolves the deal. A manager
  can only record review in their own local verified workspace.

Keep each intervention tied to the exact manager request. A Slack channel or
a bare HubSpot deal link cannot establish who asked for a decision. Preserve
the original request link when recording a handoff or resolution. A closed
deal ends all open asks for that portal and deal. A handoff on another thread
does not cancel an unrelated obligation. Include the verified SE owner ID as
`se_owner_id` when available to compare with the roster.

The packet, intervention check and current action confirmation must each be
within seven days. The original request can be older. Keep an overdue ask
when the manager can still act on it. An invalid due date leaves the date
unknown and coverage partial. A partial batch can still show independently
verified decisions. Conflicting versions at the same check time leave a gap
on that deal. A later check of unchanged evidence keeps the review mark.
Changes to the request, supporting change or deadline reopen review even
when entered against an older date.

## Coaching call highlights

Use the currently authorized evening review. On the day before each verified
1:1, review the prior seven days of calls for that report. A Monday portfolio
review provides the weekly pipeline check for reports without a next-day
1:1. A completed weekly pipeline check can be reused at 1:1 prep. It does not
substitute for the call evidence lane. Use
`python3 workbench.py manager-profile-plan CALENDAR_RECEIPT.json` to get
the due checks. Save completed lanes in the contributor profile receipts.
No additional schedule is required. Treat older fourteen-day batches as
historical records with their original source and dates.

For each direct report, identify the complete source-bounded inventory of
customer-facing calls in the prior seven days. Verify actual SE participation.
Reconcile CRM CALLs and available Gong, Zoom, approved Wispr or other recording
sources. Use linked transcript excerpts and actual timestamps. Where there is
no recording or transcript, retain the call in the inventory with that gap.
Avoid rescanning unchanged, already-verified transcripts. Record a disposition
for every discovered call. Review a tight excerpt where the speaker and action
are clear and validate the surrounding context. Tie examples to a known coaching
goal where available. Save up to three sourced moments per person across the strongest calls.
Consider strong examples, attributable customer praise, and growth opportunities when the evidence supports them. Leave the slot empty if the evidence
is thin. Mark an exact timestamp in each example and link the matching
recording location or the verified transcript passage. Do not rank people
or infer performance from missing recordings.

Add `coaching_reviews` to the same packet. Preserve other packet sections.
Each batch includes `start`, exclusive `end`, and `published_from` (the scheduled 1:1 local date, equal to
`end`), aware `checked_at`, `coverage`, and `people` keyed by roster ID.
Each person includes `inventory_complete`, `expected_count` from the source
inventory and `calls`. Each call has `call_id`, `member`, `occurred_at`,
`call_url`, `customer_call: true`, optional `duration_seconds`, and one
`disposition` of `reviewed`, `no_highlight`, `missing_recording`,
`blocked`, or `pending`. Save a matching `highlights` row with `call_id`,
`kind: "strong_example"` or `"growth_opportunity"`, `title`, `point`, optional
`goal`, `verified: true` and `moments`. Each moment uses the same `call_id`,
`offset_seconds`, a native `source_url`, concise `summary` and
`speaker_verified: true`. A generated time guess does not qualify.

Keep the highlight about that call alone. Set `scope` to `call` or omit it for
existing receipts. Give the concrete behavior, buyer response and, where
useful, one specific follow-up. A single call cannot establish a repeated
coaching pattern or a performance judgment. Use the separately corroborated
team pattern review for those recurring observations.

Only use moments that occurred by the review time. Retain verified
participation as `participation_verified` when available. Match any supplied
member ID on the highlight and moment to the roster entry. Confirm that native
Gong call IDs agree when both links identify the recording. Repeated offsets
on one call count once. If the same moment has opposing labels, omit that
moment and preserve other verified examples. Conflicting call inventory entries
leave coverage partial without hiding unrelated calls.

Private manager notes and call evidence remain in the manager's workspace.
A delegated preview requires explicit `visibility: "shared"` on each
intervention or on the coaching batch, person, call, highlight and moment.
The UI reports incomplete access separately from a verified empty result.

For the running record, weekly work ownership, and source packet, see
[Contributor profiles](CONTRIBUTOR-PROFILES.md).

The optional [team patterns pilot](TEAM-PATTERNS.md) uses only current authorized evidence in the existing daily review. Follow the [pilot controls](SIGNAL-PILOT.md) first.

## Profile and pipeline visuals

Follow [Profile and pipeline setup](PROFILE-VISUALS.md) during this approved workflow. Verify rendered headshots, assigned deals and logos, and current Hex coverage. Retry only missing or changed evidence within current scope.
