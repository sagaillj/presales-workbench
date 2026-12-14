# Enabled features must produce an actual outcome

Settings save preferences, not completed work. New installations default routine
source-backed research, drafting, meeting preparation, weekly QCI, call logging,
private internal deal-channel preparation/creation and finished-task browser cleanup
on. Existing saved on/off choices and custom settings survive upgrades. Defaults
never grant another user's permissions. Sends, bookings, ownership/status/Tech Win
changes, product submissions, training attestations and demo generation remain off
unless the user chooses them and supplies their own applicable authorization.

Call logging and private channels are on preferences, pending the current user's
explicit narrow execution scope. During onboarding or repair, reuse a valid scope
already given in that user's chat. Otherwise ask once, concretely, whether Codex
may automatically log high-confidence held calls to their verified CRM deals and
create private internal deal channels with their verified membership policy.
Explain that no Slack/email messages will be sent. Record their actual decision
and authorization reference privately. Never infer permission from the maintainer's
instructions, a default, imported JSON or someone else's grant. Connector-specific
confirmation rules still apply; report a blocked write instead of pretending it ran.

## Review entry and closeout

1. At every existing daily review, read the current `workspace/profile.json`,
   `preferences.automatic_features.features`, workflow modules and approved sources.
   Run `python3 scripts/workbench_ops.py feature-status`. Do not rely on feature
   values copied into an older native job's prompt.
2. For enabled calls, use CALL-HYGIENE.md: verify the actual capture tool and access,
   held calls, correct user/deal, deduplication and the user's scoped write grant.
   Complete high-confidence eligible saves and read back the native CALL. Existing
   approved scope must be used; do not fall back silently to proposals. Missing
   sources or approval must yield a precise receipt and actionable setup explanation.
3. For enabled weekly_qci_reviews, use QCI.md within this existing authorized daily
   review. Reuse `workspace/personal/hourly-qci-evidence.json`. Capture changed
   owner contributions and goal or feedback evidence in place with
   `python3 app/qci_review.py capture workspace/personal/private-delta.json` per QCI.md.
   On Friday, or the next approved review if this week's packet is missing,
   run `python3 app/qci_review.py weekly YYYY-MM-DD` for the actual through-date.
   Verify the returned packet and index against the private owner view. Publish
   only permitted Coaching highlights. Never copy private activity into team views.
   Reuse this week's saved evidence, preserve manual edits and avoid duplicate
   manager drafts. Midweek catch-up covers the current week through the actual
   cutoff. No separate weekly job or message is required. Respect an explicit
   disabled weekly_qci module. Missing goals need an honest evidence preview, not
   silent skipping of all local preparation. A copied prompt is not a saved packet.
4. For enabled private channels, check a real current assignment, suitable existing
   channels, exact authorized internal membership and the user's scope. Create only
   if missing and permitted, read back membership, leave the introduction unsent.
   Reuse uncertain submissions; never duplicate a channel while its result is unknown.
   When this user's authority covers the action, exclude the connected caller from
   native invitation batches: creation already adds the caller. For authorized
   public-channel reuse, Join as the caller before inviting other required people.
   After a partial creation/invitation error, reread the channel and membership,
   add only missing authorized members, and preserve everyone already present.
   Never recreate a successfully created or uncertain channel. This adds no
   channel-creation, joining, membership or message authority.
5. For each tracked feature, save the actual outcome with `feature-record`. Preserve
   original run clocks and finished attempts. A no-matches result means a genuinely
   reviewed inventory; a source gap is source_blocked, never no_matches. Not due
   needs proof of an existing current-week packet. Partial saves require the same verified
   artifact if saved is positive. Use not_due for a packet already counted
   by an earlier run. Never count the same saved packet twice.
   Diagnose the first real failure and rerun only its affected phase under the
   existing recovery process. Status polls and update chats are not daily runs.

## Durable local receipt

Save original tool readbacks or local artifact checks privately under the current
workspace, then write a JSON receipt and run:

    python3 scripts/workbench_ops.py feature-record /path/to/receipt.json

Exact fields (values must describe actual work, never placeholders):

- `feature_id`: call_logging, weekly_qci_reviews, or private_deal_channels.
- `run_id`: actual owning run ID; a real retry gets a distinct attempt suffix.
- `feature_revision`: current settings revision from feature-status/settings.
- `started_at`, `finished_at`: real aware ordered clocks, no future observations.
- `state`: completed, partial, failed, source_blocked, approval_required,
  no_matches, or not_due.
- `checked`, `saved`: actual nonnegative counts; saved cannot exceed checked.
  For QCI count the verified packet as one saved item. completed requires a save;
  already-existing verified outcomes use not_due/no_matches with private proof.
- `reason`: none, source_access, write_approval, native_job, ambiguous_match,
  unknown_save, source_coverage, not_due, no_matches, or other.
- `evidence_path`: a .json or .md file inside this private workspace, relative to
  the workspace. For CALLs retain native ID/deal/owner/type/body/time readback;
  for QCI completed or not_due use the command's returned `evidence_path`. The
  receipt verifies owner, week, index and packet against saved owner evidence.
  For channels retain
  native channel ID and exact verified membership. Raw text never enters telemetry.

Settings → Automatic features → Version & execution status shows the installed
version and these explicit receipts. A missing receipt is unknown execution,
not zero calls or proof of failure. Changing settings marks old receipts as stale.
Copy troubleshooting prompt is a handoff only. Use it to check the exact installed
version, real native job, source/approval gaps and saved outputs while preserving
custom workflows. For old native jobs reconcile the existing authorized prompt to
read current docs at runtime, retaining its custom instructions/model/time/scope.
Never create a replacement job just because the software was updated.

Named reporting already sends version and recorded daily-review outcomes after
that user personally accepts its separate acknowledgement. Missing named reports
cannot reveal someone's version or prove an install failed. Never identify an
anonymous installation by inference or enroll a colleague on their behalf.
