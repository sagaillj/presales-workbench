# Private review inputs

Use only changed evidence already read during the authorized review. Keep the
existing daily time limit, source checkpoints, consent checks and priority order.
Skip absent inputs. Never add a search, new scheduled job or extra agent turn to
fill a card. The local view needs no model or network. A failed input is a gap,
not a reason to mark coverage complete. Keep raw receipts in the owner's private
workspace and out of shared coaching, other people's profiles and team reporting.

## During the existing review

- Both editions use [QCI](QCI.md) to record newly verified work by the owner.
  Group repeat mentions under the original project. Record adoption only with
  evidence. Managers get credit for their own contribution to a team initiative.
- For an approved deal scan, reuse [one dossier](DEAL-DOSSIERS.md) per changed
  assignment. Keep a real discussion question only if a manager can help.
  Retain still-open meetings and deadlines with an explicit owner. A confirmed
  absence only needs attention if it overlaps one of these commitments.
- Hourly checks already forward verified primary Calendar rows. For new daily
  Calendar evidence, including cancellations, run
  `python3 scripts/private_brief.py workspace/personal/brief-input.json`.
  Use a unique, bounded private input per writer. Supply just the fields needed
  below. Verify owner and primary account from the actual approved read. Reuse
  the source check time with offset, within one hour, and native Calendar IDs,
  sequence, status, type, organizer, attendees, attendance responses and times.
  Supply explicit date boundaries for all-day OOOs. Do not include descriptions,
  conference URLs, private conversation content or unrelated meetings.
- For an IC, check the known reporting line from already authorized evidence.
  Keep `organization.manager.email` and its offset-aware `verified_at` current
  only when the exact reporting relationship is verified. A Calendar invitation
  alone cannot establish that relationship. After 90 days, or if unknown, omit
  the brief until reverified. Respect the meeting preparation feature.
- When already-reviewed work shows a concrete open project question, an obstacle
  the manager can remove, or a recurring process issue, include an IC-only
  `observations` list in this input. It can also be supplied without events.
  Never turn someone's tone, personality, attendance or message count into a
  performance judgment. Do not infer frustration. Use the effect on the work
  and an actionable question. Keep private people matters out.

## Example receipt

Synthetic example only. Omit empty sections. Each row needs an actual work
source in an enabled scope. Reuse a stable observation ID for corrections.

```json
{
  "owner_email": "owner@example.test",
  "checked_at": "2026-12-11T14:10:00Z",
  "calendar_id": "primary",
  "calendar_verified": true,
  "events": [{
    "id": "meeting-123", "status": "confirmed", "sequence": 3,
    "summary": "Weekly 1:1", "start": "2026-12-11T18:00:00Z",
    "end": "2026-12-11T18:30:00Z",
    "organizer": {"email": "manager@example.test"},
    "attendees": [
      {"email": "manager@example.test", "response_status": "accepted"},
      {"email": "owner@example.test", "response_status": "accepted"}
    ]
  }],
  "manager_email": "manager@example.test",
  "observations": [{
    "id": "pilot-12", "topic": "sandbox-reservation", "kind": "friction",
    "at": "2026-12-10T16:30:00Z", "status": "open", "verified": true,
    "impact": "Sandbox access delayed the pilot by one day.",
    "ask": "Can we reserve a sandbox at discovery?",
    "source_url": "https://example.slack.com/archives/C123/p123456"
  }]
}
```

Use up to 500 changed events and 32 topics. For an existing topic use
`status: resolved` with the same ID and updated timestamp and evidence to close it.
Use `project` or `friction` for one concrete issue. For a pattern use `rep_process`
or `manager_process` with one consistent topic and independent evidence on two
different local dates. A single Slack thread cannot establish a trend.

## Where it appears

The IC's My profile and 1:1 views show a brief only for a confirmed accepted
two-person manager meeting today, verified in the last 36 hours, until it ends.
The card stays absent without a useful topic. It includes at most five changed
deals with specific asks, prioritizing blockers, up to three open topics, and
up to two recent extra-role outcomes. No minimum or notification. The manager's
own performance draft is in My profile → Coaching → My coaching.

Put deal-specific suggestions **on the existing deal card**. Prefer its demo
task when multiple cards refer to the same verified record. Keep **Build this for me**
and the editable agenda together. Do not create another task, feed or profile
section for suggested demos or related resources. A verified uncovered obligation
without a current task can surface once under Deal work. Review and copy any note
yourself. No send, reassignment, booking or CRM update follows from a suggestion.
