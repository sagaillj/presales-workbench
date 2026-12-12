# Fast individual-contributor deal intake

An individual contributor who uses five-minute Workbench checks and has
approved CRM and Slack reads gets a lightweight check for new open deals
already assigned to their exact Solutions Engineer owner. The first verified
inventory establishes a baseline. An unavailable or incomplete inventory
leaves the baseline in place. One scoped Codex job handles a new assignment
and preserves the exact in-flight intent through restart.

Reuse a verified private deal channel or create one only under the current
user's separately approved private-channel scope. Reconcile current SE
status only with their existing CRM permission. A declined or disabled
permission leaves a local handoff. This workflow prepares Slack outreach for
review and a suggested 30-minute prep from verified availability. The rep
and SE are the core attendees. Add only explicitly involved internal sales
specialists or services/solutions consultants. The proposed time and draft
live on the existing New deal work card.

For a profile with an approved lightweight schedule, the local runner uses
`schedules.light.slack_five_minute.enabled` and the existing `local_times` and
timezone. It does not create another native scheduled job. The first startup
after selecting that setting records a verified baseline before acting on
new records. Unknown writes stay visible until their exact readback can be
reconciled. See [Feature execution](FEATURE-EXECUTION.md).
