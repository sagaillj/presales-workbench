# Check closed deals for missing Hex credit

Use this pilot alongside an already approved review. It makes no connector calls, adds no schedule, sends no messages and changes neither system. It compares only the submitted closed deals. A result means the exact HubSpot deal ID is absent in the official detail for that SE and month. Verify the assignment and Hex filters before asking for a correction. Never change credited revenue, QCI or a performance rating based on an absence.

## Evidence required

- Use the active personal profile, its accepted terms, recurring HubSpot and Hex approvals, daily closeout, deal context and scorecard settings. Verify the active HubSpot account with the existing user-details receipt. The IC can compare only their own SE owner ID. Managers need team read access and a current direct report with a unique verified owner ID and work email.
- Use the latest native deal read. Map the configured **SE owner property**, actual closed state, won or lost outcome, close timestamp and latest modification. Verify eligibility under the official credit rules for that person and period. A deal owner, a demo invite or a contribution note alone cannot establish eligibility.
- The existing IC scorecard and manager Hex metrics contain aggregates. They cannot establish a missing row. This pilot requires a separately verified, authorized **deal-level** detail view. Confirm the signed-in account, portal, subject, close month, reporting time zone and eligible outcomes. Supply all unique deal IDs in scope, the independently verified distinct count, a clean report link and the official posting cutoff. An explicit verified zero count is valid. Partial pages, filtered samples and inferred zeros are insufficient.
- `credit_ready_through` is the latest CRM change time that the report guarantees it has processed, **including any posting lag**. Do not substitute the time you opened Hex. Both close time and the latest edit must fall at or before the cutoff. A loss qualifies only if the specific report covers losses. Unknown rules, unconfirmed cutoffs, missing detail and delayed reporting are coverage gaps.
- The local adapter checks consistency and scope. It cannot authenticate a fabricated JSON export. Submit evidence only from the approved review. If the detail view or its cutoff is unavailable, use the incomplete receipt below. Do not widen scope to find it.

## Private capture

Place the section below alongside any other pilot sections in `workspace/personal/pilot-delta.json`. Run `python3 scripts/signal_pilot.py capture workspace/personal/pilot-delta.json` from the checkout. This illustrative data is synthetic and expires. Use the actual source clocks with UTC offsets. Keep source files private.

```json
{
  "credit": {
    "owner_email": "owner@example.test", "role": "ic", "portal_id": "32",
    "checked_at": "2026-12-13T15:00:00Z", "coverage": "verified",
    "crm_account": {"accountId": 32, "userInformation": {"email": "owner@example.test", "ownerId": 10}},
    "reports": [{
      "member": "self", "subject_email": "owner@example.test", "se_owner_id": "10",
      "period": "2026-12", "timezone": "America/New_York", "coverage": "verified",
      "deals": [{
        "deal_id": "123", "name": "Example", "se_owner_id": "10",
        "source_url": "https://app.hubspot.com/contacts/32/record/0-3/123",
        "checked_at": "2026-12-13T14:55:00Z", "changed_at": "2026-12-09T16:00:00Z",
        "closed_at": "2026-12-09T15:00:00Z", "outcome": "won", "eligible": true, "verified": true
      }],
      "hex": {
        "account_email": "owner@example.test", "portal_id": "32",
        "subject_email": "owner@example.test", "period": "2026-12",
        "source_url": "https://app.hex.tech/workspace/report",
        "verified": true, "complete": true, "observed_at": "2026-12-13T14:58:00Z",
        "credit_ready_through": "2026-12-12T00:00:00Z",
        "outcomes": ["won"], "expected_count": 1, "deal_ids": ["456"]
      }
    }]
  }
}
```

For managers use `role: "manager"`, the manager's signed-in accounts and one report per verified roster member and month. Use the roster key in `member`, the report's email as both subject fields and their SE ID throughout that report. Supply `hex.source_revision` if a Hex revision is configured.

Each credit section replaces the current comparison set. Include any still-relevant exceptions alongside changes. Use at most 128 reports, 5,000 distinct CRM candidates and 10,000 unique Hex deal IDs per report. Do not truncate a report to fit. Fresh matches, reopened deals and withdrawals retire findings. Existing open pipeline evidence can suppress a superseded case. Active flags expire after 48 hours and disappear when verified access or scope changes. A new alert after a retired finding needs fresh checks of both sources. The local comparison cache retains flags and scope hashes, without the submitted report inventories. The input file remains private and separate.

A failed attempt should retire the previous findings. Submit a newer scoped receipt with `partial`, `delayed` or `unavailable` as appropriate. For an isolated missing owner-month use a report with just `member`, `period` and that coverage value alongside other verified reports.

```json
{
  "credit": {
    "owner_email": "owner@example.test", "role": "ic", "portal_id": "32",
    "checked_at": "2026-12-13T16:00:00Z", "coverage": "unavailable"
  }
}
```

The command reports status, number of eligible comparisons and number flagged. An empty or partial result cannot establish that all closed deals received credit. Verify offline with `python3 scripts/test_hex_reconciliation.py`.
