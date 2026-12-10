# Verified daily-review aggregate reporting

The released schema 2 collector was verified through synthetic submission, duplicate handling, exact authorized administrative readback, rejection of extra content and rejection of unauthorized reads. The sanitized receipt is [provider-usage-v0.12.0.json](verification/provider-usage-v0.12.0.json). Synthetic verification is excluded from adoption metrics and does not represent user acceptance or real daily runs.

Shipped `app/usage-provider-release.json` selects schema 2 automatically for new and upgraded installations. Its exact capability fields bind schema version 2, enabled/verified deployment, the effective terms version and the digest of the verified collector configuration. Its verification record binds the deployed collector SHA256, actual verification timestamp, public receipt SHA256 and capability digest. The release gate validates these bindings before both staging and extracted-bundle checks. Missing, malformed, future-dated or destination-mismatched metadata does not activate schema 2. An old private disabled default does not suppress a verified release capability; no user hand-editing is required.

The existing unchecked usage dialog displays the
effective schema 2 disclosure and provider terms. It posts the exact
`state.disclosure` and current `state.revision` through the existing acceptance
API. Only the user accepts. `usage_reporting.settings`, `accept`, and
`require_acceptance` use that effective contract. Schema 1 consent stays intact;
schema 2 has its own `usage-provider-reporting.json` receipt. Never manufacture
acceptance by editing a receipt file.

Schema 2 adds a strict `providers.codex` aggregate to the original weekly report:

- Actual token-event deltas: input, output and total tokens, with cached input,
  cache-write input and reasoning output as subsets.
- Native provider dollar usage changes in integer USD micros, distinct from
  billed USD. Native usage is not an invoice or billed charge.
- Estimated USD and estimated credit changes in separate micros fields.
  Estimated credits never become observed credit debits.
- Explicitly bound chat counts, token-event/chat counts, checked/current source
  counts and pending bytes, native observation-window counts and aggregate
  freshness timestamps.

The first cumulative reading is a baseline. Lifetime dollar snapshots never
become weekly costs. Native observation intervals crossing the week boundary
stay excluded, with an aggregate excluded-interval count. No token-price model
or account balance difference is used to infer spending. Unknown amounts remain
null; observed zero stays zero with its observation-window coverage.

Chat, thread and event IDs, prompts, messages, tool arguments, customer content,
credentials, source paths, local lifetime snapshots and account identities,
allowances and credit balances are never added to the outgoing provider
aggregate. The existing pseudonymous installation digest still permits latest
snapshot replacement and retry deduplication. Provider token observations may
overlap operation receipts; never add the two sets of totals.

Delivery preserves one exact pending schema 2 envelope before transport, retries
that envelope after an unknown result, and requires its exact schema 2 receipt.
It uses a separate `usage-provider-delivery.json` and the existing hourly limit,
with no new worker, cron or assistant cadence. An existing schema 1 pending
envelope drains unchanged under its original consent before switching.

Private maintainer intake accepts both versions. It chooses the latest snapshot
per installation and local week, never sums repeated snapshots, accepts a
compatible same-time schema 2 enrichment, and rejects conflicting data. Schema 1
installations do not enter provider-specific coverage. A newer schema 1 snapshot
does not inherit stale provider totals from an older schema 2 snapshot.

Release verification includes Python/JavaScript interoperability, privacy, retry, receipt, consent and week-window checks. Run `python3 scripts/verify_usage_release.py` to verify the shipped capability and fresh-acceptance requirement without a source read or send.

Daily windows are recorded at actual daily-start, daily-heartbeat and daily-finish. There is no initial history backfill. A first token/native observation is a baseline; only whole in-window intervals count. Heartbeat expiry is ten minutes, the hard cap thirty minutes. Interrupted windows cannot absorb later manual work, and no verified window is unmeasured/null.
