# Daily-review time limits and trace

Use this policy in the existing scheduled or manually initiated daily review.
Start the trace with the same stable daily run ID after the existing writer
check. Use the original clock for a resumed attempt. The daily-start and
daily-finish operations record both the usage window and this trace when
available. For manual recovery with an existing trace, use its saved ID and
start with `python3 scripts/review_context.py --run RUN_ID`. This read-only
private index summarizes the original deadline and per-lane ticket counts.
Issues include open, blocked, timed-out and unsuccessful reads even when
a later ticket succeeded. The most recent three matching receipt paths are
drawn from up to 32 recent envelopes. Missing paths do not imply missing work.
Use `python3 app/review_budget.py status --run RUN_ID` for the detailed trace
where needed. Check actual authorization, writer, source window, prior cursor
and native evidence before continuing. Never infer source coverage, advance a
cursor or retry an uncertain action from the index.

For one safe retry of an incomplete read, repeat `open` with the same lane,
read type and exact scope plus `--retry-of ORIGINAL_TICKET`. Use the ticket
returned by this new admission for `finish`. A different successful page cannot
resolve the prior gap. Never replay a send or a write under a read ticket.
An interrupted run keeps all observed timings and source receipts.

- Aim for **10 minutes**. By that point check the critical lanes, commit verified
  local progress, and drop optional expansion. Search connector deltas in
  parallel where independent. Batch pages, reuse verified state, and keep Slack
  and Gmail final deltas in the critical path.
- Allow at most **5 minutes per read** and **15 minutes per lane**, including
  retries. The budget returns the earlier read, lane, or review cutoff.
  Ordinary intake stops admitting reads at minute 27 to leave three minutes
  for narrowly scoped final Slack/Gmail checks and local closeout. By **30
  minutes**, admit no additional reads in this run. Record unverified lanes as
  partial with their exact unfinished range, and keep their previous cursor.
- Report a tool timeout as an unsuccessful read, even if the provider later
  responds. A coordinator may stop waiting without being able to cancel the
  provider request. The native chat or a suspended computer can outlast the
  cutoff. On return, honor the original deadline, save the local partial
  receipt, and finish the run. Do not restart its timer to finish old work.
- Timebox read-only calls and local read helpers. Keep existing save intents
  and readback protection for external writes. Never race a write against a
  timeout or resend an uncertain write. Save unknown write state and resolve
  through the existing readback path. Do not start discretionary writes late in
  the review. Preserve unread boundaries and all source coverage gates.

## Read wrapper

Use the current approved connector. Start every potentially blocking search,
page or source read using an independent call like the following inside the
same `functions.exec` that awaits that tool. Pass the reviewed source IDs or
query only to the connector, never to the trace. The timeout callback starts
before waiting for the read. Use `Promise.allSettled` for independent lanes.
Do not pass writes, reactions or final submits to this wrapper.

```js
async function boundedRead(run, lane, route, kind, read) {
  if (!/^[a-zA-Z0-9_-]{1,80}$/.test(run)
      || !/^(slack|gmail|calendar|drive|hubspot|wispr|hex|assignments|calls|final-slack|final-gmail|closeout)$/.test(lane)
      || !/^(connector|local|computer|reused)$/.test(route)
      || !/^(search|page|read|reconcile)$/.test(kind)) throw Error("Invalid review trace arguments");
  const cli = async args => {
    const result = await tools.exec_command({cmd: "python3 app/review_budget.py " + args + " --run " + run});
    if (result.exit_code !== 0) throw Error("Review trace command failed");
    return JSON.parse(result.output);
  };
  const permit = await cli(`open --lane ${lane} --route ${route} --kind ${kind}`);
  if (!permit.admitted) return {state: "timed_out", reason: permit.reason};
  const millis = Math.max(0, Math.min(permit.timeout_ms, permit.deadline_epoch * 1000 - Date.now()));
  let timer;
  let outcome = {state: "timed_out"};
  try {
    if (millis > 0) {
      const alarm = new Promise(resolve => { timer = setTimeout(() => resolve({state: "timed_out"}), millis); });
      const reading = Promise.resolve().then(read).then(
        value => value?.isError ? {state: "blocked"} : {state: "completed", value},
        () => ({state: "failed"})
      );
      outcome = await Promise.race([alarm, reading]);
    }
  } finally {
    clearTimeout(timer);
    const stamped = await cli(`finish --ticket ${permit.ticket} --state ${outcome.state}`);
    if (stamped.state === "timed_out") outcome = {state: "timed_out"};
  }
  return outcome;
}
```

For read-only local subprocesses, also apply a real subprocess timeout
using the returned limit. Persist verified coverage outside this trace as usual.
Successful connector responses alone do not prove page or lane coverage.

## Inspecting a slow review

Run the trace status command for source lane, route, timestamps, elapsed time and result. A recorded
start without a finish can identify which read was in progress when a review
stopped. Time between read intervals belongs to coordination, local work, or the
host until other evidence identifies it. Trace data stays local and includes no
message bodies, queries, record IDs, credentials, or connector error strings.
A timeout does not erase failed receipts, processed tasks or saved drafts.
