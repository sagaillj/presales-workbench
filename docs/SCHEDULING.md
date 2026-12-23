# Keep the verified Workbench current

Templates do not create jobs. Profile flags and a web choice do not authorize
recurring source access. Use explicit current-user chat consent from
ONBOARDING.md. If it already included daily upkeep, implement that agreed scope
after the first bounded manual audit; do not ask the same question or discuss
times again. If it was one-time only, do not schedule anything.

For a new user, the default agreed upkeep is **one main review**, weekdays at
17:30 in the verified user's IANA time zone, using
`automations/daily-closeout.md`.

The [review audit](REVIEW-TIMEOUTS.md) runs locally within that attempt.
It creates no additional recurring job. [Release polling](UPGRADING.md)
is independent of source schedules and does not wake a model.

**Optional daytime communication checks are OFF by default** to reduce token
use. `schedules.light.enabled` is false. Their saved 09:00, 12:00 and 15:00 times
are inactive suggestions only. Do not create a light native job from routine
upkeep consent, saved times, a bundled template or another person's setup. Only
after the user explicitly opts into daytime checks in Settings or chat, the
saved light.enabled choice is true, and recurring consent covers those sources,
use `automations/daytime-check.md` for incremental Slack/email checks. The main
review reuses any actual light-pass receipts instead of repeating them.

Times and the optional daytime switch can be changed later in Settings. Saving
preferences does not create, update or stop native jobs. Preserve an existing
installation's explicit on/off choice and verified active legacy light jobs, even
when an older profile has no enabled field. A new-user default never authorizes
disabling an existing job. If the user explicitly turns off existing daytime
checks, reconcile that request with only the matching actual native job and
verify the native change before claiming it stopped. Keep prior receipts as
history until the requested native state is verified.

Missing/conflicting time-zone evidence is a precise setup gap, not permission
to guess from geography or the device clock. Enabled weekly QCI local preparation runs when due inside the existing approved
daily review, including a missing current-week catch-up. It needs no extra job.
A separate weekly job remains optional and needs its own explicit recurring choice.

Discover the host's real native scheduling tool first. For Codex use its
`automation_update` action, inspect current-user jobs, and reuse a suitable job
before creating one. Follow the supported task kind and execution context for
this standalone folder. Do not copy another user's IDs, project, scheduler
files or approval history. Read back actual job IDs, rules, time zone, active
status and execution context. No cron/launch-agent/browser-daemon workaround or
new global settings when the native scheduler is absent; report that limit.

Only after actual creation/readback use
`python3 workbench.py record-schedule <actual-receipt.json>`. Include schema1,
`authorization_reference`, `authorized_at`, `timezone`, verified
`timezone_evidence`, and `jobs` with kind `daily` and, only when enabled, `light`,
actual `native_id`, `provider: codex`, actual `rrule` and matching native
`readback`. See ONBOARDING.md for fields. A daily-only receipt is complete while
light checks are off; new light-job receipts are rejected in that state.
Configured identifiers alone are not verified native schedules. A verified
schedule is not proof that a successful run happened. Verify its first actual
output before describing it as dependable.

Keep source scope and write permissions explicit. Recurring read-only upkeep
cannot log CALLs, change CRM, send, book, record, buy or create demo portals
without separate concrete authorization. Jobs use the current user's tools,
identity, folder and approved scope. Preserve edits, stable IDs and completion;
keep quiet passes quiet and report material gaps honestly. The local folder,
runtime and tools must be available when the job runs. Do not promise execution
from a sleeping/unavailable computer.

On the existing hourly run, use verified exact Calendar occurrences to remove
elapsed, canceled, or declined event-only tasks from active work, preserving
their history and any independent follow-through. Refresh overdue availability
on open booking cards with a bounded batched free/busy read. Connector errors
never become available slots. A calendar refresh makes no booking or model turn.

## Quiet local polling for either edition

This is an optional alternative to native daytime jobs. Keep the native main
review. Do not add a second scheduler. New installs still default to daytime
checks off. Preserve any existing job and preference. A recorded native light
job, including one in history, prevents this switch. Never discard its receipt
to get around that check. Leave those installations on the native path.

1. Verify the current owner, edition, roster if applicable, time zone and
   source selections. Save the two daytime checkboxes in Routine checks or use
   the equivalent preference edit. This sets `schedules.light.enabled` and
   `schedules.light.local_polling`. No source can run from these choices alone.
2. Use the owner's explicit recurring authorization for this cadence and the
   selected sources. For a new local consent record add `"local_polling": true`
   and the exact `recurring_sources` list to the schedule receipt. Keep the real
   authorization time and the verified daily native job and readback only.
   Run `python3 workbench.py record-schedule RECEIPT.json` and check
   `python3 workbench.py doctor`. A daily-only grant cannot activate polling.
3. Keep the installed app open. Restart it after setup or changing identity,
   role or roster. The weekday schedule follows the verified time zone. Slack
   has five-minute slots from 09:00 through 16:55. The other local lanes have
   one slot per hour from 09:00 through 16:00, with bounded recovery. The first
   check in the hour includes Slack. No push server or extra notifications.
   No guarantee of delivery during sleep, a sign-out or an outage.
4. Check [local receipts](LOCAL-POLLING.md) at closeout. Stage only approved
   sources. For ICs, new assignment preparation uses read-only local drafts.
   For managers, the hourly roster and meeting lanes retain their own checks.
   Hex, deeper research and final verification remain in their approved workflows.
   Local polling does not authorize posting, sending, booking or editing CRM.

### CRM changes

During authorized daily reconciliation use
`python3 scripts/crm_changes.py --day YYYY-MM-DD` with the schedule-local date.
Treat returned activity IDs as leads for exact reads. Check the current owner,
association, event time, modification time and latest outcome. A scheduled
snapshot covers only its own window. If missing, partial, truncated or
unavailable, verify the affected scope through the approved source and leave
any unresolved gap visible. Always check the final delta and current membership.

The inventory reads associated calls, meetings and notes by modification time,
overlaps the last complete partition by 15 minutes and widens to at least
72 hours on the first successful scan per local day. It checks the linked deal
and retains only changed versions in the private workspace. It cannot prove
a meeting occurred, restore deleted events, or establish all CRM coverage.

## Manager hourly checks

For a verified manager with a verified roster, check
`schedule_status.light.runner`. When it is `workbench`, the running app owns
the opted-in weekday checks from 09:00 through 16:00 in the verified local time
zone. Record only the native daily job. Any current or previous native light
job ID keeps the local dispatcher off. Preserve those receipts and verify
the handoff before switching runners. A cadence edit cannot retire a native job.

When recording the schedule, include the optional `recurring_sources` array
in the assistant-only receipt to identify the exact selected sources covered
by the user's ongoing approval. For example, `["email", "slack"]` covers only
those two sources. Include `calendar` and `meeting_notes` only when approved.
An empty list authorizes no hourly sources. If omitted on a new grant,
Workbench uses selected requests dated by `authorized_at` and legacy requests
without timestamps. Supply the explicit list if the user approved a narrower
scope or the request was recorded after consent. Retain the original consent
time. A readback refresh with that same time cannot add scope.

Check `schedule_status.light.sources_pending_approval` and the schedule note
after changes. A new or reselected source needs current recurring approval.
A one-time orientation alone cannot extend an earlier grant. Use the actual
approval, source coverage and matching schedule readback to record the new
scope. The owner’s automatic capture switches also apply. For local Wispr
1:1 intake, verify the actual provider and authorized transcript access before
recording `preferences.call_capture.state` as `verified`. Provider text alone
leaves intake pending.

Turning off recurring upkeep archives the active local authorization.
A later request needs a fresh approval after that opt-out. Check native jobs
separately before reporting that any external job has stopped.

## Daily review model and usage

For a newly authorized Workbench review, set the newest visible stable GPT Sol
model that supports High reasoning. Use `python3 scripts/workbench-frontier.py`
to read the signed-in catalog with GPT-6.2 Sol High as the current fallback.
When the user has authorized future model upgrades, an already scheduled review
can reconcile only its own saved model for the next run after a newer model is
verified by the catalog. Preserve High reasoning, the exact prompt, schedule,
scope and status. Continue the review if the catalog or native update tool is
unavailable.

When creating or refreshing the agreed main daily job, include the entire Daily-review usage entry/heartbeat/terminal contract from automations/daily-closeout.md in its actual native prompt, including failure and cancellation exits. A link to an omitted prompt or profile flag is not verified wiring. Read back the actual saved prompt as well as its existing time zone, recurrence and context. Do not insert this daily-run contract into daytime checks or initial onboarding, add a separate telemetry job, or change unrelated model/permission settings.

## Do for me batch

### Verify the queue-triggered runner

If you opt in to DFY execution, run `python3 scripts/do_for_me.py verify-runner`
from this installation in its signed-in Work Codex environment. The test runs
the deadline and Run now triggers against disposable items. Each run verifies
Slack, Gmail, Calendar, Drive and HubSpot with read-only connector calls. Match
the signed-in account to the verified work email. No live queued work is used.

Restart this Workbench and verify `/api/do-for-me?mode=personal` reports
`dispatch.ready: true`. Both connector receipts and the restarted runtime
readback are required before pausing an existing scheduled check. Perform that
pause through the native automation controls for this exact installation and
only with the user's approval. Upgrades never pause or create a schedule.
If a test fails or the local runner is unavailable, keep the existing check
active and show the connector gap. Run now is available after verification.
A click marks just the chosen task for immediate launch. While offline the
request stays saved for the next verified startup or authorized scheduled check.
Activity distinguishes starting Codex, waiting for another task and reviewing
an unresolved claim. Check that outcome before retrying. Run now includes
earlier eligible requests and is unavailable while a task holds a claim.
Automatic launch requires an awake system and the running local Workbench process.


A user can enable the separate batch worker after approving its recurring
execution. Ask for that choice on first use of the batch; also accept an explicit
request in chat. Use the actual Codex Automations action in the current
installation and reuse a matching job. Schedule the prompt in
`automations/do-for-me.md` on weekdays at 9:30, 11:30, 13:30, 15:30 and
17:30 in the verified local time zone. The rule is
`FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;BYHOUR=9,11,13,15,17;BYMINUTE=30`.
Verify native status and the installation folder used by the job.

Save an evidence JSON file with `native_id`, `rrule`, `timezone`, and
`authorization_reference` from that readback and run
`python3 scripts/do_for_me.py record-schedule --evidence FILE`.
The batch panel shows the next verified scheduled job while the local runner is being tested. Finished items clear
individually. Failed items return to Customer work or Internal work with the
reason. A draft send requires its exact recipient and current text to be
approved with the button. The worker uses that approval for the exact send and
honors the tool's required confirmations. It prefers the verified Slack plugin
and other approved connectors. Independent checks can run in parallel under
one coordinator, with same-target work and browser actions kept in order.
Existing daily and daytime schedules retain their cadence.
