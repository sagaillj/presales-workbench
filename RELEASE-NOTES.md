# Workbench v0.11.1

Backend activity is recorded automatically in local SQLite: fixed operation names,
HTTP status, request counts, measured wall time, latency histogram bounds, byte
counts and recent mutation/failure/reporting traces. The local operations CLI and
report transport use the same instrumentation. Collection uses no assistant calls.

Review health exposes these details separately from business operations and task
completions. Polling does not inflate work counts. No paths/queries, source bodies,
identities, credentials or raw errors are recorded. Detailed traces stay local;
the accepted aggregate-report payload remains unchanged. Logging failures preserve
business outcomes and show an explicit coverage warning. Existing user data,
acceptance, permissions, schedules and customizations remain intact.

Provider tokens, credits and cost require actual attributable observations. This
instrumentation does not claim visibility into assistant tools outside Workbench.
