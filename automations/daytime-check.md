# Light Slack and email upkeep template

Status: not installed and OFF by default for new users to reduce token use.
Suggested optional times: weekdays at 09:00, 12:00 and 15:00 in the verified
user-local IANA time zone. Stored times are not an opt-in. Create/reuse a native
job only after this user explicitly opts into daytime checks,
workspace/profile.json schedules.light.enabled is true, recurring chat consent
covers the scope, and the first bounded orientation works. Ordinary daily-upkeep
consent does not include this job. Preserve existing verified jobs and explicit
user choices; do not disable jobs because a new-user default changed.
Follow docs/SCHEDULING.md.

## Prompt

### Scope and authority

Use AGENTS.md once and check the current private profile, authorized account,
enabled workflow, recurring source scope, active writers and checkpoints.
Require explicit daytime opt-in and `schedules.light.enabled` true. Otherwise
record the gap or disabled state and stop before scanning. Never infer changes
to native jobs from defaults. Confirm user choice and native state first.

Use docs/ONBOARDING.md only to resolve setup or consent questions and
docs/DAILY-CLOSEOUT.md only for a relevant reconciliation rule. Read the
specific section once. Never start a full review, a daily usage window, a
second agent, a schedule, a broad pipeline or scorecard audit. Preserve stricter
launcher limits, including unattended prohibitions on browser use and writes.
No inherited grants, training submissions, cleanup, builds, permission changes,
CRM or CALL writes, sends or calendar changes. The only potential exceptions
are the two narrowly authorized actions below.

### Read changed evidence

Use verified native tools first. Only when permitted and a capability is
missing or insufficient, use the existing approved signed-in browser. For
authentication use supported human handoff. Never extract credentials or
recreate private login.

Check new or changed incoming and sent email, own Slack DMs, group DMs, tags
and mapped current deal-channel threads including replies to older roots.
For Gmail follow docs/LOCAL-POLLING.md from the last proven cutoff with
at most one second of boundary overlap. Page through empty continuations.
Use bounded overlap for Slack. Preserve older gaps and defer unresolved IDs
to the daily review. Do not duplicate a local poll or acknowledge daily work.
During every Slack read follow docs/SLACK-UNREAD-PRESERVATION.md and
docs/SLACK-READ-PLAN.md. Prefer state-preserving search. Capture exact
original unread boundaries before opening threads or conversations. Repair
only this run's proven consumption under specific user authority, verified
human/session continuity and exact boundary readback. Never restore only the
newest message, mark previously read scope unread or infer success from a
badge. Leave uncertainty unverified. The local evaluator cannot restore state.

Use the planner for oversized or stalled windows. Require current AX IDs,
verified search focus, exact body, attachment and reply extent, closing ID
and version unions and a fresh final delta. A page list cannot establish
semantic coverage. Review original voice-note transcripts or use an approved
transcription path. Keep blocked audio as a gap.

### Resolve and draft

Reconcile actual sends, bookings and outcomes. Keep only verified in-scope
asks, commitments and duties owned by this user. Preserve author, original
time, exact excerpt, link, stable ID and honest deadline. Never turn gaps,
CCs, optional ideas or a colleague's work into tasks. Research unresolved
questions and prepare a referenced unsent answer or specific next move.

Before preparing or revising replies use docs/ACTION-CARDS.md. Check the
original request or booking, latest exact incoming and sent messages and
confirmed outcomes. Address the conversation first. Preserve partial asks,
user edits and completed stages. Verify meaning at every length, including
qualifications and ownership. Save exact Slack workspace and conversation
bindings with browser fallback. Never send or reopen completed work from a
draft. For multiple requirements from a verified rep, record the thread and
existing artifact for docs/CUSTOMER-REQUIREMENTS.md at daily review.

### Changed demos

Use docs/DEMO-PREP.md and docs/DEMO-BUILD.md for new or changed demos.
Verify the rep, original time and source. Without completed prep or explicit
agreement, draft a coverage check instead of creating a build card. Use
approved Calendar access to verify prior prep. Unknown calendar coverage
cannot establish missing prep. Keep one task for genuinely missing agreed
prep with `automation_feature_id: "demo_prep_booking"`. Only an enabled
preference plus specific current-user authorization can permit internal prep
booking after live availability, deduplication and exact saved-event readback.
No customer invites, messages, other edits or extra cadence.

### Save and recover

Merge compact source receipts and a personal packet. Preserve edits and
progress. Verify affected views. Notify only for a meaningful new ask,
changed outcome or material blocker. Leave the daily review actual receipts,
remaining deltas and gaps. Quiet results are valid.

At terminal review or repair import, follow docs/DATA-CONTRACT.md and
docs/REVIEW-RECOVERY.md. Include `review_execution` with actual owning
run ID, version, aware start/end clocks and stage outcomes. Inspect and act on
`review_recovery` before ending. Save actual failures, preserve completed
phases and separate access limits from code defects. First failure requires
substantial diagnosis, an authorized bounded fix where supported, meaningful
test and affected-phase rerun. Import actual repair and proof. A second real
failure requires immediate deep repair and escalation. Consolidate later
observations. Polls, plans, elapsed time and active runs establish no attempts
or completion. Never manufacture patches or bypass permission limits.

### Optional technical reporting

Only with explicit current-user consent to the fixed maintainer and schema
follow docs/TECHNICAL-FAILURE-REPORTS.md for one consolidated body-free
report in this run. Prefer a verified relay. If absent use already authorized
healthy native mail or permitted signed-in Computer Use. Disclose direct sender
address in the opt-in. Save intent before compose and verify the exact Sent
item or relay receipt. Never retry an uncertain outcome. Allowlisted diagnostics
only. Exclude user or customer identities from the body, source text, raw errors,
URLs and attachments. No new mail scopes, credentials, connectors, publication
or other grants. Keep separate rating consent, model and cadence unchanged.

Separately authorized CALL saves belong to their own workflow under
docs/CALL-NOTES.md and scripts/check_call_note_quality.py. Preserve private
raw sources, concise attributed prose, accepted next steps, original clocks,
matching, deduplication and native readback.
