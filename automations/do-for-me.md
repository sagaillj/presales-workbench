# Workbench Do for me check

## Queue-driven launch

New requests start immediately with a verified same-workspace runner. Existing
unmarked queue entries retain the earlier 30-minute window. Run now starts all
eligible pending work. Activity shows when a task is claimed, completed or
returned to the work list with a blocker.
Without a verified runner, Run now copies the scoped prompt for the signed-in Codex
chat. It leaves the queue intact. Keep the existing authorized schedule
until the replacement runner proves it can start with the same connectors,
claim each exact task and record native outcomes. A CLI login alone is
insufficient to establish that capability.

The local runner uses the installed signed-in Codex app server over stdio and
the same approved Work connectors. The private activation receipt is bound
to this installation, runner executable and work email, with successful
deadline and Run now connector checks. No additional connector credentials
are stored. Check the signed-in identity before a batch. Run one scoped
ephemeral Codex turn using the exact queued snapshot and per-task claim
locks. Model exits without verified readback never count as completion.
The saved queue survives a server restart. Local automatic launch resumes
when the machine and Workbench server are available.


Run `python3 scripts/do_for_me.py ready` first from this installation. If its
queue is empty, exit immediately. This check does no inbox sweep, daily review
or usage accounting. Use the existing approved account and source scope.
Verify the account and capabilities on this run. Prefer the approved Slack
plugin for Slack and the approved Work connectors for other sources. Use an
authorized fallback only for a specific coverage gap.

For each ready item, choose a unique run ID and use
`python3 scripts/do_for_me.py claim --task ID --run RUN_ID`. Execute only
that task, using the snapshot and any context in the claim. Verify the latest
request and replies, and reconcile prior receipts before attempting any write.
Never reattempt a send with an uncertain outcome. Keep working on other items
if one is blocked.

Use the `parallel` plan from `ready` for this snapshot. Claim each item
before dispatch. For each wave, run independent read-only verification in
parallel, up to three lanes. Reuse verified account/workspace checks within
this run. Keep `serial` tasks ordered and `deferred` tasks queued while they
overlap a running claim. Skip full reviews and unrelated source searches.

One coordinator owns intent, external saves and settlement. When the Slack
connector is available, the coordinator can submit up to three independently
approved drafts to distinct, freshly verified DMs together and then verify
each native message in parallel, collecting each result. Same-DM/deal work,
calendar dependencies, and Computer Use actions stay ordered. No second send
into a DM with an unresolved intent. A worker can collect evidence but never
sends. Report a timeout or uncertain save exactly and never replay it.

An approved Slack draft covers one exact DM and the exact edited text in the
claim. Its saved approval covers that exact send. Honor any confirmation the
tool requires. Reverify the workspace, assigned rep, conversation and current need.
Preserve any unsent draft in that DM. For an exact verified target, record
`slack-intent --task ID --run RUN_ID --evidence FILE` through the same script
with `team` and `conversation` from native Slack readback. Send only when
the receipt grants `can_submit` and the tool permits it. Read the exact
message back and record `slack-verify` with `url`, `sender` (work email),
`message` and native ISO `sent_at`. If the target or transport is unavailable
or the message is stale, block the task. For other actions use that user's
existing concrete permissions. Ordinary queued context grants no extra writes.

After verified completion, POST to the active personal Workbench
`/api/progress?mode=personal&receipt=tasks` with `task_id`, `done: true`,
`delegation_run` and `handoff_result: {summary, url}` (proof URL when
available). Check the saved revision and every original task in the response.
Require the expected IDs, done state, verified delegation and matching result
before `finish --task ID --run RUN_ID`. Reconcile discrepancies without repeating
the action. The local receipt supplements the required native readback.
A blocked item uses `block --task ID --run RUN_ID --reason REASON`; it returns
to the work list with that explanation. A claim belongs to the owning run.
The scheduled check never requeues or replays an unresolved claim.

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
