# Local signal pilot

## During an existing daily review

Only continue with a verified personal profile, accepted current terms and an existing approved daily run. Eligible installations start silently. Respect saved local choices, including Off. `python3 scripts/signal_pilot.py status` must return `silent` or `preview`. Never change that selection for them. Reuse only verified evidence already processed under current feature, module and account permissions. No extra reads, agents, model calls, messages, assignments or CRM writes. Skip lanes without changes.

- For closed changes, compare eligible CRM IDs to authorized [Hex detail](HEX-RECONCILIATION.md) after posting lag. Carry forward still-current exceptions. When an attempted check lacks current detail, submit the scoped incomplete receipt. Do not infer credit from scorecard totals.
- For an open deal, update the verified [dossier](DEAL-DOSSIERS.md) first. Use **Technical criteria** below only when evidence changes or a newly verified current revision needs confirmation.
- For a verified manager, capture changed [team patterns](TEAM-PATTERNS.md), withdrawals and current inventory coverage. Recheck ownership, attribution and contrary evidence. Never use private employee material or reuse a shared quote as a second example.
- Only if status also returns `activity: true`, reuse complete approved primary calendar dates for [workdays](USAGE-SIGNALS.md#calendar-evidence). An absence reason never belongs in these inputs.

Use just the applicable sections of the linked contracts. Before proposing an action, check later replies, revised scope, ownership and contrary examples. If the evidence supports only the fact, withhold the action. Generate repeated fields, IDs and counts locally from verified structured results. Never copy a full source inventory into a prompt. Combine applicable keys in a unique private JSON file of at most 3 MB, for example `workspace/personal/pilot-delta.json`. Submit once per change set.

```sh
python3 scripts/signal_pilot.py capture workspace/personal/pilot-delta.json
```

Review the returned counts and gaps. A rejected lane does not roll back accepted lanes. Retry only corrected evidence. If reliable coverage is lost, submit a newer scoped partial receipt where permitted. Never silently substitute an old success or change the required closeout result. Stop here unless working on technical criteria.

## Technical criteria

Both editions use exact HubSpot deal URLs, current SE ownership and the current open CRM revision. Each changed row replaces that deal's full list of buyer requirements. Check the count against the current buyer decision record. Keep stable IDs. A working build, a demonstration and an internal opinion cannot establish buyer acceptance. Preserve the difference between a technical outcome and a commercial close.

```json
{
  "technical": {
    "owner_email": "owner@example.test", "role": "ic", "portal_id": "32",
    "deals": [{
      "deal_id": "123", "se_owner_id": "10", "coverage": "verified",
      "crm_modified_at": "2026-12-11T15:06:00Z", "checked_at": "2026-12-11T15:09:00Z",
      "latest_context_checked": true, "required_count": 2,
      "criteria": [
        {
          "id": "split-order", "requirement": "Orders must sync to both warehouses",
          "verified": true, "required_by_buyer": true, "state": "blocked",
          "at": "2026-12-11T15:02:00Z",
          "evidence": "The buyer needs both warehouses to see the same order.",
          "source_url": "https://app.hubspot.com/contacts/32/record/0-3/123",
          "next_test": "Run a split shipment and compare stock at both locations."
        },
        {
          "id": "catalog", "requirement": "Import historical SKUs",
          "verified": true, "required_by_buyer": true, "state": "accepted",
          "buyer_confirmed": true, "decision_by": "buyer", "acceptance_explicit": true,
          "decision_basis": "recorded_buyer_decision", "at": "2026-12-11T15:04:00Z",
          "evidence": "The buyer approved the historical catalog import.",
          "source_url": "https://app.hubspot.com/contacts/32/record/0-3/123"
        }
      ]
    }]
  }
}
```

Synthetic example. Use verified offset-aware clocks and the actual edition. `blocked`, `open` and `demonstrated` should have a concrete next test. If there is no reliable next test, leave it empty. Keep the verified criterion visible. Explicitly disputed acceptance makes the checklist incomplete. An explicit buyer decision requires the exact CRM record, a direct authorized Gmail reply (`direct_reply`) or an approved Gong recording of a held call (`held_call`). Slack needs the verified workspace ID in `workspace` and a native message link and cannot establish acceptance. No new connector is implied. Keep evidence short and factual. Use at most 60 changed deals with up to 30 criteria each.

For contradictory or incomplete evidence submit the same deal and owner identifiers, CRM revision, a newer check time and `coverage: "partial"`. Omit criteria. This retires its visible checklist. Older updates, repeated criteria, stale ownership, changed CRM revisions or checks over 48 hours old cannot produce current guidance. A rejected input has no effect on an older valid record. The adapter validates structure, identity and clocks. It cannot authenticate an invented receipt.

## Preview and controls

Verified managers can open **Internal Work → Shared insights** and enable sharing with the HubSpot Google Sheet and the exact tab assigned to them. Use one tab per manager and the existing report headers in row 5. The first seven rows are reserved. An approved daily review sends timestamped counts from its verified pilot evidence using the signed-in Work connector. Partial runs are labeled. Each tab has one fixed row per Eastern calendar day, preserving a prior row on a conflict. The settings show the last write status and include **Pause sharing**.

Share the workbook and tab assignments internally. The feature requires existing approved review and connector access. New installations start with sharing off. The public installer contains no internal Sheet URL or manager assignments.

Open **My Profile → Workbench Usage → Local signal pilot** in the verified personal edition. Existing verified recurring daily approval starts **Collect silently** on a fresh profile. Without that approval or after an account switch the default is **Off**. **Collect silently** accepts approved local deltas with no work or coaching cards. **Show local preview** reveals qualified evidence in existing views. Optional focused-time estimates require their own unchecked choice. Team example sharing defaults off. Only the verified maintainer sees a [weekly review](WEEKLY-REVIEW.md) in Internal Work. Enrolled volunteers can separately opt in to sharing structured examples. Turning off stops new collection and retains existing local records. Re-enabling active time begins a new measurement period.

- **Pipeline and deal prep** show the next unresolved buyer requirement, its test and linked evidence. A canceled need retires when the next verified complete list replaces it. No separate deal task, call interruption or Zoom change.
- **Metrics** displays exceptions for the owner or manager's authorized reports. A manager's team view adds strengths, friction and avoidable work. Choose the current or previous month, quarter or year. **Coaching** scopes examples to the selected direct report. Team coaching shows team patterns.
- **Workbench Usage** shows the owner's own six weeks of reliability and eligible activity. No authentication event exists in the local UI. Sessions approximate visits. No manager can browse other installations through this endpoint.
- In **Show local preview** only, for an explicit local leadership summary run `python3 scripts/signal_pilot.py leadership --period quarter`. A verified period and at least three distinct contributors per team theme are required. The result contains counts by fixed category and kind. It excludes narrative, identities, source links and customer details. Never combine these counts as unique deal totals.

The pilot has no additional schedule. Local files live under the private workspace. Staged receipts can contain sensitive sources. Keep them out of Git, exports, shared folders and diagnostic submissions. Existing required usage reporting is unchanged. Read the [leadership review](LEADERSHIP-REVIEW.md) before any rollout.
