# Adaptive reads and offline review checks

The following controls apply inside already authorized jobs. No new jobs,
source access, retries, model choices or reporting fields are required.

## How the reader limit works

Independent manager pipeline and preparation readers use at most three
clients per batch. Individual contributor assignment prep uses at most two.
Calendar and communications can run concurrently on two independent clients.
Gmail and Slack update the same communications journal in sequence.
A worker never shares its response stream with another worker.

The app measures connector latency around actual reads. Each provider has
its own recent history for the account and, for Slack and HubSpot, workspace
or portal. Only after pressure does the app save a local record under
`workspace/personal/adaptive-reads/`. The filename is a digest. Contents
are numeric timing, capacity and counters. These records are advisory and
cannot confirm source coverage or change permissions.

- A read taking at least three seconds removes one slot down to one.
- A timeout, connection interruption or structured rate limit pauses new
  reads for that provider. The delay increases on repeated failures and
  includes jitter. Explicit retry hints take precedence up to one day.
  The app does not infer rate limits from email, Slack or deal text.
- After a pause the provider gets one reader. Four fast, successful reads
  beyond profile checks restore one slot. Pressure expires after 30 minutes
  of inactivity beyond the last observation or cooldown.
- A new worker starts only within its budget and allowed scope. In-flight
  work keeps its original deadline. The budget limits each batch. It is
  not a global quota across teammates or unrelated tools.
- Only the existing scheduler owns retries. Respect later retry times and
  resume durable pending work in an eligible window. A deferred read leaves
  partial coverage. Reconcile uncertain model or write outcomes before any
  new action. Healthy providers can still contribute verified results.

Hourly and intake receipts include elapsed seconds. Hourly receipts also
indicate whether the Calendar lane ran concurrently and any communication
retry floor. See [local reconciliation](LOCAL-POLLING.md) for recovery.

## One-command offline quality check

Run this after changing model, effort, prompt routing or scheduler behavior.

```sh
python3 -B scripts/review_quality.py
```

The command runs synthetic IC, manager, cross-role and recovery tests.
It calls no model, contacts no provider and does not write a user's
evaluation history. Missing or skipped test groups fail the gate.
This is a quick check. Keep the full test suite and release evaluation.

To compare two independently saved outputs for the same
[offline decision suite](OPERATIONS.md#offline-assistant-decision-evals), run

```sh
python3 -B scripts/review_quality.py --baseline BASELINE.json --shadow SHADOW.json
```

Use the standard `{"cases":[...]}` decision format. Each file may alternatively
contain a `candidate` holding that exact object, a versioned `model`, an
`effort` label and `usage` with the recorded `inputTokens`, `cachedInputTokens`
and `outputTokens` for that decision set. Input includes the cached portion.
Use only matched tasks and comparable measurements. The files and labels
are operator supplied. Never include system credentials or live source data.

The same grader as `workbench_ops.py eval` checks each decision and emits
digests and failed case IDs. Missing or incorrect decisions fail the command.
It reports the difference in Standard token estimates only when both
candidates pass, tests pass and both usage records have supported rates and
usable counters. Unknown costs remain null. Check the
[rate source](https://help.openai.com/en/articles/20001415-chatgpt-rate-card-enterprise-token-based-pricing)
before budgeting. These estimates exclude tool, cache-write and subscription
charges. A fixture pass cannot establish production parity or automatically
switch models. Preserve verified evidence and the current default until the
replacement meets the quality gates on representative work.
