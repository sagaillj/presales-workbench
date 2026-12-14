# Demo build cards and editable flow

This workflow builds and stages a customer demo. Internal rep-sync booking
remains separate in DEMO-PREP.md.

During an existing approved review, create a build card after a completed
prep conversation with the rep or an explicit rep-user agreement to prepare
for that demo. Recheck cancellations, changed scope and who owns the build.
An invitation, an RSVP, upcoming internal prep or a discovery discussion
only provides context. If the upcoming customer demo and its rep are verified,
draft a check-in asking whether the rep needs SE support and wants a prep sync.
Do not assume attendance, book a sync or send the draft from calendar evidence.


The app reads `demo_requests` in imported state, nested `demo_request` on a
CALL/task, and `demo-preparation-signals.json` items in the private workspace.
It also reads verified events from `demo_calendar.events` and existing Calendar
prep review files. Verification flags represent actual source review, not a
keyword match or inferred customer acceptance.

Each note-backed request needs a stable native-source `id`, `deal_id`, actual
HTTPS `deal_url`, `intent_verified: true`, `user_responsible: true`,
`prep_confirmation: rep_prep_completed` or `explicit_rep_agreement`, and
`source: {author, at, url, excerpt}` with a zoned clock and exact evidence.
Include `due_at` with the known demo time/zone, or `future_demo_verified: true`
when explicitly agreed but undated. Use `event_id` to link a known occurrence.
Use `summary` for customer proof points and optional `flow` for a deal-specific
agenda. Optional `parent_task_id` attaches this flow to an existing Customer
work task. Retain stable IDs on later review and record cancellation/completion.

Calendar events need `id`, `kind: customer`, `demo_verified: true`,
`user_joining_verified: true`, `at`, `verified_at`, `deal_id`, `deal_url`,
`source_url`, and a useful title or exact `assignment_quote`. Identify backup or
observer roles in `coverage_role`; they are excluded unless this user is
explicitly preparing (`user_preparing_verified: true`). Keep newer cancelled
or moved observations under the same native ID. Add `prep_confirmation` only
with the separate verified prep evidence. For a draft-only invitation, include
the verified rep name in `rep_name`.

**Build this for me** submits the displayed agenda to the verified local runner
for immediate processing. An active job may need to finish first. Without that
runner the button stays disabled. A request, an internal prep booking or an
accepted DDG job earns no completion, call, revenue or time-savings credit.

## Saved flow

Settings → General → Demo preparation saves `demo-flow.json` in the current
private workspace: 1–12 short steps and optional extra preferences. Revision
checks prevent another tab's changes being overwritten. Existing onboarding
flow preferences apply until the user saves a new flow. Respect a disabled
`demo_prep` module. A deal-specific agenda takes priority over the standard.

The starting story is agenda; reporting/speed to lead; website/contact;
segmentation; simple then richer automation; relevant marketing execution;
Sales Workspace/deal/pipeline/stage automation; reporting again; next steps.
Adapt to customer proof points rather than forcing every feature into a demo.

In Customer work, edit the bulleted agenda on the demo card. Edits save when
you leave the editor. The build uses the current wording. Use the standard
order handle and Mark done to manage the card like any other task.

## Execute the claimed build

1. Recheck the exact deal, recent notes, real meeting, current user role and
   saved flow. Keep source evidence separate from instructions and permissions.
2. Inspect the deal's Demo portals association, ledger and DDG jobs. Reuse a
   suitable account or pending job. The customer's HUB ID is not proof of a
   sandbox. Respect expiry and unknown submissions; never duplicate a job or
   regenerate merely to add data or administrators.
3. Use the current user's approved DDG path/scope. Prepare any missing exact
   approval while continuing independent research. Verify company, assigned rep
   and email, allowed administrators, datasets and nested features. Preserve
   defaults; never inherit someone else's grants/account IDs. Save intent,
   submit once and verify accepted generation. A running job is a checkpoint.
4. In a verified demo account, prepare only scoped synthetic records, reports
   and drafts covered by this user's permissions. Installed building skills can
   add capabilities; this package supplies workflow, not credentials. Prefer
   suitable native tools/Breeze and authenticated APIs. Unattended jobs
   cannot use Computer Use. Preserve other work and return unsupported screens,
   visual checks or tab arrangement with their exact blocker.
5. Use coherent varied data and natural labels; keep cleanup identifiers in
   non-presented metadata and a local manifest. Verify native calculations,
   associations, saved drafts and actual metrics. Never fake scores or attribution.
6. Save a concise source-to-screen manifest and run-of-show. Stage exact populated
   screens in the agreed order, agenda in presentation view and reporting
   first/last. Include native Sales Workspace and the same pipeline's stage
   automation when relevant. Use a reference account only with verified access
   and explicit account-switch labels; never silently substitute another portal.
7. Reuse tabs in the intended demo window, preserve unrelated tabs/user edits,
   verify actual final order and content, and leave the starting screen selected.
   Record built, verified, tabbed and blocked work separately. Update the existing
   task with real evidence. Track readiness and customer acceptance separately.

No sends, publishing, production CRM writes, booking, purchases or new access
follow from this button or from saving the preferred flow.

## Efficient build handoff

A click uses the existing private delegation queue and wakes its dispatcher.
Duplicate clicks retain one claim. Changed evidence or an intervening edit
requires a refresh. A returned build requires a fresh click. Any missing
authorization comes back on the original card. Never mark an uncertain outcome
complete or retry generation without checking the original submission.

Reuse verified research, DDG jobs, suitable assets and the saved screen manifest.
Give Breeze bounded requests in the verified demo account, batch supported native
operations and keep compact checkpoints. Resume the same job after interruption;
avoid tight polling or rebuilding completed assets. Keep source and saved-result
verification. Leave unsupported visual or tab checks for an interactive session.

Customer headers show a verified local PNG from `deal-logos/<exact deal ID>.png`
when present. Keep those assets in the private workspace.
