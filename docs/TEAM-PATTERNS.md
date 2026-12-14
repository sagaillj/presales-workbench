# Team strengths, friction and coaching

This is a private manager pilot. It reuses evidence already verified in approved runs. It makes no connector calls, starts no timer, sends no messages and changes no CRM fields. Capture is silent. A manager can review each qualifying pattern as one card with a proposed action and up to five original sources. No employee score or ranking is computed.

For example, if five of ten closed deals were lost and buyers identified a Data Hub limitation on four of those deals, review the four sources. Consider testing a discovery question or an objection-handling exercise. The four are a subset of the five. A product mention alone cannot support the claim that the product caused a loss.

## During an existing review

Use the local pilot only when enabled. Work within the signed-in manager's current source grants and verified direct reports. Capture changes only, including changes to older records. Use the following command from the repository root.

```sh
python3 scripts/signal_pilot.py capture workspace/personal/pilot-delta.json
```

Include a `patterns` section. Here is a synthetic example of an incremental first observation. It produces no card and no rate.

```json
{
  "patterns": {
    "owner_email": "owner@example.test",
    "role": "manager",
    "portal_id": "32",
    "crm_account": {
      "accountId": 32,
      "userInformation": {"ownerId": 10, "email": "owner@example.test"}
    },
    "checked_at": "2026-12-13T19:30:00Z",
    "coverage": "verified",
    "deals": [{
      "deal_id": "123",
      "member": "alex",
      "se_owner_id": "11",
      "outcome": "lost",
      "closed_at": "2026-12-13T18:00:00Z",
      "source_url": "https://app.hubspot.com/contacts/32/record/0-3/123",
      "verified": true
    }],
    "themes": [{
      "id": "datahub-mapping",
      "scope": "team",
      "kind": "friction",
      "category": "product",
      "title": "Data Hub mapping gaps",
      "action": "Test a field mapping checklist in the next discovery.",
      "examples": [{
        "deal_id": "123",
        "member": "alex",
        "at": "2026-12-10T18:20:00Z",
        "source_url": "https://app.hubspot.com/contacts/32/record/0-3/123",
        "observation": "The buyer needed order line mappings that the connector did not support.",
        "verified": true,
        "attributed": true,
        "customer_barrier": true,
        "buyer_verified": true
      }]
    }]
  }
}
```

- Copy `crm_account` identity fields from the verified HubSpot account receipt. Bind each changed deal to its authorized roster ID and verified SE owner ID. Use the actual timezone-aware read time, within the last day, and strictly advance it. Identical latest packets are safe to replay.
- Include the current complete fields for each changed deal. Use `open`, `won`, `lost` or `withdrawn`. Include `closed_at` for closed deals. A transfer or removal withdraws earlier examples for that deal. For a transfer out of scope, supply the last authorized binding with `withdrawn`. Never inspect the new owner's private work.
- Omit `technical` when the buyer's decision is unknown. A demo, internal assessment, CRM stage or generic verification flag alone cannot establish buyer acceptance. Use the closed-deal decision contract below only when the CRM records the buyer's actual decision.
- Give a stable ID and title to each precise pattern. Choose `strength`, `friction` or `stop` and one category from `product`, `pricing`, `process`, `enablement`, `rep`, `se`. Explain the specific behavior and propose one reversible next step. For `stop`, verify duplicative work on each example and supply `rework_verified: true`. Never recommend dropping a required step based on silence, low usage or a loss alone.
- Team patterns require at least two different reports. For a private SE coaching card use `scope: "individual"`, `category: "se"` and the exact `member` ID. Weekly QCI must be enabled. Rep observations are team themes only. Describe observable behavior without judging intent.
- Each card needs three corroborating examples on different deals with distinct sources and distinct observations. Paraphrase the concrete fact in at most 280 characters. Omit names, message bodies, private notes, DMs, transcripts, unrelated customer information and speculative conclusions. The reviewer verifies relevance, attribution and access. Local checks cannot establish what a source actually says.
- Rep and SE behavior requires direct proof. Use an approved public Slack permalink with the verified `workspace`, `public_channel: true` and either `thread_root: true` or the canonical reply's `thread_ts` query. Alternatively, use an already authorized `https://app.gong.io/call?id=...` reference with `customer_call: true`, `speaker_verified: true` and an integer `offset_seconds`. A thread or call counts once even with several excerpts. Other categories also accept the exact HubSpot record link.
- Mark `customer_barrier` and `buyer_verified` true only for an explicit buyer objection documented on the CRM record or customer call. These examples follow the lost deal's local close date. Other examples follow observation time. Slack mentions never become buyer objections.
- Correct one example by its deal ID within the same theme. To retract, send `{"deal_id":"123","verified":true,"withdrawn":true}` in that theme's examples. To withdraw the theme, send `{"id":"datahub-mapping","verified":true,"withdrawn":true}` instead of its usual fields. Keep separate IDs for different claims.

## Closed technical decisions

Recheck the buyer's latest requirements, changed expectations and withdrawals before using a decision. Set `latest_context_checked` only after that check. Use the explicit CRM decision time at or before close and the exact deal URL. For acceptance, independently verify the full required count, then include one distinct entry for every buyer-required criterion. Its decision must have been recorded by the time of overall acceptance. Reuse existing verified criteria without copying evidence text.

```json
{
  "state": "accepted", "verified": true, "buyer_verified": true,
  "decision_by": "buyer", "decision_basis": "recorded_buyer_decision",
  "latest_context_checked": true, "acceptance_explicit": true,
  "at": "2026-12-12T17:00:00Z",
  "source_url": "https://app.hubspot.com/contacts/32/record/0-3/123",
  "all_required_criteria_accepted": true, "required_count": 1,
  "criteria": [{
    "id": "mapping", "required_by_buyer": true, "verified": true,
    "state": "accepted", "buyer_confirmed": true, "acceptance_explicit": true,
    "decision_by": "buyer", "decision_basis": "recorded_buyer_decision",
    "at": "2026-12-12T16:00:00Z",
    "source_url": "https://app.hubspot.com/contacts/32/record/0-3/123"
  }]
}
```

For a documented rejection use `state: "declined"` and `decline_explicit: true` with the same buyer, time, source, verification and latest-context fields. Omit the acceptance flags, required count and criteria. Never infer a rejection from a commercial loss. With scorecard reconciliation disabled, omit the technical section and inventory. With weekly QCI disabled omit all SE coaching themes.

## When totals are trustworthy

Include `inventory` only when the existing manager review establishes the entire closed cohort. Supply inclusive local dates and enumerate all verified direct reports and all closed deal IDs, including wins and deals without a theme.

```json
{"start":"2026-12-01","end":"2026-12-13","members":["alex","blair"],"closed_ids":["123","456"],"expected_count":2,"total":2,"complete":true}
```

Supply `expected_count` from the independent CRM distinct closed-deal count for this roster and date range. Counting the supplied list cannot certify completeness. All IDs must be distinct and the source `total`, if supplied, must agree. Reject unfinished pagination, truncation or contradictory coverage. Use the verified schedule time zone or, if unverified, the organization time zone.

Use `coverage: "partial"` and omit inventory on missing pages or failed checks. This suppresses cards and clears prior coverage. A verified delta without a complete period inventory can support independently documented examples but leaves cohort figures unavailable. Today's inventory is provisional until a later receipt covers the rest of the day. Recertify yesterday and today together on the next run. A corrected close date can invalidate an older inventory. Recertify the affected dates before citing totals.

The summary accepts `month`, `quarter`, `year`, their `previous-` variants or explicit `YYYY-MM`, `YYYY-Qn` and `YYYY`. Compare like periods with verified coverage and similar deal mix. The loss rate is lost divided by all won and lost deals. Zero closed deals gives an undefined rate. Separate accepted-then-won, accepted-then-lost and unknown technical decisions. Never sum themes to obtain distinct deals.

The cache stays under `workspace/leadership/team-patterns/` and is bound to the verified manager, portal, roster, source grants and time zone. Changes to access or scope can hide prior evidence. A review older than seven days is unavailable. No source, observation, action, free-text label, custom ID or personal detail belongs in an organization-wide export.

Run `python3 scripts/test_team_patterns.py` for the offline synthetic checks.
