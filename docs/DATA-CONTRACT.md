# Local state packets

The app reads a view state and a separate progress ledger. Full examples are in examples/demo-state.json and examples/empty-state.json. Do not import the demo into a personal workspace. Real packets should be grounded in the new user’s source evidence.

Use `python3 workbench.py import packet.json --mode personal`. The importer upserts stable IDs and merges objects. It rejects identity, permissions and progress fields. A source refresh cannot replace checked-off decisions. `remove_task_ids` explicitly retires current queue entries while preserving their saved Completed snapshots.

Supply a nonblank stable ID per keyed row and unique IDs per collection.
When both `id` and `task_id` describe a task they must agree. Keep the individual
task records for groups so retirement can split the survivors into their own
actions without carrying over a combined draft. Do not change a user's weekly
decision by resending a proposal. Use timezone-aware `verified_at` for calendar
event observations, including cancellations. The newest observation for an ID
wins. Conflicting same-time observations require reconciliation. Correct malformed
packets and retry the local import without redoing external work.

## Task shape

```json
{
  "tasks": [{"id":"deal-source-event-phase","title":"Review the prepared response","label":"Review the prepared response","action":"Review the sourced answer and share it with the named rep.","owner":"verified user","why":"A supported customer question remains open.","done_when":"The reviewed answer has been shared.","status":"open","lane":"external"}],
  "morning_plan": {
    "priorities": [{"task_id":"deal-source-event-phase","id":"deal-source-event-phase","key":"deal-source-event-phase","title":"Review the prepared response","short_action":"Review the prepared draft.","external_view":"deal-work","waiting":false,"added_at":"2026-11-03T14:00:00Z","added_basis":"actual source reference","due_basis":"Agreed deadline unknown","due_label":"Due"}]
  }
}
```

Replace the example dates and labels with actual evidence; omit unknown due_at rather than making up a deadline. Add a verified portal-specific deal URL only after the portal and record identity are known. Do not use fabricated CRM IDs. A task’s communication can live in `communications.items` with id, task_id, recipient_name, body, source-backed outreach_context, resources and prepared_at. Only current unsent topics belong in a combined recipient draft.

Internal tasks use `morning_plan.internal` with stable id/title/action. Schedules use snapshot.schedule records with id/title/at/end_at/source_updated; dates must parse and include timezone offsets. Calls use stable call_id, title, verified time/type and actual source/deal links. Lists have ID upsert semantics; fields omitted from a packet remain unchanged. Arrays of plain text are replaced when supplied.

The backend injects profile, workspace_mode, automation_status and progress at read time. Never add those to import packets. Set personal profile fields in workspace/profile.json through onboarding instead. The backend does not call external systems and cannot verify a CRM write itself; the assistant must save actual receipts before labeling an action verified.

## Coaching view

Use coaching.focus for practices (id/title/prompt/proof_rule/status/feedback_ids), coaching.feedback and coaching.evidence for stable source records, and `coaching.weekly_reviews` (an array keyed by stable `id`) for saved weeks. Include an ISO `week_end` and source-linked `highlights` and `lowlights` arrays with `text`, `source_url` and stable `evidence_id`. Merge the same week by ID while preserving edits. The review can contain week_start/week_end/status/headline/highlights/lowlights/next_week_focus/coverage/manager_communication_id. Links and the actual reviewed extent are essential. Missing source material stays missing.

Private QCI uses the same weekly shape in `workspace/personal/qci/verified/` with a separate owner-bound index. Keep private contributions and performance drafts out of shared state and team APIs. The local app sends the verified edition (ic or manager) as `X-Workbench-View`. For the owner view use `/api/private-review?mode=personal&view=profile` or the requested `view` of `quarter`, `previous-quarter`, `year` or `previous-year`. See QCI.md for the evidence contract.

Store detailed call ledgers, source cursors, research, source transcripts and weekly Markdown under workspace/personal/. The app does not expose arbitrary files from that directory over HTTP. Source material should remain separate from reusable skills and examples so the clean export can be shared again.

## Request-first briefs

Import task_briefs: {"items": {"stable-task-id": {"requests": [{"person": "verified source", "date": "actual source date", "quote": "exact text", "url": "verified source link"}], "recommended_answer": "short sourced recommendation", "needed_from_you": "remaining decision", "facts": [], "caveats": "known limits", "sources": []}}}. Briefs merge by task ID and cannot overwrite the separate progress ledger. Full presentation guidance: ACTION-CARDS.md.

## Verified communication destinations

For a source-reviewed Slack communication, attach a local `delivery` object with
`verified: true`, `recipient_name` equal to the communication's exact current
audience, `slack_team_id`, and `web_url` pointing to the verified original
conversation. Include `slack_user_id` only after verifying the exact user, or
`slack_channel_id` for the exact channel/group. Record the source and readback date
in the private research ledger. For an existing DM, the verified client URL can
supply the workspace and conversation IDs without guessing a user identity.

Keep the communication's original `source_url`, author, message time and excerpt.
Do not place credentials, cookies or tokens in delivery data. If audience or
routing is uncertain, preserve the original supported web link and the specific
gap; never manufacture a verified binding to obtain a native app link. Apply
ACTION-CARDS.md's conversation review to every prepared response. Importing a
binding or opening its destination grants no sending authority.

## Demo-prep booking tasks

A verified upcoming demo without a matching sales-rep prep uses one stable task
bound to its native demo occurrence. Include `automation_feature_id:
"demo_prep_booking"`, the exact deal URL, verified demo event/rep source and
remaining booking action. Store actual saved prep-event readback separately;
missing source coverage is not proof that a prep is absent. Do not import a
permission grant or imply that a task toggle creates an event. Follow DEMO-PREP.md.

## Actual review execution and automatic recovery ingestion

Every real review import should include a separate `review_execution` envelope.
It is stored in private pending/processed review receipts, never merged into
Customer work, task cards, profile, permissions or task progress:

```json
{
  "review_execution": {
    "schema_version": 1,
    "version": "0.9.0",
    "review": {
      "run_id": "the-actual-owning-review-run",
      "stage_outcomes": {
        "slack": {"state": "partial", "recovery_category": "body_unavailable"}
      }
    },
    "run": {
      "run_id": "the-actual-owning-review-run",
      "status": "completed_partial",
      "started_at": "2026-11-30T20:00:00Z",
      "finished_at": "2026-11-30T20:10:00Z"
    }
  }
}
```

Replace every example with actual run identity, installed version, aware clocks
and structured stage outcomes. Missing/unknown facts stay unknown. A report date,
import timestamp, widget state or elapsed time cannot establish a failed attempt.
An explicitly terminal `stalled` stage with actual completed clocks is classified
as an execution failure (`ui_stall`); running/poll markers remain ignored.

The importer automatically calls the saved-review adapter and returns body-free
`review_recovery` plans/queues. State/Settings reads drain saved pending receipts
left by interruption or contention, without creating status-poll attempts or
sending mail. Stable receipts are ingested once; completed task progress stays
separate. The server never executes a suggested fix or marks coverage complete.
The already-running assistant review must consume its returned plan, perform
substantial first-failure diagnosis/fix/test/rerun or second-failure deep repair
within actual authority, then import the actual repair receipt with its own ID,
clocks, stage outcomes and verified scoped proof. See REVIEW-RECOVERY.md.

If a process stops before writing any actual terminal receipt, the app cannot
infer a crash from an old timestamp or silence. A later existing review can
inspect real source/runtime evidence and record a proved terminal outcome.
There is no new watchdog, polling loop or schedule. Keep a still-active run as
its owner rather than inventing a terminal failure or competing writer.

### Daily recap

For an actual daily review, set `review.workflow` to `"daily"` and add a compact
`review.recap` array to the same envelope. Each entry has `kind` (calls, deal,
feedback, calendar, prep, tasks, metrics, dfy, tech_win, email or tabs), `title`, `detail`,
`actor: "workbench"`, `verified: true` and a `receipt` pointing to saved local
evidence. Optional `links` contain a short `label` and native HTTPS `url`.
Group related results, such as logged customer calls, reported roadblocks and
verified CRM changes. Use up to five cards and fewer on quiet days. Include
only verified outcomes from Workbench, with no raw transcripts or source
diagnostics. A task being queued or a user checking it off does not count. Use
`count` and `label` for a verified numeric outcome. Include technical wins and
browser tab closures only when their saved receipts verify the actual changes.

Follow [Daily recap evidence](DAILY-RECAP-EVIDENCE.md) for each outcome.
Save a private `recap-evidence/<sha256>.json` readback matching this run,
actor, kind, verification time and outcome IDs. Include the card's `ids`.
A calls stage must be verified, with distinct native CALL IDs in
`review.calls_logged`. Credit comes only from matching evidence. A numeric
count alone earns nothing. Use matching `tasks_added` proof for new tasks.
Unsupported historical prose stays separate from verified outcomes.

The report opens once for the latest saved terminal run. Completed work groups
the receipts by owning Workbench run and reopens the report. Its date uses the
run's start in the user's configured time zone. Run logs carry the saved
per-stage outcomes and repair attempts. For a confirmed human-only follow-up,
include `action` and `requires_user: true` in `review.pending_work`. Only saved
terminal failures appear as failures. Only the latest matching incomplete review with
safe unfinished reads can offer a direct retry. Recheck eligibility at launch. Verified DFY completions
from that day can supplement one recap. Time saved uses the established
assumptions for supported actions and is an estimate. The report stays local.

Record unresolved source limits in `review.coverage_limits` as concise factual
strings. For new work, set `review.tasks_added` to an object with `verified: true`,
the saved `receipt`, and `items` containing stable `id` and `title`. Compare the
owning run's before and after action lists and include only new actionable items
visible in the final projection. Exclude completed, deferred, waiting, and older
items that only gained a new ingestion timestamp. Count each stable ID once.

## Demo preparation

Optional demo_requests is a list of source-backed future demo preparation records. Optional demo_calendar contains verified event metadata. Follow DEMO-BUILD.md for fields, source clocks, cancellation/deduplication and permissions. Calls/tasks can carry a nested demo_request; never infer one solely from a logged demo type. These aids do not earn completion metrics from a copy action.
