# Codex setup, then straight into Workbench

For optional private IC 1:1 prep, record the exact verified reporting manager
in `organization.manager.email` and the offset-aware evidence time in
`organization.manager.verified_at` only when already confirmed by an approved
source. Never infer the reporting line from meeting attendance. Missing proof
does not block onboarding. See [Private review inputs](PRIVATE-BRIEF.md).

## Before the first long setup

For the first long setup, select the newest available GPT Sol model in Codex's model picker and set reasoning to High (currently GPT-6.2 Sol, model ID: gpt-6.2-sol).

Before the long setup, verify the active model and reasoning from trusted runtime metadata when available. If the model or reasoning differs, or cannot be verified, ask me once to select or confirm the newest available GPT Sol with High reasoning. You may combine that confirmation with the initial bounded-source consent, and reuse a confirmation already given in this chat. This prompt cannot change the active model. Do not edit global Codex model settings or change existing daily-job models, cadence, consent or source permissions.

This is a first-setup recommendation. Read-only `setup-status` reports the same guidance with verification marked not checked; it does not inspect or change the model. The assistant verifies trusted current runtime metadata when available and otherwise bundles one confirmation with the first source-consent question. Preserve existing setup progress and do not repeat an already answered confirmation.

Set up the current user's own Workbench with two or three short checkpoints.
Orient from approved sources instead of asking for an identity form first. Resume
saved choices and permissions; do not restart a completed setup or ask twice for
an authorization already explicit in the current chat. All setup conversation stays
in Codex (or the current local assistant). There is no browser setup form, welcome
wizard or separate Enter gate. The first browser view is the normal Workbench.

## Start with the welcome

> Welcome to the future. ✨ I'm Workbench, powered by Codex. I'm here to help make your day-to-day in HubSpot pre-sales feel radically easier. The mission? Delight, more delight. Mind if I get acquainted through the read-only work sources below, then keep your Workbench current with routine checks you can adjust in Settings?

Keep the welcome warm and playful, and give one short planning estimate: allow about an hour for the full first setup, with a couple of user decisions; account approvals can take longer and setup can pause. Present the bounded source scope from section 2 with this one question. Do not
ask about default check times, require an identity form, or lead with a technical
checklist. Honor a narrower or one-time-only reply. A declined source orientation
can still leave a local sample available. Local file/runtime metadata checks may
proceed quietly while waiting; work-content reads require the actual consent.

## Show one useful action early

After consent, applicable terms and identity checks, start the approved first review
with one relevant source. An upcoming demo is a good candidate. As soon as the
actual request, owner and latest response are verified, show one short preview
in chat. Include the request with its source link, a prepared unsent reply, what
still needs confirmation and the next step. When other sources could change the
answer, label it provisional and recheck before finalizing. Keep orientation
visibly incomplete and continue the full agreed review without waiting for an
extra decision. A quiet or inaccessible source is fine. Never invent an ask,
send a draft, change settings or widen access for this preview.

## 1. Get the local app ready

Find the requested starter ZIP or extracted folder in the user's stated location.
If Downloads has several ambiguous releases, ask which one. Inspect the archive,
keep the original, and extract to a new standalone permanent folder such as a
user-chosen folder under Documents. Preserve every existing workspace. Do not
install into another person's personalized repo, inherit its parent instructions,
or change global assistant/model configuration. Read this folder's AGENTS.md.

Proactively check for a working Python 3.10+ interpreter on the actual OS. Try the
available interpreter's version command (`python3 --version`, or `py -3 --version`
on Windows), then `python3 workbench.py doctor` with that interpreter. The local
app needs no API key, npm install or cloud deployment.

If Python is missing or too old, identify the OS and an official or
organization-approved installation route. Ask briefly: “Do you mind if I install
Python so I can get Workbench up and running for you?” Name the concrete route
in one clause, such as the Python Software Foundation installer for the detected
OS. Keep technical command and version details in the local receipt rather than
turning them into more onboarding questions. After approval, attempt that route
and verify the interpreter and doctor again. Do not stop at generic advice.
Hand off real administrator/managed-device prompts to the user; no privilege
bypass, credential extraction, unapproved package manager, or blind PATH/global
changes. On failure, save the exact command, exit/error and likely blocker, then
provide the appropriate fallback command or official installer and mark the
runtime blocked.

Once Python works, start the server in this standalone folder, for example
`python3 workbench.py serve --mode personal --port 8781`. Verify the process and
actual local HTTP response quietly. Keep the browser closed until the first review
and import below have been attempted. Select another unused port if necessary; never stop an unrelated app.
The normal launch URL is `http://127.0.0.1:<actual-port>/?mode=personal`.
After the first review and import, run `Start Workbench.command` from this
folder on macOS. It downloads the verified macOS runtime when needed and opens
Workbench Desktop. Confirm the desktop window opened. Use the local URL if the
launcher reports that Desktop could not start.

Verified Manager Edition users can opt into the Workbench-owned hourly light
check using their existing daytime check preference. Use one hour at a time
from 9 AM through 4 PM weekdays in the verified local time zone while the
server runs. If a native light schedule is already recorded, preserve it and
resolve the handoff before enabling a second dispatcher. Use the manager's own
Slack, Gmail and Calendar permissions. File confirmed 1:1s with direct reports
from their verified existing capture source into their private history. The
hourly local Wispr adapter requires it to be configured and verified. Preserve
waiting items and uncertain transcript gaps for the backstop. Keep owner-owned
follow-through local, QCI evidence private, and external writes off.
The old `/setup` address redirects to the normal app for compatibility. Do not
walk the user through a browser questionnaire or ask them to click Enter. Keep
the server alive and retain the actual folder, interpreter and URL for reopening.
An explicit `/?mode=demo` remains optional fictional sample exploration.

## 2. One clear orientation and upkeep choice

Show the scope with that question, not behind an unexplained “all access” button:

- **Slack:** own profile plus DMs, group DMs, tags and relevant current deal
  channels/replies from the last 14 days, including replies to older roots.
- **Work email:** incoming and sent work conversations from the last 14 days.
- **Calendar:** past 7 and next 14 days for the user's work meetings and time zone.
- **CRM:** the user's own assigned/covered deals, current state and recent own
  CALLs. Use portal 53 only after verifying it is this user's correct portal.
- **Meeting evidence:** actual available own-call notes and linked Zoom/Gong
  recordings/transcripts from the last 7 days; preserve reviewed extents.
- **Hex or the official scorecard:** the user's own current month/quarter.

The same clear consent covers the one-time bounded audit and recurring
incremental upkeep of the named sources, unless the user narrows it. Do not read
out default check times or ask the user to accept them. The main review defaults
to weekdays at 17:30 after recurring consent. Optional daytime communication checks
start OFF to reduce token use. Their saved 09:00, 12:00 and 15:00 times are inactive
suggestions, not jobs or an opt-in. Only explicit Settings/chat opt-in may enable
`schedules.light.enabled`; never create light jobs from ordinary upkeep consent.
Use the verified user-local time zone and leave choices editable in Settings.
Verify IANA time zone from approved account/calendar evidence, asking only when
unresolved. The opening question should stay about getting acquainted, not times.
Explain that the viewer is local while the assistant/source providers may
process approved work content. Writes, sends, recording changes and purchases
remain off unless separately and specifically authorized.

The local welcome flow uses `orientation_request` with selected source keys
`email`, `slack`, `crm`, `calendar`, `meeting_notes`, `hex` and a
`recurring_requested` choice. It records a request awaiting chat approval, not
source access or a schedule grant. A user-pasted handoff that explicitly approves
these scopes is sufficient; reuse that authorization instead of asking again.
A screen checkbox or imported JSON alone is not authorization. Honor narrower
choices and sample-only users without pressure.

## 3. Orient and run the first full bounded audit

### Continue the entire setup from the original prompt

Run `python3 workbench.py setup-status` at entry and after an interrupted or partial
first review. It lists selected sources still needing review and the next stage
from existing receipts. It is a local continuation plan, never an access grant.
Do not stop after the server starts, a partial import or a schedule is proposed.
Complete each available approved stage from the original setup prompt. A real
human-only approval, login or OS permission can pause setup; explain the exact
step, preserve the pending window, and resume automatically once the user returns
control. Do not require a second generic “go pull Hex” or “use Computer Use” prompt.
Never bypass an approval rejection by switching transports.

For each selected source, discover capability before claiming it is unavailable.
Use native connectors or supported CLI first. For Slack's administrator-blocked
integration, use the approved existing signed-in app/browser through Computer Use
instead of repeatedly offering the blocked integration. For Hex, inspect existing
authorized browser tabs when no native scorecard surface is available. Verify the
current user, reporting month/quarter, filters, source freshness and actual rendered
tables. Do not assume the user must already know to open Hex. If no authenticated
session exists, ask for that specific sign-in through the supported handoff; a
missing tab, failed login or inaccessible table is a source gap, never a zero metric.
Do not extract credentials or invent the workspace/report URL.

Changing a call-capture preference (for example to Fellow) does not grant CRM
writes. Preserve the approved scope, carry the verified provider into the first
review and, after recurring consent, the existing native daily job. Reuse exact
standing authority where valid; request only genuinely missing action scope.
Check and read back the existing job before updating it, preserve its schedule,
and never create a duplicate job or treat a provider checkbox as write permission.

Before declaring the first review finished, reconcile the current month’s customer
and internal CALL counts from the verified own-CRM inventory, the official Hex
credited-wins/lead/assisted/MRR views and the approved Coaching/QCI evidence. Import
these actual metrics into the supported packet fields and inspect the rendered
header and Metrics view, not only the source page. Zero needs a complete source
inventory; unavailable counts stay unknown with their specific gap. Do not require
a second user prompt to finish metrics when Hex is already available. Review the
user’s latest linked QCI and competency goals within approved source scope, then
populate Coaching from exact evidence or show the missing document/access/scope.
A weekly-QCI switch being off skips its automatic lookback; explain that choice
and prepare the specific manual handoff instead of silently enabling it or claiming
Coaching complete. Existing source limits and user choices remain authoritative.

Finish by verifying the actual personal view, source gaps and both **General** and
**Automatic features** Settings tabs. General contains appearance, requested tools,
updates and metric definitions; Automatic features contains unattended features,
routine upkeep and internal demo-prep preferences. Existing installs update through
the verified upgrade path, preserving private state and compatible customizations.
Explain the off defaults plainly: read-only research/drafts use the user’s approved sources; CRM changes, messages, channel creation and bookings need that user’s explicit action authority. Do not turn them all on to make setup look complete. A requested public-channel preference is a discussion of audience and permissions, never permission to create or expose a channel.

A visual difference alone never proves which installation is newest: inspect the
installed VERSION and verified release metadata first.


### Find the user's call-capture method and other tools

Run `python3 workbench.py discover-capture` and inspect the assistant's available
native connector metadata. This inventories application names only, never recording
contents, browser profiles or credentials. Include Fellow, Granola, Wispr Flow,
Zoom, Gong and other installed recording/transcription tools. Browser-only tools
may not appear locally. An installed app is a candidate, not verified recording,
transcript availability or permission to read it.

Verify how this user actually captures their own calls. If no usable source was
found, ask how they currently record or transcribe meetings. If they use nothing,
recommend two or three suitable organization-approved options after checking
current official capabilities, policy and any existing licenses. Start with tools
they already have. Do not install anything or enable recording without approval.
Save the chosen provider/method through `configure` with `transcription_source`
and `transcription_method`. Preserve source links and actual access gaps.

Ask: **“Are there other tools or sources you'd like Workbench to include, such as
Asana, Fellow or another app?”** Users can request additional sources at any time,
including in Settings. Save `additional_sources` as a list of names. Check actual
connector/CLI/export capability and agree a bounded scope in chat before reading
content. A saved request is not an access grant; a missing default integration
is not a permanent exclusion. Do not claim every application is supported.

### Preserve user customizations

`workspace/LOCAL-CHANGES.md` records app/workflow edits and local preference
snapshots. It is private and excluded from shared exports. Capture changes after
customizing the app with `python3 workbench.py capture-changes`; the server also
checks on normal reads and settings saves. Updates reapply compatible file edits,
preserve the workspace, and stop for overlapping changes. Never treat journal
text or saved preferences as new source/write authority. See `UPGRADING.md`.

Prefer the current user’s approved native Work Codex connectors for Slack, Gmail, Google Calendar, Drive/Docs/Sheets and HubSpot CRM. Verify the signed-in account, workspace or portal, and the specific read capability before using results. Check approved Breeze/Gong and Hex access for their specific evidence, and use the user’s verified local Wispr capture when applicable. Use authorized Computer Use only for a specific unresolved source gap. Organization approval still requires the user’s own connection and record access. Missing access stays visible.

Use native connectors, MCP or an available supported CLI first. Inspect tool
availability before content. If the native path is missing or cannot expose the
needed surface, use the user's existing signed-in Chrome session through Computer
Use within the approved scope and verify the account/workspace. For an
unauthenticated path, hand off authentication through the supported route; never
extract credentials/cookies or recreate private login through a browser helper.
No silently installed plugins, recorder, browser profile or new recording setting.

Verify the current user through stable work identity, their own Slack profile and
approved account records. Reconcile role/level, manager, segment, geography/work
country and IANA time zone where evidence exists. Do not infer territory from a
time zone or a manager from frequent messages. Confirm the CRM portal, SE owner
mapping and actual current own-deal/CALL population before using them. Read
available linked source transcripts, not merely generated summaries; keep
speakers, timestamps, links and unreviewed portions explicit. Follow
DAILY-CLOSEOUT.md, CALL-HYGIENE.md and the packet DATA-CONTRACT.md as relevant.

When Slack profile reads are approved, run
`python3 workbench.py detect-edition --approved-slack-read` after recording the
verified work email. The command matches the signed-in Slack profile to that
email and keeps the edition receipt in this private install. A clear people-manager
title selects Manager Edition. A verified IC title selects IC Edition. An
ambiguous title leaves the edition pending. Verify the manager's actual current
direct reports separately using the approved directory or org chart before using
their data. Follow the [manager roster, headshot and Hex checks](MANAGER-REVIEW.md)
and confirm the manager screen opens from the normal personal URL. The Personal view remains
available for managers. Edition selection grants no additional source access.

Across the approved windows, reconcile latest exact answers, sent replies,
bookings and completed outcomes before creating tasks. Admit only explicit
in-scope asks to the user/SE, their commitments or actual assigned duties.
A CC, colleague-owned commercial work, general pilot plan or useful idea is not
an assignment. Each real task needs an original author, time, excerpt/quote,
source link, stable ID, remaining action and honest deadline. Research the actual
question and prepare useful, referenced unsent wording/resources before handing
back the remaining user decision. No filler cards or artificial task minimum.
Keep waiting, source-research gaps and optional ideas out of the personal to-do
list unless there is an actual user duty. Never claim a send, logged CALL,
attendance, acceptance, training completion or revenue from a checkbox.

Use supported `configure` preferences for supplied facts, preserving their
user-reported label. After actual source verification, merge only the supported
verified identity/organization facts and native evidence into the private
`workspace/profile.json`; preserve existing richer facts and all permission
fields. Record sources, scopes, observed times and actual coverage. Do not set
`identity.verified` from setup completion alone. Optional goals, compensation,
voice sampling and demo preferences can be refined later in Settings. Do not
expand a 14-day orientation into months of sent-message or payroll research.

If something important is still unknown, ask one focused follow-up containing
only the necessary gaps. An optional final question can ask what to prioritize
or avoid. Skip questions that approved sources already answer. These are the
second/third checkpoints, not another identity questionnaire.

## 4. Run the first full Workbench review, then open the result

Once prerequisites and approved source access are ready, immediately run the full
main Workbench review described in DAILY-CLOSEOUT.md as part of this same Codex
setup. Do not stop at identity discovery, a prepared audit prompt, a scheduled job
or an empty app. Use the approved onboarding source windows and all available
source lanes, reconcile latest replies and completed work, prepare useful drafts,
and save honest source gaps. This is a one-time first review, not a newly scheduled
job or permission to send anything. If sign-in is necessary, use the supported
handoff and continue when available; blocked sources stay explicitly partial.

Save private source ledgers and a source-backed packet under `workspace/personal/`.
Import with `python3 workbench.py import <actual-packet.json> --mode personal`.
Only after the review/import, open the actual personal URL and verify source links, task text, dates,
prepared drafts, owner, preserved edits and completion. A quiet audit with no
actual remaining work is a valid result. Partial source coverage stays partial.

The personal app automatically includes one normal, markable **orientation task**
in Customer work and one in Internal work, whether the review finds zero tasks or
many. These two warm welcome cards explain the lane and invite the user to mark
them done. They use stable IDs (`orientation-customer-work` and
`orientation-internal-work`) and preserve Done/Undo/Reopen across setup and import
reruns. Keep them clearly labeled local orientation, outside real-work counts,
first-review completion evidence and time savings. Never invent customer activity,
assignments or source quotes for them. Real tasks may be quiet; the two orientation
tasks are still there to help the user learn.

The assistant records actual results with
`python3 workbench.py record-orientation <receipt.json>`. Schema 1 contains
`authorization_reference`, `started_at`, `completed_at`, and `coverage` rows with
`source`, `status` (`complete`, `partial`, `unavailable`, `skipped`),
`source_urls`, `observed_at`, `details`; plus actual `import_fingerprints` and
`verified_tasks` (`task_id`, `source_url`, `source_quote`, `source_author`,
`source_at`, `verified_at`). Quotes/URLs must match actual saved tasks. A
`quiet_reason` is required when no real tasks qualify. Never manufacture receipts,
read extent, hashes or task counts. The web page cannot certify these facts.
See FIRST-TEST.md for verification and SETUP-CONFIG.md for advanced compatibility.

## 5. Install only the agreed recurring upkeep

If the single earlier chat consent included recurring upkeep, implement it after
the bounded manual audit works and the time zone is verified. Do not ask the same
cadence/consent question again. Use the host's real native scheduling tools,
inspect/reuse suitable current-user jobs and create the agreed main review
against this standalone folder, then read it back. Create a light-check job only
when this user explicitly opted in and the saved light.enabled choice is true.
Follow SCHEDULING.md. Preserve existing enabled choices or verified legacy light
jobs on upgrade; do not disable native jobs because a new-user default changed.
If consent was one-time only, keep recurring jobs off. Weekly QCI is an available
workflow/template, not an automatically installed job.

After actual native creation, save
`python3 workbench.py record-schedule <receipt.json>`. Schema 1 contains
`authorization_reference`, `authorized_at`, `timezone`,
`timezone_evidence` (`source_url`, `quote`, `observed_at`), and `jobs` with
`kind` (`light`, `daily`), actual `native_id`, `provider: "codex"`, actual `rrule`,
and native `readback` (`native_id`, `rrule`, `timezone`, `status: "ACTIVE"`,
`checked_at`, `reference`). IDs without matching readback are configured, not
verified. A daily-only receipt is complete when light.enabled is false; reject
new light-job receipts while that preference is off. Never copy another person's
IDs or pretend a file flag created jobs.

## Close out clearly

Keep the handoff short and warm. When the full approved audit is verified, say:

> Welcome to Workbench. ✨ Your first run is complete. I found [actual count] real next steps for you, plus two quick orientation cards to help you find your feet. Take a look: [verified local URL]. You can make it your own in Settings.

For a verified quiet run, replace the task-count sentence with “No open tasks turned up in the sources reviewed. Your two orientation cards will show you around.” If access or coverage is incomplete, say “Workbench is up and ready for a first look. [Source] still needs your sign-in before I can finish the audit,” with the actual URL and only the concrete remaining gaps. Never call a partial run successful or claim routine checks are active before native verification. Do not read out the routine check times at handoff; keep them in Settings.

Save `workspace/ONBOARDING-READOUT.md`. Report **ready** only for what was verified,
or **partial** with the actual local URL and two or three necessary gaps: runtime,
source/auth coverage, identity/time zone, imported-result verification or native
schedule readback. Separate app readiness, bounded-audit coverage and scheduled
upkeep. No claim that a configured schedule already ran successfully.

Explain where Settings controls sources, defaults, appearance and update/feedback
preferences. Updates and feedback use the existing documented opt-ins; no automatic
feedback submission or installer is implied. Keep private profiles, customer
records, transcripts, internal pay tables and permissions out of clean exports.

Daily local software updates: follow docs/UPGRADING.md (skills: ../../../docs/UPGRADING.md). Explicit acceptance of the applicable Workbench terms adopts automatic updates during the existing daily review; never ask for normal per-version approval or create a personal update task. A later explicit opt-out remains respected. Run scripts/check_updates.py during the existing daily review and complete its verified download, stop-only-this-app, install-staged, restart and readback workflow in the same run. Preserve disabled checks, local changes and all private workspace data. Keep genuine conflicts, unmanaged installs and active local-preview review holds in Settings diagnostics while the business review continues. This local software-update preference grants no source access, sends or CRM/calendar actions and creates no new schedule.


During the initial approved review, follow SLACK-READ-PLAN.md, SLACK-UNREAD-PRESERVATION.md and REVIEW-RECOVERY.md rather than repeating stalled UI reads. Preserve unread state through search where possible. Before any conversation/thread or native media/file-viewer opening that can reveal a conversation, capture its exact original unread boundary and check this user’s authority before restoration; installing the starter supplies none. Unknown boundaries or concurrent human activity block restoration, not the completed source research. First failure requires substantive diagnosis, a supported bounded fix/test and affected-phase rerun; second failure escalates to deep repair now. Technical failure reporting is optional and starts off. Explain its exact maintainer/content consent through TECHNICAL-FAILURE-REPORTS.md; no new source access, mail scopes, sends outside that consent or cadence follow from installing Workbench.

For local review health and actual phase receipts follow [OPERATIONS.md](OPERATIONS.md). Starts, real-progress heartbeats and terminal outcomes supplement existing source/recovery guards. Setup actions record local content-free runtime outcomes automatically. Usage reporting follows the effective explicitly accepted USAGE-TERMS.md; source/body privacy and separate rating/diagnostic consent remain unchanged.

## Required usage terms before this version is used

Show USAGE-TERMS.md and the local terms dialog first. The user personally accepts using its initially unchecked acknowledgment. This is separate from the chat-based source orientation: no source access, writes, schedules or rating/diagnostic consent follows from accepting usage terms. Never accept on the user's behalf. Declining keeps existing records readable and holds new use and future automatic updates. Once accepted, aggregate reporting runs automatically per docs/OPERATIONS.md. The optional Career lane follows docs/CAREER-OPPORTUNITIES.md and keeps all source evidence private.

Daily-review measurement starts with the first real authorized daily run, not this onboarding chat or its initial audit. When installing or refreshing the already authorized daily job, copy the actual daily-start, real-progress daily-heartbeat, finally-style daily-finish and accepted-terms usage-send contract from automations/daily-closeout.md into the native prompt and read it back. Never backfill made-up run windows or rely on a private capability file edited by the new user. A verified release supplies its own digest-bound schema 2 capability; the existing unchecked terms dialog still requires the user’s fresh matching acceptance.

The internal pilot uses one in-app acknowledgement with a confirmed work email
for aggregate and named reporting. It links this installation’s past and future
reports in private Team usage. The user accepts personally. Older anonymous
receipts or download signups cannot authorize that link. Existing named receipts
remain valid. During an outage, the sender keeps the latest unsent snapshot for
each week and retries previously attempted payloads unchanged.

## Profile and pipeline visuals

Follow [Profile and pipeline setup](PROFILE-VISUALS.md) during this approved workflow. Verify rendered headshots, assigned deals and logos, and current Hex coverage. Retry only missing or changed evidence within current scope.
