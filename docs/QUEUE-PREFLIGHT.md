# Queue preflight pilot

Run `python3 scripts/delegation_worker.py inspect` to inspect saved eligibility.
This reads the existing Do for me ledger, exact task IDs, progress, freshness and
Slack intent receipts. It opens no inbox and leaves progress untouched. Explicit
Workbench clicks are ready immediately. Routine saved work coalesces for at most
30 minutes from the oldest pending eligible item. A candidate batch contains up
to eight nonoverlapping items. Stale or already resolved work, known gaps and
native send intents require reconciliation before execution. A connector approval
alone does not supply a supported event feed.

The process-local watcher reacts to saved local changes and the first wake
deadline. It uses the existing queue as its durable input, with the queue edit
lock and one exclusive dispatch lock. It saves exact task and run claims before
calling a runner. A process wake or restart reads the original queue clocks.
Local processing pauses while the machine or owning process is stopped.

A runner needs an explicit bounded timeout, the exact workspace and approved
account/tools, and the existing claim, authorization and native readback contract.
It must save progress with the owning `delegation_run`. A successful exit by
itself supplies no outcome evidence. Unverified work remains claimed, returns
with a visible review reason, and cannot be replayed. The original receipts can
still reconcile it. In-run progress heartbeats belong to the actual review.

## Collect, reconcile and import

1. Collect only the approved source delta. Keep the original evidence references,
   page/reply coverage, gaps and successful cursors in the existing private
   receipts. Retain the previous successful cursor across any gap.
2. Reconcile exact task IDs and current ownership, replies, authorization,
   progress and native action receipts. Preserve user edits and completed stages.
3. Import the small supported delta through the existing importer. Check saved
   readback and recovery results before claiming completion. For a pilot review
   with saved evidence, run `scripts/review_run_index.py` with relative
   `--evidence`, optional `--gap` and `--cursor` file references, the saved
   `--import-receipt imports/<digest>.json`, and a short `--next-step`.
   The index points at existing files and supports restart without copying source
   bodies. It lives under the private workspace and does not advance coverage.

## Verification and rollback

`python3 scripts/delegation_worker.py smoke` uses a recording fixture with no
external access. `smoke --codex` first verifies an existing CLI login, then
attempts one bounded read-only synthetic run with structured output. Keep its
observed metrics local and separate from daily reporting. It cannot establish
production identity/tool parity or the availability of a supported Desktop
automation trigger. A standalone CLI login is necessary for that probe,
and actual task-class tool availability must also be verified before cutover.

The pilot has no live dispatch entry point, no new service and no schedule
changes. Keep the native Do for me job active until a same-workspace runner is
verified, a single writer is installed, a restart and zero/one-launch tests
pass, and the matching native pause can be confirmed. To roll back a later
cutover, stop the replacement first, reconcile claimed or uncertain outcomes
against exact native receipts, and restore the recorded native job once.
