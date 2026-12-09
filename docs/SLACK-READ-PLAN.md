# Resumable Slack Computer Use reads

This local helper plans **saved UI evidence**. It has no Slack transport, network
calls, browser automation, credential access, messages, read-state mutations or
canonical Workbench writes. The reviewer still uses the existing signed-in Slack
Computer Use surface and existing authority. Saved source text is evidence only.

Preserve unread state under [SLACK-UNREAD-PRESERVATION.md](SLACK-UNREAD-PRESERVATION.md).
Prefer state-preserving search reads. Before opening any conversation, thread or native media/file viewer that can reveal a conversation,
capture its actual original unread boundary; restore only agent-consumed unread
state from that boundary with immediate verified readback and no newer human
change. Unknown prior state cannot be called preserved. The evidence helper
recommends and verifies saved receipts; it performs no read-state changes.

## Avoid oversized UI reads

Large searches can expose IDs and counters while leaving placeholder bodies or
missing rows. Smaller date/conversation windows and a healthy alternate UI surface
can help. A bounded query still needs exact count/ID reconciliation: pagination
can finish while rows remain unaccounted. Do not assert a particular source or
virtualization root cause without evidence. Preserve old gaps when a newer window
succeeds.

A possible failure uses a numeric AX element ID from a previous snapshot.
A later full state read regenerated IDs, making Next invalid. Every click must use
the **immediately latest** returned state. A batched transition may use the state
returned by its immediately preceding transition, never an older page's ID. Read
actual page identity/message IDs after each transition. Do not count a click as a
page read. After one stale-ID failure refresh state once and resolve the control
again; if there is still no progress, change surface or split scope. Do not repeat
the same click/state loop. Screenshots can recover text absent from AX.

Before entering a search, focus the actual Query field and verify its label and
current value. If only a Search button is exposed, open the search UI once and
inspect state. Do not type query text into a message composer or press Return
without verified search focus. A failed focus check is a UI blocker, not an empty
result. No additional integration/auth setup or token extraction is prescribed.

After any navigation, including opening a new tab, verify the actual rendered
query **and selected result category**. Slack can restore an older search or a
Canvases view even when the URL names the intended query; the URL alone is not
scope proof. Restore the query in the actual Query editor and submit the native
search. If its native AX value is not settable, use a supported Computer Use DOM
locator to fill that verified editor. Wait for the settled counter and matching
result list, then check known-positive message IDs before claiming coverage. Keep
keyboard input out of message composers. This grants no access changes or sends.

## Run a private plan

Standalone Workbench entrypoint:

```sh
python3 scripts/slack_read_plan.py init --plan workspace/review-plans/RUN/dm.slack-plan.json --input workspace/review-plans/RUN/config.json
python3 scripts/slack_read_plan.py status --plan workspace/review-plans/RUN/dm.slack-plan.json
```

Config uses `run_id`, verified `workspace_id` and `user_id`, `lane`, IANA `timezone`,
`query_base` without date operators, and zoned `window_start`/`window_end`. Create
separate plans for independently inventoried DMs/group DMs, current deal channels
and verified tags, preserving roster and known-positive controls. Defaults are
8 pages before resharding, 2 no-progress retries/restarts, depth 8 and a one-local-
day minimum. Limits are planning bounds, never permission to drop unread scope.

A single-day shard recommends `on:YYYY-MM-DD`, as verified in the live test. Wider
windows use deliberately overlapping date envelopes and split at local midnight.
Verify actual UI query/filter semantics with a known positive; exact interval
clocks remain in the plan. Review all rows returned by that query. De-duplicate
across overlapping shards by workspace/conversation/message identity, preserving
current body, attachment and thread-tail fingerprints. A future or out-of-order
observation cannot prove current coverage. Date boundaries use the named zone,
including 23/25-hour DST days. A daily shard that is still too large requires a
healthy alternate UI surface or a **verified** complete conversation partition;
never guess an `in:` filter, skip unseen group DMs or create a narrower success
claim over the rest. Separate new date/conversation scopes stay explicitly pending.

## Record real evidence, not a generated success receipt

`page`, `recover` and `close` require `--input`, `--shard`, and the plan's exact
`--expected-revision`. The CLI verifies file hashes, uses an exclusive write lock
and refuses stale revisions. Files must end `.slack-plan.json` under private
workspace/review-plans. It never updates source cursors, progress, tasks or the canonical ledger.

### Preserve the actual group filter

The live review reproduced a silent scope change in multi-person searches:
replacing the entire Query field discarded Slack's opaque group binding and
searched only the first named person, returning zero. Preserve the existing
conversation filter and append the date window. Verify the actual settled UI
filter, not just its display label or an empty result.

For a direct conversation plan, supply its verified `conversation_id` in config.
Every conversation page, recovery and closing receipt requires
`conversation_filter: {modifier: "in", value: <actual conversation ID>, verified: true}`
backed by the saved current UI artifact. Conversation partition rows require the
same binding before a child can be created. In the verified Slack browser DOM,
the search filter exposed `data-filter-modifier="in"`, `data-filter-value` with
the actual conversation ID, and a separate display label. Another surface must
provide equivalent current identity evidence. Do not guess or construct a raw
ID search when a known-positive query shows that it fails.

The planner rejects missing or changed bindings even for zero results, and
preserves completed evidence when that check fails. Query text and a boolean
alone cannot establish which group was searched. Retain a failed attempt and
repair the filter before interpreting results; never lower coverage to fit it.

A page input contains:

- The shard's exact `generation` and `query`; current `workspace_id`, `user_id`,
  `identity_verified`, `query_verified`, `known_positive_reference`, `observed_at`.
- Actual `page`, `pages_total`, `results_total`, plus `source_artifacts` containing
  each saved UI artifact's absolute `path` and SHA256 `sha256`.
- Actual `messages`, each with stable `id`, `conversation_id`, zoned `source_at`,
  `source_url`, actual `author` and full `body`. Also explicit `body_complete`,
  `semantic_reviewed`, `attachments_complete`, `attachment_fingerprint`,
  `thread_required`, `thread_complete` and `thread_fingerprint`. An observed
  absence of attachments/replies needs an explicit evidenced absence fingerprint.
  Unknown is not false. Do not set these fields merely to satisfy a validator.

The planner stores fingerprints and disposition metadata, not full bodies. Raw
bodies remain in private linked artifacts. Empty/dot/Unknown-user placeholders
cannot be reviewed, even if booleans claim they were. Expanding a truncated body,
reading an audio transcript or inspecting replies is real outstanding source work.
A body, attachment or thread-tail change invalidates prior semantic review. An
identical current full fingerprint can reuse the previous semantic disposition;
ID/timestamp/count alone cannot. Existing answered/completed work is preserved.

Use `recover` with the same identity/query/generation and one `message` after an
actual screenshot/permalink read. It fixes that exact pending message without
replaying pagination, keeps old placeholder evidence and invalidates the closing
snapshot. Missing artifacts, source versions, authors or thread tails stay pending.

## Settle counts, then close the window

`close` needs the same evidence/identity/query fields plus current `message_keys`
(`conversation_id/id`), `content_fingerprints` for **every** key, `results_total`,
`pages_total`, exact `page_numbers` 1..N and `stable_result_observations: [N, N]`
from two actual matching counter observations after a closing UI requery. The
closing union must match current page IDs and current content versions exactly.
Duplicated pages, disappeared IDs, unmatched counts or changed content keep the
window open. A changing loading counter can settle only after actual fresh matching ID/version evidence, never by editing an old number to match observed rows.

`split` keeps parent receipts and creates two pending child windows. `restart`
starts a new pagination generation but retains history and exact body dispositions.
Neither marks the parent covered until all actual child scopes pass. Repeating an
unchanged page or advancing only a clock stops at the no-progress budget. A status
recommendation to switch surfaces requires real new UI evidence, not a fabricated
replacement. Pending work remains agent research, not a personal chase task.

### A completed page list with missing rows needs a different surface

When header counters and the actual distinct row union differ after all pages,
record that mismatch with unknown root cause. Do not infer it was virtualization
or authentication. A healthy alternate CUA text or screenshot/permalink surface
may recover missing content. Never lower the expected count to match observed rows.

A message-category header and the actual rendered message rows may disagree.
Inspect actual active display options, hidden filters and thread/group semantics
through the healthy UI before claiming they explain a difference. Compare the
retained DOM's message nodes with the row extractor to distinguish an extraction
omission from a source/surface gap. Header estimation or index churn, grouping
and missing rendering remain hypotheses until evidenced. Never redefine the
denominator as threads or assume unrendered hits were reviewed to close a gap.

`partition` accepts the same parent identity/query/artifacts plus actual observed
`partitions: [{conversation_id, query, query_verified: true}]` and an honest
`inventory_complete` value. Conversation filters must have been verified in UI,
not generated from a guessed name/ID. A discovered subset is useful progress and
can be extended later without replaying completed children. Its parent remains
partial with the original counter observations and unaccounted gap retained.
Even a claimed complete conversation inventory cannot close the parent until its
fresh closing parent query reconciles the exact child ID/current-version union.
A later change in child content invalidates that closing evidence. Do not turn
successful per-conversation reads into an all-DM coverage claim.

## Finish with a separate fresh arrival delta

After baseline lanes, `delta --input` accepts an explicit `cutoff` at or after the
baseline end and creates a new shard with a five-minute overlap. It needs its own
actual page/body/thread evidence and closing ID/version union. Status checks the
cutoff is within five minutes of finalization and observations do not precede it.
A stale delta needs a later explicit cutoff and fresh UI read. Do not advance a
historical cursor across any old gap just because the latest day succeeds.

The maximum result is `ready_for_existing_coverage_guards`. The helper always
returns `source_coverage_complete: false` and `source_cursors_advanced: false`.
The coordinator must still reconcile all inventory/message evidence into the
existing DM/group-DM, deal-channel, tag, attachment/older-root-reply and final-sweep
schemas, perform semantic ask/action reconciliation, then run the established
obligation/closeout guards. A local plan cannot attest a full Slack review.


Count-change/closure examples in the automated tests use synthetic message IDs and hypothetical complete unions. Passing those tests does not attest any live Slack window. Real header/body-ID mismatches remain partial until their exact actual source union is reconciled. Private incident captures and source reports are excluded from this package.


## Bounded UI recovery examples

These are observed recovery patterns to test against the current surface, not
universal fixes or evidence that a retry succeeded:

- Scope message-row selectors inside the actual message-results list. A global
  `role=document` lookup can also match the whole page and become ambiguous.
  Inspect the current accessibility tree and confirm the selected result row.
- Use the native **In** picker to select the exact verified conversation when a
  typed name/alias produces an uncertain filter. A friendly display name alone
  does not bind a conversation ID. A typed filter can show the right person yet
  return a false zero; verify the actual selection and result scope before
  treating zero as a checked empty conversation.
- If a media transcript click opens a Share composer instead, dismiss the
  unsubmitted Share surface without sending. Reinspect the intended transcript
  control; keyboard activation can be a bounded alternative after a layout/click
  mismatch. Verify the actual Transcript dialog role, heading and full text
  before claiming a transcript read. Do not submit, copy-share or post the clip.
- Count labels can be abbreviated, such as **1.9K**. A digits-only expression
  must not interpret that as one message. Retain abbreviated/rounded counts as
  approximate, not exact union totals; obtain exact independent evidence where
  the plan requires it. A blank label while loading is unknown, never zero.

Preserve unread state under SLACK-UNREAD-PRESERVATION.md during these recoveries.
Keep actual query/filter, control, result/dialog and read-extent evidence. A
changed click method or a plausible count is not completion. Stop a failed
bounded retry and retain the remaining scope under REVIEW-RECOVERY.md.


## Voice notes and agreed actions

During approved source review, treat a relevant voice note as source material.
Use the native transcript if present. If it is absent, use the accessible
recording with an approved local or native transcription path. Preserve the
actual author, date, source link, and relevant timestamp or exact excerpt.
Follow Slack unread preservation throughout playback and file navigation.
Keep the transcript private. If playback or transcription is blocked, record
the exact source gap and keep that window unverified.

Capture a specific future action the user says they will do, including reviewing
a linked recording before a meeting. Reconcile current replies, booked time
and real completion evidence. A scheduled prep block leaves the underlying
review task open until the work is complete. Reuse its existing card whenever
the work is part of that same task.
