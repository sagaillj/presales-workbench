# Workbench Do for me check

## Execution

Use this section once per batch. Use **Internal introduction tasks** only for
a claim with `approval.type: calendar_invite`. Refer to **Queue-driven launch**
for setup and runner behavior.

- **Unattended local runner** — run only its exact `ready --only=…` command once.
  Use its coordinator run ID for every task and step. Never widen the snapshot,
  invent missing arguments or use Computer Use. Stop if launch details are missing.
- **Interactive or scheduled check without a launcher** — run
  `python3 scripts/do_for_me.py ready` once in this installation. Choose a unique
  run ID per claimed task and retain it through settlement.

A request to draft or prepare ends with an unsent draft. Only carry out a send or
booking when that exact action is authorized. Never infer it from context.

Exit on an empty queue. Skip stale rows. No inbox sweep, daily review or usage
accounting. Verify the approved account and capabilities this run. Reuse verified
account/workspace checks within the batch. Stay in approved source scope. Prefer
the Slack plugin and native Work connectors. Only use an authorized fallback
for a specific gap where permitted.

Follow the `parallel` plan. Keep `serial` work ordered and overlapping `deferred`
work queued. Before dispatch or acting on any content or approval, claim each
eligible task with `python3 scripts/do_for_me.py claim --task ID --run RUN_ID`.
Execute only that claim using its snapshot and context. Verify latest requests,
replies, permissions and prior receipts before any write. Skip unrelated searches.
Continue independent tasks around blockers.

For a claimed demo build, follow docs/DEMO-BUILD.md. Check the exact deal,
current agenda, existing DDG jobs and this user's generation permissions.
Reuse suitable work. Record intent before a single authorized submission and
verify the native result. Return any missing scope or unsupported visual
checks on the task. Never send a message or book a meeting from a build.

Per wave, verify read-only evidence in up to three parallel lanes. Workers never
send. One coordinator owns intent, saves and settlement. With the Slack connector,
submit up to three independently approved drafts to distinct freshly verified DMs
together and verify each native message in parallel. Collect each outcome.
Same-DM/deal work, calendar dependencies and permitted Computer Use stay ordered.
No second send into a DM with unresolved intent. Report timeouts and uncertain
outcomes exactly. Never replay them.

For Slack outreach the saved approval covers only the exact DM and edited claim
text. Honor tool confirmations. Recheck workspace, rep, conversation and current
need. Preserve unsent drafts. Through the same script record
`slack-intent --task ID --run RUN_ID --evidence FILE` with native `team` and
`conversation`. Send only with `can_submit` and tool permission. Read back the
exact message and record `slack-verify` with `url`, `sender` (work email),
`message` and native ISO `sent_at`. Block stale messages or unavailable targets
or transports. Other writes require this user's concrete permissions. Queued
context grants none.

After verified completion POST to the active personal Workbench
`/api/progress?mode=personal&receipt=tasks` with `task_id`, `done: true`,
`delegation_run` and `handoff_result: {summary, url}` (proof URL when available).
Check saved revision and every original task's ID, done state, verified delegation
and matching result. Reconcile discrepancies without repeating the action.
Local receipts supplement required native readback.

Only the owning run may settle a claim. After verification use
`finish --task ID --run RUN_ID --receipt`. For blockers use
`block --task ID --run RUN_ID --reason REASON --receipt` to return the item with
its exact gap. Check task ID, run, finish time, status (`complete` or `blocked`)
and reason. Never requeue or replay an unresolved claim in a scheduled check.

## Internal introduction tasks

An introduction claim can contain one exact calendar invitation and optionally
one exact Slack draft. Recheck both participants' availability and any existing
booking before acting. Verify the signed-in work identity and the exact Slack
recipient against the claim. When a Slack draft is attached, record
`slack-intent` and `slack-verify` first. Use an evidence JSON with the native
`sender_email`, `recipient_email`, `workspace`, `body`, `sent_at`, and DM
message `url` for that readback. Preserve an existing draft and avoid any repeat
where the result is uncertain.

Record `calendar-intent --task ID --run RUN_ID` before using the approved
calendar connection. Act only when the receipt grants `can_submit` and the
tool permits it. Then record `calendar-verify --task ID --run RUN_ID --evidence FILE`
with the native `event_id`, `url`, `organizer`, `attendees`, `title`, `note`,
`start`, and `end`. The selected time, title, organizer and single attendee
must match. Block the task with the exact gap if the approved time fills up or
either action cannot be verified. Use the ordinary completion path afterwards.

## Queue-driven launch

A click saves just the selected task for immediate launch, even while offline.
The verified local runner starts it as soon as it is available and free.
Keep unrelated older entries on their existing 30-minute window. Only an
explicit Run now request promotes the full eligible queue. Never retry a
previous claim with an unknown outcome. Check Activity for the prior result.
Activity shows claims, completions and returns with blockers. Run now and
Build this for me require a verified local runner. Ordinary queued tasks can
still be picked up by an authorized scheduled check.

Keep the authorized schedule until the replacement proves launch with the same
approved Work connectors, exact claims and native outcomes. CLI login alone
is insufficient. Bind private activation to installation, executable, work
email and successful deadline and Run now connector checks. Store no extra
credentials.

Verify signed-in identity before each batch. Use the installed Codex app server
over stdio for one ephemeral turn with exact queued snapshot and per-task locks.
Model exit never replaces verified readback. The queue survives restart and
automatic launch resumes when machine and Workbench server are available.
