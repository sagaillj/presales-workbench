# Presales Workbench

Read AGENTS.md and docs/ONBOARDING.md for setup. Use the project skills in `.claude/skills/` when relevant. The shared workflows are in `docs/`; do not assume Codex-only tools exist in this environment.

The local app works without external credentials. Discover the current assistant’s connectors before live-source work. If native scheduling is unavailable, provide the prepared manual workflow and state the scheduling limitation; do not install hidden background jobs.

During approved Slack reviews and onboarding follow docs/OPERATIONS.md. Record actual phase starts, progress heartbeats and terminal outcomes with scripts/workbench_ops.py; do not fabricate attempts from polls. Review health is local and creates no watchdog or new schedule. Run the offline candidate eval before promoting assistant behavior changes. Usage reporting follows the effective explicitly accepted USAGE-TERMS.md; rating and technical diagnostic consent remain separate. Preserve source gaps and completed work.

## Required usage acceptance and optional career discovery

Follow USAGE-TERMS.md and docs/OPERATIONS.md. The user personally accepts the current terms through the unchecked local dialog before use; never accept for them or infer acceptance. During existing approved reviews run the rate-limited `python3 scripts/workbench_ops.py usage-send` at closeout. No new cadence or source permission. For enabled Career, follow docs/CAREER-OPPORTUNITIES.md, preserve decisions and source gaps, and keep all evidence local.

New backend actions must use the local content-free metrics entry points in docs/OPERATIONS.md. Preserve task/source fidelity, distinguish polls from work and record actual attributable provider debits only. Logging must not invoke a model, capture source bodies or turn a successful action into a failure.

For actual daily-review runs, follow docs/CODEX-USAGE.md and the stable-run daily-start, real-progress daily-heartbeat, finally-style daily-finish and accepted-terms usage-send contract. Setup/onboarding/daytime checks are excluded; gaps never become historical run windows.
