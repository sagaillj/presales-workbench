# Contributor profiles

Open a direct report from Teamwork or a 1:1 prep card. The profile links to
the same HubSpot, recording, Calendar, Slack, and Hex evidence the manager
can already open. Hiding a prep card affects only that browser's task list.
It does not mark an action completed or change the person's history.

The contributor's **Coaching → My profile** and the manager's **Shared
profile** use the same four sections. Only verified rows marked
`visibility: "shared"` appear there. Mark the meeting, its summary, and each
commitment or completion independently. Keep private feedback and transcript
excerpts in the manager's existing record. A contributor installation can
read a participant-approved `workspace/personal/shared-coaching-profile.json`
with the contributor packet fields below, exact `contributor_email`,
`contributor_name`, roster `member`, `manager_name`, and optional
`coaching_reviews`. Keep only that person's shared evidence in this file.
Workbench reads it locally and matches it to the verified workspace email.

## First approved manager review

Verify the manager's current direct-report roster and approved source scope, then
run `python3 workbench.py manager-profile-plan`. Work through `initial_checks`
for every listed report, even without a next-day 1:1. Use the [parallel team
intake](MANAGER-REVIEW.md#parallel-team-intake) for the scoped HubSpot and Hex reads. For each report, establish the current
open-deal baseline, the last seven days of call evidence, the latest verified
1:1 and outstanding commitments, and the latest authorized QCI or competency
goals. Use the existing source packet formats and save them to the local manager
workspace. Schedule records alone do not prove attendance.

Record outcomes in each person's `initial_review` map with keys `hex_scorecard`,
`hex_capacity`, `one_on_ones`, `pipeline`, `call_highlights`, and `goals`.
Each row needs an aware `checked_at` and `state`. Use `verified` with an exact
`source_url` after saving and checking the data. Use `unavailable` with a precise
`reason` for a verified access or scope gap. Use `partial` with a `reason`
when the review can still finish within the existing approved cadence.
Reopen partial lanes during the existing review rather than rerunning the full
baseline. Newly verified direct reports get their own baseline. Keep the packets
private and retain existing history, source limits, and consent.

## Existing evening review

1. Match exact participants and current, confirmed Calendar occurrences for
   tomorrow. Title aliases are insufficient on their own. Save a private
   Calendar receipt with `owner_email`, `verified: true`, and `meetings`.
   Each row uses the roster `member`, calendar event `id`, `starts_at`,
   `status: "confirmed"`, `verified: true`, and native `source_url`.
2. Run `python3 workbench.py manager-profile-plan CALENDAR_RECEIPT.json`.
   Start the [parallel team intake](MANAGER-REVIEW.md#parallel-team-intake) for due lanes. On a next-day 1:1, use the new or changed pipeline
   since last week's baseline plus a seven-day call lookback. A Monday
   portfolio pass covers deals even for people without meetings. Reuse a
   completed pipeline check in that week's 1:1 prep. Capture gaps without claiming completion or launching another full scan.
   Use the existing bounded recovery process for partial lanes.
3. File newly completed 1:1s after their source evidence becomes available.
   Use an approved transcript or attributable notes for the discussion,
   agreed commitments, and coaching progress. A matching calendar entry
   may stay as a dated record with discussion unavailable. It proves
   scheduling, not attendance. Once the transcript is available, enrich
   the same occurrence ID and keep earlier verified summaries.
4. Run `python3 workbench.py manager-profile-import CONTRIBUTOR_PACKET.json`.
   This augments the local running record in
   `workspace/leadership/contributor-profiles.json`.
   For call snippets, use the existing [Manager review](MANAGER-REVIEW.md)
   packet with the seven-day start, exclusive end and publish date. Retain
   older batches for the profile's highlight reel.

## Private contributor packet

Use the verified manager's `owner_email`, `verified: true`, aware
`observed_at`, and `people` keyed by exact current roster IDs.

- `meetings` uses stable Calendar `id`, exact `starts_at` and `ends_at`,
  `observed_at`, `verified: true`, confirmed status and calendar
  `source_url`. A `summary` contains `verified: true`, `text`, authorized
  recording or note `source_url`, optional `commitments`, and optional
  explicit sharing visibility. Keep a short grounded summary. Preserve
  actual agreements, owner and due date where known.
- `goals`, `priorities`, `watchpoints` and `feedback` use verified
  `text`, `source_url` and `observed_at`. Use actual goals, work or
  actionable concerns. Pascal feedback can enter through this field only
  when the manager has verified access and can link the exact source.
  Feedback and personal notes stay private by default.
- `pipeline_reviews` uses `checked_at`, `verified: true`,
  `inventory_complete`, `expected_count` and `deals`. Each deal needs
  native `deal_url`, exact string `portal_id` and `deal_id`, `name`,
  `status` of `Active` or `Tracking`, and true `open` and
  `owner_verified` fields. Optional `close_date` and up to three
  source-backed `events` capture material changes. A fetched modification
  time alone does not establish a change. A current incomplete inventory
  remains visibly partial.
- `weeks` maps the Monday of the review week to the `pipeline` and
  `calls` lane outcomes. Only complete verification may save `verified`.
  Leave a failed or missing lane partial for the normal bounded recovery.
- Optional `message_activity` uses exact `start` and `end` timestamps,
  `manager_messages`, `contributor_messages`, `verified: true`,
  `complete: true` and the exact direct-message `source_url`. Count
  distinct top-level messages from those two identities only with full
  pagination. The count is context for a relationship, never a performance score.

Month, quarter, and year views show only the available official, matched
Hex snapshots. Show missing periods explicitly. Keep team totals and a
member's metrics distinct. Preserve source observation dates and definitions. Store
verified month-end capacity history in `workspace/leadership/hex-capacity-history/YYYY-MM.json`
using the same source contract as the current team capacity snapshot.

## Manager and contributor evidence

Use independent, bounded checks so useful work does not depend on whether
someone else's Workbench ran. The manager can act on a verified manager
decision from the existing intervention queue. The SE can separately receive
a private suggestion when their sources support a concrete manager action,
what changed, what they should ask for and why it would unblock the deal.
A suggestion stays with the SE until a verified request reaches the manager.
Use the same deal, action owner, and evidence identity across both legs for
deduplication. Keep the draft and verified decision states separate.

A future shared view can reuse explicit, consented summaries. Keep local
manager notes, raw transcripts, personal feedback, and private discussions in
their authorized workspace. Store stable source and review identifiers so an
authorized share can be applied idempotently. Neither installation inherits
the other one's access or write permissions.

## Commitments in ordinary Workbench tasks

When approved notes show an explicit accepted action, keep its exact speaker,
timestamp, excerpt and assignee. A request alone is not an accepted
commitment. Recheck the latest answer and current task catalog before
creating work. Use the existing task ID where it already represents the same
action.

The manager-profile import routes the current manager's accepted actions into
the same local Workbench automatically. For the current contributor, run
`python3 workbench.py one-on-one-task-import COMMITMENT_RECEIPT.json` during its
normal review. The receipt uses the assignee's verified `owner_email`,
`verified: true`, and `commitments`. Each commitment carries an immutable
`source_id`, `verified: true`, `assignee_email`, `owner_name`, action
`title`, `speaker`, `offset`, exact `excerpt`, actual `observed_at` and an
approved `source_url`. Optional `task_id` reconnects an existing local task.
Use `work_scope: "customer"` with a verified HubSpot `deal_url` for customer
work. Everything else routes to Internal work. The normal task controls and
delegation permissions still apply.

Put the same stable commitments under the matching meeting's
`summary.actions` to display their progress in 1:1 history. The status comes
from the current assignee's ordinary task progress or a verified completion
receipt, never an assumed result in someone else's workspace. A verified
completion includes the exact `source_url`, actual `at` and `verified: true`.
A manager can include their own accepted 1:1 actions in the same running
record and task list. Record only approved sharing visibility. Do not create
another user's tasks from the delegated preview.

## Pipeline activity

The personal and direct-report Pipeline tabs use the same card renderer. The
refresh button reads native CRM records for the selected deal. It verifies the
signed-in portal, the deal's current SE assignment, and manager CRM access for
that report before saving activity. Managers can see associated HubSpot mail and
attributable calls their connector can read. A contributor can also pull matching
messages from their own approved Gmail account. That mailbox cache stays private.

A shared cache, if enabled later, should carry verified deal and activity IDs,
source links, timestamps, coverage and expiry. Use the company’s directory group
permissions and recheck direct-report scope before reading or writing the cache.
Keep message bodies, private Slack channels, personal Gmail and account tokens in
their source systems. HubSpot remains the fallback source for team activity.
