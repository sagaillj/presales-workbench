# Review health, logging and offline evals

Review health is local. No source content is logged, no report is sent, and no
schedule or account permission is created. Existing work and progress remain
authoritative. Setup preference actions and orientation receipt saves record
actual start/outcome events automatically. The saved-review adapter records actual
Slack terminal attempts using its existing owner/clock validation, including
successful attempts; unknown coverage stays unknown. Polling adds no attempts.

## Existing approved review runner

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

## Optional aggregate sharing

Review health → Preview usage report prepares a local current-week snapshot.
Download only after inspecting it. Sharing requires the user's explicit choice
and their approved mail path to the maintainer listed in Settings; no automatic
usage sharing or mail transport is included. Existing product-rating and
technical-failure-reporting consents do not authorize this broader usage report.

The snapshot includes a stable pseudonymous installation hash, release, week,
timezone, observed task completions, assumed hours saved and exposed counters
with measurement coverage. Reopened tasks, tutorial cards and recommendation
acceptance are excluded from real task counts. Savings are assumptions, not timed
observations. No compensation, customer/task text, names, source links, credentials
or messages are included. Email reveals the sender address if used. Do not put
snapshots in public issues or commits. Old installations cannot report new metrics
retroactively. Unknown debits/costs remain null, never zero.

The maintainer keeps received reports privately and uses only the newest snapshot
for each installation/local week. An installation is not a verified person;
voluntary reports cannot establish the complete installed population. Downloads,
active use, customer acceptance, credited revenue and causal impact are distinct.
