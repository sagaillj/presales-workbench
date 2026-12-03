# Workbench usage terms

Version **2026-12-01.2**

This version of Workbench requires automatic aggregate usage reporting to the
Workbench maintainer identified in `app/product-contact.json` and in Settings.
Read this disclosure and explicitly accept it during setup or upgrade before
using this version or enabling further automatic updates. Downloading a file,
an old installation, a preselected checkbox or a previous feedback preference
does not count as acceptance. There is no reporting opt-out while using this
version. If you decline, do not use the new version; existing local records remain
readable and exportable. Previously downloaded versions are not remotely revoked.

## What is submitted

A weekly cumulative snapshot includes a pseudonymous installation identifier,
release version, time zone, reporting week and observation time; user-reported
task completions; a range of hours saved estimated from disclosed category
assumptions; recorded operation, partial and failure counts; and exposed
operation measurements, intervention and maintenance-effort counters, with
measurement-coverage counts. Schema 2 Codex provider measurements cover only
verified Workbench daily-review runs: weekly actual token deltas and cache/reasoning
subsets, aggregate run/chat/event/source coverage, and provider amount changes
whose complete observation interval lies within one daily run and the reporting
week. Onboarding, manual setup, unrelated chats, account-wide allowance and
lifetime usage are excluded. Expiring heartbeat and terminal bounds prevent an
interrupted run from absorbing later manual work.

Native USD is observed provider dollar usage, not an invoice or billed charge.
Estimated USD and credits remain labeled estimates, separate from actual billed
USD and observed credit debits; unsupported values remain unknown. Provider and
operation observations can overlap and must not be added. Unavailable values
remain null. Different providers' credit units are not combined. Estimates are
not measured savings, invoices, verified deliveries or causal revenue impact.

Reports do not contain your name, email address, compensation, task descriptions,
customer identities, Slack messages, meeting transcripts, source links, QCI goals,
career interests, manager discussions or credentials. A random installation key
binds submissions to a local installation identity over HTTPS; it is not stored with usage snapshots.
The reporting service may process ordinary transport metadata such as IP address
as part of providing HTTPS. Workbench does not add that metadata to usage reports.

## When and why

After acceptance, the app submits at most one new snapshot per hour while it is
running. Existing approved reviews can also submit when due, using the same
receipt and interval. Failed transfers retain the exact pending snapshot and
retry no sooner than 15 minutes later. The receiver deduplicates accepted report
IDs. No new Codex schedule, source permission, customer message or CRM write is
created. An outage does not erase your progress or revoke local access.

The maintainer uses these aggregates to monitor reliability, adoption, operating
cost and estimated usefulness, prioritize fixes and decide whether to change,
scale or retire Workbench features. The private reporting feed covers the most recent **90 days**. Raw snapshots
remain in the maintainer's private Google Forms reporting store until deleted by
the maintainer; this version does not automatically delete them. Administrative reads
require a private maintainer credential. These terms do not authorize publication
of individual reports or use of private career or meeting evidence for monitoring.
Contact the maintainer shown in Settings for reporting questions or deletion.

## Updates and distribution

Acceptance is versioned and bound to the verified reporting destination. A new
data scope, destination or terms version requires fresh acceptance. Existing
installations without acceptance are held from further automatic installation
by this version's updater. Older public binaries cannot be retroactively changed.
Public GitHub files remain directly downloadable; this file alone cannot enforce
a download gate. Official distribution may display this disclosure before its
download button; access and application gates still require explicit acceptance.

## Automatic updates

Acceptance includes checking for and installing verified stable Workbench releases during your existing daily review, normally at 5:30 PM in your saved local time zone. No additional per-release approval request is needed. Updates verify the fixed official release, checksum and manifest; back up the installation; preserve private workspace data, progress, preferences and local customizations; then verify the saved result after restarting.

A compatibility or verification conflict is recorded as a maintenance diagnostic while the rest of the review continues. A private preview awaiting your review is preserved. This policy does not publish local changes, enable a new schedule, grant new source access or authorize messages or CRM changes. Prior explicit update choices migrate only when you accept the applicable update policy or explicitly enable it.

## Canonical schema 2 provider disclosure

The following is the exact effective provider disclosure shown by this release, version **2026-12-01.2**. It does not replace a user’s explicit acceptance or convert earlier schema 1 consent into schema 2 consent.

<!-- BEGIN CANONICAL PROVIDER TERMS -->
Automatic aggregate usage reporting sends the fixed Workbench maintainer a pseudonymous installation identifier, release version, local week/time zone, user-reported task counts, estimated savings ranges, operation outcomes and exposed usage measurements. Schema 2 reports only verified Workbench daily review runs: weekly token deltas and cache/reasoning subsets, aggregate daily run/chat/event/source coverage, and provider usage changes whose complete observation interval lies within one daily run and the reported week. Onboarding, manual setup, unrelated chat activity and lifetime usage are excluded. Expiring heartbeat and terminal bounds prevent interrupted runs extending indefinitely. Native USD is provider dollar usage, not an invoice or billed charge. Estimated USD and credits remain estimates, separate from actual billed USD and observed credit debits; unsupported values remain unknown. Provider and operation observations can overlap and must not be added. Chat/thread/event IDs, prompts, messages, tool arguments, customer records, credentials, lifetime usage snapshots, account identity, account allowance and credit balances are excluded. Reports run automatically at the existing hourly limit after explicit acceptance. Acceptance does not authorize source access, external business writes, a new assistant schedule, or publication of private records. Stable Workbench software updates run during existing daily reviews after acceptance, preserving private records and stopping for conflicts or unverified releases. Earlier schema 1 consent remains separate.
<!-- END CANONICAL PROVIDER TERMS -->

## Separately acknowledged named adoption reporting

Earlier anonymous reporting terms, including version 2026-12-01.2, do not authorize
sharing or linking your work email. The separate named adoption acknowledgement
2026-12-02.1 appears under General Settings → Team reporting. It requires your
confirmed work email and an initially unchecked acceptance. It is inactive until
its fixed collector deployment is verified. Existing anonymous reporting remains
unchanged if this acknowledgement has not been made.

If explicitly accepted, this additional report links your work email and random
installation ID to existing and future history for that installation: runtime/release observations, recorded daily-review run counts
and outcomes, fixed workflow/phase failure categories and the existing usage
snapshot. It batches after recorded daily reviews, plus one initial reporting
confirmation, and retries pending transfers on existing review/app paths. Last app
start and last report are not continuous online tracking. No messages, transcripts,
customer/task text, raw exceptions, chat IDs, screen recordings, device fingerprint
or credentials are included. This grants no new source access, business messages,
assistant schedule or automated email notifications. See the exact disclosure in
Settings before accepting. Older acceptance never implies this identity link.
