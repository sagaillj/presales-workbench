# Workbench Do for me check

For the queue-triggered runner, follow the per-installation connector checks in
`docs/SCHEDULING.md`. Keep this check active until its replacement is verified
for this user and installation. Never pause it based on a version upgrade.

Run `python3 scripts/do_for_me.py ready` first from this installation. If its
queue is empty, exit immediately. This check does no inbox sweep, daily review
or usage accounting. Use the existing approved account and source scope.

For each ready item, choose a unique run ID and use
`python3 scripts/do_for_me.py claim --task ID --run RUN_ID`. Execute only
that task, using the snapshot and any context in the claim. Verify the latest
request and replies, and reconcile prior receipts before attempting any write.
Never reattempt a send with an uncertain outcome. Keep working on other items
if one is blocked.

An approved Slack draft covers one exact DM and the exact edited text in the
claim. Reverify the workspace, assigned rep, conversation and current need.
Preserve any unsent draft in that DM. For an exact verified target, record
`slack-intent --task ID --run RUN_ID --evidence FILE` through the same script
with `team` and `conversation` from native Slack readback. Send only when
the receipt grants `can_submit` and the tool permits it. Read the exact
message back and record `slack-verify` with `url`, `sender` (work email),
`message` and native ISO `sent_at`. If the target or transport is unavailable
or the message is stale, block the task. For other actions use that user's
existing concrete permissions. Ordinary queued context grants no extra writes.

After verified completion, POST to the active personal Workbench
`/api/progress?mode=personal` with `task_id`, `done: true`,
`delegation_run` and `handoff_result: {summary, url}` (proof URL when
available). Check the saved result, then use `finish --task ID --run RUN_ID`.
A blocked item uses `block --task ID --run RUN_ID --reason REASON`; it returns
to the work list with that explanation. A claim belongs to the owning run.
The scheduled check never requeues or replays an unresolved claim.
