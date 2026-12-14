# Reuse verified deal context

During an existing approved review, reuse this private record when preparing
an assigned deal, an upcoming demo, a manager conversation or absence coverage.
Skip when CRM access, deal follow-through or deal context research is disabled.
Respect all existing source, feature and team scope limits. This adds no search,
background job, model run, sharing permission or external write.

1. Use `python3 scripts/deal_dossiers.py show 123` for the single relevant
   HubSpot deal ID. An empty object means no current verified record. Never
   send the entire inventory, win library or raw account history to a model.
2. After the normal deal scan or verified hourly assignment check, save only
   new or materially changed records supported by evidence already in hand.
   Reuse the current record for unchanged facts. Include all still-confirmed
   commitments in a changed row. Omit speculation, generic follow-ups, guesses
   about sentiment and asks the manager cannot act on.
3. Write a small private JSON receipt under `workspace/personal/` and run
   `python3 scripts/deal_dossiers.py update workspace/personal/dossier-input.json`.
   Use a unique receipt per concurrent writer. A rejected batch changes nothing.
   Correct verified gaps within existing access or leave them unresolved.
   No changes means no receipt. Never attach these files to usage reports.

## Receipt contract

Use real verified identifiers and offset timestamps. The following synthetic
example shows the shape only. Supply `role` as `ic` or `manager`. The outer
email identifies the signed-in user. Each SE owner must match that user or
a currently authorized direct report in manager mode.

```json
{
  "role": "ic",
  "owner_email": "owner@example.test",
  "portal_id": "32",
  "deals": [{
    "deal_id": "123", "se_owner_id": "10", "name": "Example",
    "verified": true, "checked_at": "2026-12-10T15:00:00Z", "changed_at": "2026-12-10T14:00:00Z",
    "change": "Buyer requested a pilot with bundled products",
    "blocker": "No bundle mapping in the test catalog",
    "ask": "Can we borrow a catalog specialist for the pilot?",
    "se_work": "Mapped the original single-item flow",
    "next_step": "Validate the bundle mapping with synthetic orders",
    "segment": "manufacturing", "size_band": "mid-market", "need": "inventory sync",
    "commitments": [{
      "id": "pilot-01", "kind": "meeting", "summary": "Pilot walkthrough",
      "at": "2026-12-11T15:00:00Z", "end": "2026-12-11T15:30:00Z",
      "owner_email": "owner@example.test", "verified": true,
      "source_url": "https://calendar.google.com/calendar/event?eid=abc123"
    }]
  }]
}
```

Keep the deal name, next step, IDs, actual change date and check date.
Include other fields only with specific evidence. A new check does not reset
the date of an earlier change. Open membership must have been verified in
the last 48 hours. A newer CRM modification, transfer, closure or incomplete
scan can suppress the record. A fresh check of an unchanged CRM revision
keeps the record usable without another summary.

Commitments are open `meeting` or `deadline` obligations with a verified
Calendar event URL or this deal's exact HubSpot record URL. Include a known
meeting end. Exclude covered, cancelled or completed work. Calendar evidence
expires after 48 hours, independently of CRM checks. An optional `backup`
object requires `name`, same-domain `email`, Calendar `source_url`, `checked_at`
within four hours and explicit `available`, `eligible` and `verified` flags
all true. Never infer eligibility from a calendar opening.

## One useful example

An optional `wins` array uses the same envelope. Include a win only when an
existing approved review has independently confirmed the original CRM outcome,
specific customer response, current access and internal reuse permission for
a synthetic demo. An accessible link or a closed deal alone proves neither
resonance nor permission. Never add a new Gong, Glean, Slack or Drive search.
Use a generic title and a short, anonymized lesson. Only when an actual buyer reaction is verified, supply `buyer_feedback_verified: true` and `buyer_response` of `liked` or `disliked`. State what worked or missed in the lesson. Never infer sentiment from a win. Only the assigned IC's explicit private preview can show it inside existing deal prep. Exclude customer data,
recordings, transcripts, private channels, credentials and link tokens.

```json
{
  "deal_id": "321", "verified": true, "closed_won": true,
  "reuse_approved": true, "access_verified": true, "customer_validated": true,
  "checked_at": "2026-12-10T15:00:00Z", "won_at": "2026-12-04T12:00:00Z",
  "segment": "manufacturing", "size_band": "mid-market", "need": "inventory sync",
  "title": "Synthetic inventory demo",
  "lesson": "The customer confirmed that the pilot correctly reconciled bundled items.",
  "artifact_url": "https://docs.google.com/presentation/d/demo123/edit",
  "source_url": "https://app.hubspot.com/contacts/32/record/0-3/321"
}
```

Only the latest verified win from the last 90 days with access checked within
14 days can appear inline. Industry, size band (`small-business`, `mid-market`
or `enterprise`) and a specific technical need must match exactly. Use only
canonical Google Docs, Sheets, Slides or Drive file links. Missing evidence
or disabled demo prep keeps the suggestion hidden. Never present an example
as a guarantee or send it outside the team.

For lost access, a closed assignment or withdrawn permission, send a row with
`deal_id`, `verified: true`, `withdrawn: true` and a fresh `checked_at` under
the appropriate array. Send revocations separately from unverified new work.
Each batch accepts up to 60 rows per array, 24 commitments per deal and
250,000 bytes total. The merged record stays in `workspace/personal/deal-dossiers.json`.

Only for an enabled [local pilot](SIGNAL-PILOT.md), attach [buyer criteria](SIGNAL-PILOT.md#technical-criteria) to the current deal revision during the daily review.

A CRM assignment scan may confirm ownership without checking the buyer's latest decision. After 48 hours without refreshed evidence, suppress prep advice and reusable demos while retaining verified work and obligations. Use explicit corrections such as `blocker_resolved`, `demo_declined`, `technical_accepted`, `scope_changed` and `contradicted`. Preserve a required conversation separately. Exclude a backup who has declined or has a verified conflict. Never infer permission to reassign.
