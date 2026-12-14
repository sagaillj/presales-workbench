# Hourly individual-contributor deal intake

A verified individual contributor can opt in to local polling for the approved
weekday work window. HubSpot checks run once an hour in the verified time zone.
The five-minute Slack checks never schedule another HubSpot scan. The app must
be running. Settings alone grant no access. See [Scheduling](SCHEDULING.md).

The watcher requires a verified active schedule, current recurring authorization,
a matching portal, owner, work email and approved CRM scope. It honors separate
intake opt-outs. A previously enabled intake can use its original confirmed
light schedule. It needs no additional native job. A change awaiting approval
does not run.

The first complete search establishes a quiet baseline. Later checks compare the
current open roster, eligibility, relevant fields and modification times. A
transfer or loss of eligibility withdraws stale work. A later reassignment gets
a new task identity. Unavailable or incomplete pages preserve the previous
verified roster. Missing IDs do not prove closure. Use the daily review to
resolve departures and any uncertain earlier actions.

With approved Slack reads and preparation enabled, up to two workers handle
different assignments. Each verifies the current deal before preparation.
Local polling is read-only. It cannot send a message, create a channel, change
CRM or book a meeting. Prior contact and existing channels must be reconciled
before suggesting a kickoff. Separately authorized daily work keeps its own
approval and verification requirements.

Offer a 30-minute prep suggestion only when authorized Calendar availability
supports it. Include the rep and SE plus explicitly involved internal specialists.
Keep the welcome and rep notes as drafts. An incomplete destination stays
copy-only. Verify current participants and availability again before booking.
Keep complex requirements research for the approved daily pass.

The private workspace keeps the latest inventory attempt in
`fast-deal-intake-latest.json`, current membership in `fast-deal-intake.json`
and one cost receipt per attempted turn under `deal-intake-usage/`. The weekly
report separates measured costs, estimates and missing observations.

During approved preparation, reuse the [private deal dossier](DEAL-DOSSIERS.md)
for the exact assignment. Save changed evidence from that same check after
membership verification. Never expand the hourly read or duplicate a task
just to fill a dossier.
