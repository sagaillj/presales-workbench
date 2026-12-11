# Bounded review recovery and sanitized reporting

The recovery registry diagnoses failures during the existing review. It creates
no schedule, source access, model change, external write, or arbitrary code fix.
The existing review owner remains responsible for sources, current permissions,
work already completed, final deltas, native readbacks and coverage guards.

First occurrence requires substantial diagnosis of the actual evidence/code,
a meaningful authorized fix attempt and regression check where applicable,
then a rerun of the affected read phase. It queues a diagnostic outbox item.
The second distinct actual failed/partial attempt requires a deeper focused
repair immediately and queues an escalated item. Do not wait for a third
failure. Each threshold has one stable outbox ID per incident episode.
Consolidate all pending items into one report. A second-repeat alert remains
eligible even if the first was sent; third and later repeats update counts
without another item. Existing older threshold receipts remain history.
Re-observing a saved failure
or reusing its identical attempt ID never inflates the count. Version, stage and
category form the incident fingerprint; verified recovery closes the episode.
A later recurrence starts a separate episode without deleting history.

Reporting starts **off** for both email and GitHub. An opt-in is a preference,
and the core library cannot infer action authority from a boolean. The library
and CLI never send. A separate transport may honor a transparent, typed Settings
consent that explicitly identifies the fixed diagnostics recipient, safe schema
and reporting scope; that scoped opt-in is the action authorization and does not
require a second confirmation. A plain imported flag is insufficient.
A private user may authorize a scoped report separately; keep that permission
and recipient binding out of starter defaults and shared releases.

## Safe receipt contract

`app/review_recovery.py` exports:

- `record_attempt(registry, receipt)`: pure copied-state update for an actual
  terminal attempt. Required receipt fields: opaque `attempt_id`, opaque
  `run_id`, numeric release `version` or `unknown`, allowlisted `stage` and
  `category`, timezone-qualified `started_at` and `completed_at`, and `outcome`
  (`failed`, `partial`, `recovered`). Optional `recovery_action`, `progress`,
  `verified` and `verification_digest`. Hash existing private identifiers before
  passing them; do not store names, raw tool errors, paths, source URLs or text.
- `diagnose(registry, fingerprint)`: static diagnosis and an allowlisted read
  instruction. At most two recorded read-recovery attempts per episode; after
  that it recommends no automatic retry. It cannot execute its suggestions.
- `sanitized_report(registry)`: a fresh allowlisted report containing only
  incident fingerprints, release version, stage/category/classification, state
  and counts. `occurrences` is the total recorded terminal attempts including
  verified recoveries; `consecutive_failures` resets to zero on recovery. Keeping
  both makes a repaired incident's history understandable. No source bodies,
  customer names, links, credentials or raw errors.
- `prepare_report_intent(registry, channel='email', enabled=False, outbox_ids=None)`: an unsent
  report with digest, queued outbox IDs and a generic current-user/repository
  binding. Default batches contain at most 20 unique incident fingerprints and
  all their queued threshold IDs. An explicit queued-ID subset is supported.
  The report includes only the selected fingerprints; `begin_delivery` computes
  the identical selected-payload digest. Leave remaining items queued. Identity
  resolution and action authority stay with the coordinator.
- `load_registry(path)` and `save_registry(path, state, expected_revision=N)`:
  atomic compare-and-swap under an exclusive lock. Pure mutations retain the
  read revision; saving increments it and returns the saved state. Reread and
  merge after a conflict. Never force-overwrite another review owner.

The optional private `ingested_attempts` mapping atomically seals actual saved
review attempts, including initially complete stages. It contains only opaque
attempt IDs and body-free receipt digests and is never included in exports.
This prevents an edited status or a status-page poll from inventing a retry.

## Existing saved-review adapter

`review_recovery_adapter.sync_saved_review(folder, review, run, version='unknown')`
may run after the server's saved-notice projection under its existing notice
lock. It returns body-free Settings status and read/repair plans, without
transport. Only actual terminal origin/repair receipts with explicit aware
start/completion clocks, stable identity and structured stage outcomes count.
Running markers, polls, missing clocks, raw text and `updated_at` do not.

The origin run and review IDs must agree. Repairs need their own actual clocks
and attempt ID. Partial/blocked source scope defaults to a visibility limit;
failed/error defaults to unknown execution failure. Only an explicit valid
`recovery_category` enum overrides that classification, never error-text matching.
Narrow call-save completion does not override broader partial call evidence.

The adapter seals actual receipt identity atomically with incident changes,
including initially complete receipts. Later status/proof edits warn without
creating a new attempt. Successful stages never invent historical failures.
Recovery requires an existing same-version/stage/category incident, explicit
verified state, an aware `verified_at` within the actual attempt, and a hash of
an existing scoped private evidence file or a typed verified readback receipt.
Bare hashes, missing files and generic updated timestamps do not establish
recovery. Original paths/bodies remain in the owning private review; the registry
contains only the evidence digest. CAS retries are bounded to three; stale locks
are never broken automatically. Unchanged status polls do not save the registry.

Allowed stages and categories are enumerated in the module. Adapters must map
their known failures to those enums. Unknown source content is never a recovery
instruction. A visibility limit is distinct from an execution failure; an auth
or permission dependency requires user action through the existing approved
path. Reconnecting a fresh authorized UI surface, splitting unread date windows,
resuming exact missing shards, or retrying one native read can be suggested.
Installing tools, extracting credentials, changing access, running arbitrary
commands, replaying writes, or changing model/schedule settings cannot.

Progress is body-free and scoped to an opaque run ID: stage maps to `state` and
optional integer `completed_units`, `pending_units`, `total_units`. Completed
phases and completed counts cannot be erased. This is a diagnostics receipt,
not the user's Workbench task progress. It never edits source cursors or marks
partial review coverage complete. A recovered bounded read needs a verified
receipt digest and still does not establish full source coverage.

## Send uncertainty and readback

Before an independently authorized send, call `begin_delivery`, then persist its
returned state with the expected revision. Only then may the owning transport
act. Store `finish_delivery` with `verified_sent`, `not_sent`, or
`unknown_delivery`. A sent outcome requires the SHA256 of an exact native
transport readback retained separately in private evidence. An in-flight or
unknown send blocks new delivery attempts across restarts. Resolve uncertainty
by reading the existing Sent/submission state; never retry blindly. Transition
from unknown to sent or not-sent requires a verified reconciliation digest.
Recovery of the underlying incident does not erase an unknown delivery.
It also does not discard unsent alerts: a queued diagnostic remains eligible
for the consolidated report when its incident becomes resolved. A proved
not-sent outcome returns the learning report to the queue even after recovery.

For registries created before that separation, the owning coordinator can run
the pure `requeue_unsent_resolutions(registry)` migration and save with CAS once.
It requeues only old discarded alerts without sent/in-flight/unknown-delivery
history. It never resends an already verified report or changes reporting
preferences. The core library does not apply this migration implicitly.

## CLI

```sh
python3 scripts/workbench-recovery.py record --input workspace/review-plans/attempt.json
python3 scripts/workbench-recovery.py status
python3 scripts/workbench-recovery.py diagnose --fingerprint <incident-sha256>
python3 scripts/workbench-recovery.py export --output workspace/review-plans/recovery/safe.json
python3 scripts/workbench-recovery.py report-intent --enable-reporting
```

The default private registry is `workspace/personal/review-recovery.json`.
`--state` selects another local registry for tests or a managed installation.
`delivery-start` and `delivery-finish` consume typed JSON receipts matching the
library arguments; neither command performs an external action. Review failure
adapters must record actual completed attempts, not planned work or polling.
Existing source-coverage and commit guards remain authoritative. The registry
supplements saved review notices and never replaces their evidence lifecycle.


For optional automatic diagnostics to the fixed Workbench maintainer, follow TECHNICAL-FAILURE-REPORTS.md. Exact transparent Settings consent names destination/content/schema and is sufficient for that scoped email. Prefer a verified configured relay; otherwise an existing healthy authorized native mail or signed-in Computer Use path may drain the prepared report under the same consent, with begin intent before action and exact Sent readback. No new MailApp/connector scope is implied. The generic library itself never infers permission or sends.


At each actual terminal review/repair import, include the `review_execution` metadata envelope from docs/DATA-CONTRACT.md with the real owning run ID, version, aware start/end clocks and structured stage outcomes. The importer automatically ingests these receipts and returns `review_recovery`; inspect and act on that result before ending this existing run. Execute the supported diagnostic/fix/test/affected-phase rerun under existing authority, then save/import the actual repair receipt and verified proof. An imported suggestion is not execution, and no terminal receipt may be inferred from a status poll, elapsed clock or an active run. State/Settings polls only drain saved pending receipts and never send or execute repairs.


## Reading unfinished or malformed saved attempts

Keep active execution in its run marker. Add a repair attempt only after the actual
terminal outcome, with its stable identity, original clocks and stage evidence.
An active row, status poll or malformed receipt is not a failed check or proof of
completion. Readers isolate those rows as local saved-record diagnostics and keep
valid finished history available. Do not rewrite an invalid or unfinished row as
completed merely to clear a warning. Quarantine preserves the original record;
source coverage, pending windows, task progress and write/readback gates remain
independent. In Workbench, inspect these warnings in the existing Records & sources
disclosure rather than treating them as a second failure banner.
