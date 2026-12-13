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

For each safe retry of an incomplete read (two at most), repeat `open` with the same lane,
read type and exact scope plus `--retry-of LAST_FAILED_TICKET`. Use the ticket
returned by this new admission for `finish`. A different successful page cannot
resolve the prior gap. Never replay a send or a write under a read ticket.
An interrupted run keeps all observed timings and source receipts.

- Aim for **10 minutes**. By that point check the critical lanes, commit verified
  local progress, and drop optional expansion. Search connector deltas in
  parallel where independent. Batch pages, reuse verified state, and keep Slack
  and Gmail final deltas in the critical path.
- Allow at most **5 minutes per read** and **15 minutes per lane**, including
  retries. The budget returns the earlier read, lane, or review cutoff.
  Stop ordinary intake at minute 27 and aim to finish final checks by
  minute 30. Only bounded recovery of existing reads, final deltas and
  closeout may continue. At minute 57 stop non-final reads. At minute 60
  close any remaining gaps as partial or timed out. No clock reset.
- `daily-start` arms a local, model-free watchdog. The ten-minute audit
  expires overdue tickets, identifies stalled lanes and records a private
  summary. It cannot renew the usage lease. Keep making genuine progress
  and record it before the separate ten-minute lease expires. Never create
  heartbeats solely to keep a stalled run alive.
- Read any `audit` object returned by `daily-heartbeat`. At minute ten
  and on a stall use `python3 app/review_budget.py audit --run RUN_ID`.
  Protect healthy reads. Resume only the exact failed read and its original
  bounds after the indicated delay. Revalidate authorization and account.
  Reopen a connector session only for a confirmed transient connection
  failure, rechecking identity. Never replay an unresolved effect.
- A sign-in or permission gap ends that lane right away. Complete other
  work, retain its receipts and state exactly which account the user can
  reconnect or which access to check. Suppress developer diagnostics from
  routine user messages. A person's action is unnecessary for a service outage.
- Recovery has a single owner. Do not wrap an already retrying helper like
  `slack_daily_scan.py --run RUN_ID` in another retry loop. Its private
  pages reuse the saved query, cutoff and cursor. Check the final coverage.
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
Use only idempotent reads with immutable arguments and revalidate the approved scope inside the callback before each request. Enforce semantic coverage on the response separately. Do not pass writes, reactions or final submits to this wrapper.

```js
async function boundedRead(run, lane, route, kind, read) {
  if (!/^[a-zA-Z0-9_-]{1,140}$/.test(run)
      || !/^(slack|gmail|calendar|drive|hubspot|wispr|hex|assignments|calls|final-slack|final-gmail|closeout)$/.test(lane)
      || !/^(connector|local|computer|reused)$/.test(route)
      || !/^(search|page|read|reconcile)$/.test(kind)) throw Error("Invalid review trace arguments");
  const cli = async args => {
    const result = await tools.exec_command({cmd: "python3 app/review_budget.py " + args + " --run " + run});
    if (result.exit_code !== 0) throw Error("Review trace command failed");
    return JSON.parse(result.output);
  };
  let retry = "";
  for (let attempt=0; attempt<3; attempt++) {
    const permit = await cli(`open --lane ${lane} --route ${route} --kind ${kind}${retry}`);
    if (!permit.admitted) return {state:"blocked", reason:permit.reason};
    const millis = Math.max(0, Math.min(permit.timeout_ms, permit.deadline_epoch*1000-Date.now()));
    let timer, outcome, delay=0;
    const failure = e => {
      const status = Number(e?.statusCode ?? e?.status ?? e?.error?.status);
      const code = e?.error?.code ?? e?.code ?? e?.error;
      if (status===401 || ["invalid_auth","unauthenticated","not_authed","token_expired","token_revoked"].includes(code))
        return {state:"blocked",reason:"sign_in"};
      if (status===403 || ["permission_denied","missing_scope","forbidden","access_denied"].includes(code))
        return {state:"blocked",reason:"permission"};
      const header=e?.retry_after ?? e?.headers?.["retry-after"] ?? e?.headers?.["Retry-After"]
        ?? e?.headers?.get?.("Retry-After");
      if (status===429 || ["ratelimited","rate_limited"].includes(code) || (status===503 && header!=null)) {
        const raw=header ?? 30;
        const hint=Number.isFinite(Number(raw)) ? Number(raw) : (Date.parse(raw)-Date.now())/1000;
        delay=Number.isFinite(hint)&&hint>=0 ? Math.min(86400,Math.ceil(hint)) : 30;
        return {state:"failed",reason:"throttled"};
      }
      if ([408,500,502,503,504].includes(status) || ["ETIMEDOUT","ECONNRESET"].includes(code))
        return {state:"failed",reason:"transient"};
      return {state:"blocked",reason:"unverified"};
    };
    try {
      const expired={state:"timed_out",reason:"timeout"};
      outcome = !millis ? expired : await Promise.race([
        new Promise(resolve=>{timer=setTimeout(()=>resolve(expired),millis)}),
        Promise.resolve().then(read).then(value=>{
          const detail=value?.structuredContent;
          const failed=item=>item?.error||item?.ok===false||item?.status>=400||item?.statusCode>=400;
          if (!value || failed(value)) return failure(value);
          if (failed(detail)) return failure(detail);
          return value.isError ? failure(value) : {state:"completed",value};
        }, failure)
      ]);
    } finally { clearTimeout(timer); }
    const issue = outcome.reason ? ` --reason ${outcome.reason} --retry-after ${delay}` : "";
    const saved=await cli(`finish --ticket ${permit.ticket} --state ${outcome.state}${issue}`);
    if (saved.state==="timed_out") {
      if (outcome.state!=="blocked") outcome={state:"timed_out",reason:"timeout"};
    } else if (saved.state!==outcome.state) return {state:"blocked",reason:"unverified"};
    if (outcome.state==="completed" || outcome.state==="blocked" || attempt===2) return outcome;
    const wait=Math.max(delay*1000, (500+Math.random()*500)*2**attempt);
    if (wait>45000) return {...outcome,deferred_seconds:delay};
    await new Promise(resolve=>setTimeout(resolve,wait));
    retry=` --retry-of ${permit.ticket}`;
  }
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
