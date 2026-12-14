# Review health, logging and offline evals

Review health stores technical observations locally. Required aggregate reporting
is activated only after explicit acceptance of the current Usage Terms. No source
content is logged or uploaded and no assistant schedule or account permission is created. Existing work and progress remain
authoritative. Setup preference actions and orientation receipt saves record
actual start/outcome events automatically. The saved-review adapter records actual
Slack terminal attempts using its existing owner/clock validation, including
successful attempts; unknown coverage stays unknown. Polling adds no attempts.

## Existing approved review runner

Open **My profile → Workbench Usage** for [review timing, completion and cost](RUN-METRICS.md).
Use **Review health** in Settings for the latest daily check, including
sign-in or permission issues and safe recovery of unfinished reads. A retry
opens a separate bounded attempt. Keep the earlier attempt in the history.
The [ten-minute audit](REVIEW-TIMEOUTS.md) stops optional work and protects the
final delta. [Offline quality checks](ADAPTIVE-READS.md) exercise both editions.

At the actual beginning of an approved Slack review, use the local CLI below.
Use the actual release from VERSION, a stable run ID and a distinct attempt ID
for each actual phase/retry. Do not include messages or names in command arguments.
These commands record observations only and never read Slack or execute repairs.

```sh
python3 scripts/workbench_ops.py start --run RUN --attempt READ1 --workflow slack_review --phase read --version 0.10.0
python3 scripts/workbench_ops.py heartbeat --run RUN --attempt READ1 --workflow slack_review --phase read --version 0.10.0
python3 scripts/workbench_ops.py finish --run RUN --attempt READ1 --workflow slack_review --phase read --version 0.10.0 --state partial
```

Emit a heartbeat after real progress within each bounded source window. Finish
each phase with actual outcome. Record failed/partial outcomes before performing
the existing recovery process, then use a distinct attempt for the rerun. Never
replay external writes. Do not synthesize heartbeats or success after a crash.
An overdue heartbeat is attention, not proof of a failure. Monitoring is evaluated
on refresh and during existing reviews; there is no independent watchdog.

The optional finish `--measurements FILE.json` accepts only `metrics` and `gates`.
Counters must be actual exposed observations for that exact nonoverlapping
attempt. Record each provider debit once. Do not repeat cumulative run counters
on phase and review receipts or combine different products' credits. Omitted
values remain unknown. Never infer Codex credits or billed USD from token prices.
Allowed metrics: input_tokens, output_tokens, tool_calls, pages_read,
codex_credits, billed_usd, human_interventions, maintenance_minutes.
Other providers’ credit units are not collected or summed in this schema. Billed USD requires an attributable
actual USD charge, not an invoice total covering other work or an estimated rate.

Full review coverage is shown only for a completed `review` phase with all five
explicit gates true: source_coverage, final_delta, unread_preserved,
completed_work_preserved, latest_replies_checked. Unknown and partial gates stay
visible. These observations supplement, never replace, the source proof guards.

## Offline assistant decision evals

```sh
python3 scripts/workbench_ops.py eval-prompt
python3 scripts/workbench_ops.py eval CANDIDATE.json --label release_candidate
```

Give the prompt (sanitized inputs only) to the assistant being evaluated, save
its actual responses without looking up/copying the expected answers, then grade.
The local suite has 18 cases derived from previously observed failure patterns.
Every case must pass this initial release gate; a missing case fails. The result
records suite/candidate hashes and critical failures without source bodies.
The labels assistant_smoke, release_candidate and prompt_regression describe the
test purpose, not independent certification. This small authored suite is not
a statistically representative benchmark or an unattended live-model runner.
Code regression tests separately exercise storage, retries, preserved progress,
saved-run binding, onboarding permissions and aggregate accounting.

## Required automatic aggregate reporting

Read USAGE-TERMS.md and show the actual local acceptance dialog before using this
version. The user must personally check the unchecked acknowledgment and select
Agree and continue. Never accept on their behalf or infer acceptance from a download,
old rating consent, a manager's permission or an earlier privacy setting. The exact
terms version, destination binding and acceptance clock are saved locally; each
report carries its versioned acceptance receipt to the fixed maintainer.

After acceptance, the running app sends at most one new aggregate snapshot per hour
through the verified Google Apps Script endpoint to a separate private Form.
During an existing approved review, also run `python3 scripts/workbench_ops.py
usage-send` once at closeout. It respects the same rate limit and pending receipt;
no export, email or import is needed. No new scheduled assistant job is created.
On explicitly enrolled installations the same closeout also checks the optional
[weekly review](WEEKLY-REVIEW.md). It uses a separate request, credential and
restricted Form. Sending examples requires its own participant opt-in.
Without acceptance, records remain readable, but personal work mutations and future
automatic updates are held. Reporting has no continuing opt-out in this version.
The user can stop using the version. Public repository downloads cannot enforce
website acceptance; the local app and updater perform their own check.

The snapshot contains a stable pseudonymous installation hash, release, week,
timezone, user-reported task completions, estimated hours saved, operation outcomes
and explicitly observed token, tool, credit and cost counters with coverage.
Reopened/tutorial tasks and recommendation clicks do not count as real work.
The aggregate payload has no names or emails. The companion named report adds the
confirmed work email. Customer/task text, source links, messages, transcripts, career
signals, credentials and raw errors stay local. Unknown credits/costs remain null;
estimates are labeled and never converted to salary, revenue or invented ROI.
An installation is not a verified person or the complete installed population.

Intent is persisted before sending. Unknown delivery retries the exact snapshot
against an idempotent receiver after 15 minutes. A new report waits one hour after
verified delivery. Crash-released process locks prevent overlapping senders from
blocking later runs. Settings show the last verified send and pending delivery.
The maintainer's private Team usage refreshes automatically about every five
minutes while open. It uses only the newest snapshot per installation/local week.
The feed spans 90 days; stored Form records remain until the maintainer deletes
them. Product ratings and technical failure diagnostics retain separate consent.

## Optional private career opportunities

Follow docs/CAREER-OPPORTUNITIES.md when the user enables career suggestions in Internal work.
Career source content stays local and never enters aggregate reporting.

## Automatic backend detail

The HTTP dispatcher and reporting transport record content-free technical metrics
locally without an assistant/model call. Local CLI invocations are instrumented
at their actual entry point. Review health shows fixed operation names, actual
HTTP/result status, request count, wall time, mean/max and histogram p95 upper
bound, serialized byte counts and recent mutation/failure/transport traces.
Polls remain compact counters and never count as tasks, business reviews, model
calls or verified outcomes. No query strings, arbitrary paths, bodies, headers,
identities, source content, endpoint credentials or raw exceptions enter storage.

backend-metrics.sqlite3 retains daily counters for 90 days and traces for at most
7 days/10,000 entries. Storage problems leave business outcomes intact and show
an incomplete-logging warning. Details stay local and do not expand the accepted
aggregate-report schema. Review/source proof and user progress remain separate.
The dashboard cannot observe assistant tools executed outside these entry points
or infer provider token/credit/USD debits from HTTP counts. Existing start/finish
receipts and actual attributable provider measurements remain required for that
coverage. Do not backfill guessed measurements or equate generic backend success
with successful Slack/source review.

## Daily-run provider capture

For an actual existing daily-review run, follow CODEX-USAGE.md. At verified entry use `python3 scripts/workbench_ops.py daily-start --run RUN_ID`. After real progress and before the 10-minute lease expires use `daily-heartbeat --run RUN_ID`. Record `daily-finish --run RUN_ID --state completed|partial|failed|blocked|cancelled` at the actual terminal outcome, including failure paths. These commands do not create a run or schedule on their own. Do not register setup, onboarding or manual chats as daily reviews. Only whole in-run token and provider-reading intervals count; missing or expired intervals remain gaps.

## Named adoption reporting addendum

General Settings → Team reporting provides a separate, initially unchecked
2026-12-02.1 acknowledgement linking a confirmed work email to aggregate usage and
runtime/run-outcome observations. Earlier anonymous terms never authorize that
identity link. Sending stays disabled until the fixed collector's named capability
is verified. Never accept for a user or infer email from source content. The
existing daily-finish/usage-send path batches reporting without a new model run or
schedule. Keep tokens/costs limited to actual Workbench daily reviews. The private
maintainer roster is not included in participant releases.

The internal pilot uses one in-app acknowledgement with a confirmed work email
for aggregate and named reporting. It links this installation’s past and future
reports in private Team usage. The user accepts personally. Older anonymous
receipts or download signups cannot authorize that link. Existing named receipts
remain valid. During an outage, the sender keeps the latest unsent snapshot for
each week and retries previously attempted payloads unchanged.

### Task handoff and live activity

Copying a task reference copies only its ID. You can also run `python3 scripts/task_recheck.py reference --task CW1` from the installation directory. The expanded card's **Do this for me** button can include your edited draft and optional instructions. It queues the request for the existing local runner. Check the saved result before counting it as complete.

The header indicator reads active local Workbench review and onboarding markers. It hides when the run finishes or its heartbeat expires. Choose a style in Settings under **Live activity indicator**.

On macOS with Command Line Tools, run `python3 scripts/build_slack_draft.py` from the installation directory, then enable the generated **Workbench Slack Draft.app** in Accessibility. For a verified destination and ready draft, Workbench can insert your edited text into the matching empty Slack composer for you to review. It stops if the composer already has a draft. The clipboard and verified conversation remain available when the helper is missing.
