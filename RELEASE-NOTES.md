# Workbench v0.10.0

## See what your reviews are doing

- New **Review health** tab shows actual saved Slack-review attempts, local setup
  operations, timestamps, partial outcomes, coverage uncertainty and recovery history.
- Content-free local event storage preserves real attempts, rejects changed receipt
  identities and keeps repeated status reads from inflating failure counts.
- Review runners can record phase starts, real-progress heartbeats and outcomes.
  A heartbeat overdue by 15 minutes raises attention on refresh. There is no
  independent background watchdog or new schedule.
- New offline decision-eval harness includes 18 sanitized scenarios covering
  missed/answered Slack requests, loading/wrong search views, unread preservation,
  uncertain saves, completed work, setup continuation and honest usage accounting.
  Candidate results are local and distinguish smoke checks from live reliability.
- Optional **Preview usage report** creates a local weekly aggregate snapshot.
  Download and share only if you choose. Nothing is automatically sent, and
  earlier rating or diagnostic-report consent does not enable usage sharing.
- Credit debits and billed USD stay unavailable unless actually exposed and
  attributable. Tokens, estimates and credit units are never converted into one
  another. Estimated saved hours remain separate from measured business impact.
- A clearly labeled example helps explain the monitoring design without adding
  illustrative values to your real usage or task history.

Existing tasks, edits, completions, private workspace, settings, source gaps,
permissions and schedules are preserved. No new accounts, source access or
external-action grants are bundled. See docs/OPERATIONS.md for the event and
evaluation workflow. Other installations must update before new metrics can be
observed; this release does not retroactively collect their data.
