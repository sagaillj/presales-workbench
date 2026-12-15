# Reconcile local polling with the daily review

Use [Scheduling](SCHEDULING.md) for consent, work hours, existing native jobs
and CRM polling. The local checks require an awake Workbench. On authorized
weekdays, the 09:00 through 16:00 local hours include Slack every five minutes
through 16:55 and the other enabled hourly reads at the hour. The first
available tick can catch up within an approved hour. A missed tick leaves work
for the next eligible poll or daily review. Do not add a second light job.
These reads grant no permission to send, book, log CALLs or change CRM.

## Before reading

1. Verify the current account, edition, source grants, configured Slack
   workspace and scope. Check active writers. Never read another user's
   handoff. Use the existing daily path if there is no matching local handoff.
2. Read the private `workspace/personal/communications-pending.json`. Compare
   `owner_email`, `edition`, `scopes` and the current approved sources. Each
   window has a source, lane, epoch-second bounds, `staged_through` and state.
   Each pending item has source, ID, version and state. Review both `pending`
   and `daily`. The latter may already have a local effect from an interrupted
   turn. Verify the exact saved task before acting.
3. Read matching `hourly-comms/YYYY-MM-DD/HHMM.json`, `slack-polls/YYYY-MM-DD/HHMM.json`
   and their linked decision receipts as needed. Compare each source's actual
   windows with the prior daily checkpoint. Cover any earlier gap separately.
   A discovery cutoff proves staged search results only. It supplies neither a
   full review checkpoint nor proof of an action. A scope change, failed
   identity check, absent receipt or partial page requires explicit recovery.
   Preserve earlier good evidence and unresolved work.

The private SQLite journal commits each validated page with its continuation
and candidates. Keep provider tokens bound to the original query and fixed
cutoff. Never edit the database, pending file or cursor by hand. New streams
start with a bounded lookback. The daily review owns older coverage.

## Gmail

Use the exact approved scope. The local worker searches inbox and sent mail.
Rules can archive or route mail outside those labels. Preserve any broader
already authorized daily scope independently. Never infer authorization to
widen the mailbox search.

For the same scope use the last contiguous staged cutoff as the next lower
bound, including after missed hours. Fix an exclusive upper bound before
reading. Use whole UTC epoch seconds, a one-second lower-bound guard for
provider precision, and deduplicate by exact message ID. Follow every
continuation even on empty pages. The worker requests up to eight pages of 100
IDs per pass. Resolve open commitments, sent replies and latest exact thread
state even when the current inventory is quiet. A changed label, ambiguous
answer or missing ID needs reconciliation. Keep gaps open.

## Slack

Direct and group DMs have independent page budgets. The five-minute check
follows group-DM continuations and splits a capped time window when needed.
Exact conversation and message IDs deduplicate overlapping window results.
A remaining gap stays partial. On upgrade, hourly polling resumes each DM lane
from the last fully staged combined boundary with a fresh query cursor. Keep
Slack reads on the connector so polling leaves unread markers alone.

Keep `workspace/personal/slack-channel-inventory.json` private. Use a verified
current map with `owner_email`, `verified: true`, optional matching `owner_id`,
`workspace_id` and `edition`, plus an `items` object keyed by stable record ID.
Each item needs an exact `channel_id` and `status: "channel_verified"` or both
`association_verified` and `membership_verified` true. A verified empty map is
explicit. Missing or conflicting scope is a gap. Refresh it only from approved
membership and association evidence.

Each local pass checks indexed DMs, group DMs and tags, plus one rotating
group of up to 16 mapped channels. Each lane can read up to three pages of 20.
Unfinished pages retain their original bounds. Read skipped groups from
their own cutoffs. A search version identifies a returned observation.
It cannot prove unchanged edits, deletions, attachments or replies.

At daily closeout follow [Slack read plan](SLACK-READ-PLAN.md) and
[unread preservation](SLACK-UNREAD-PRESERVATION.md). Reconcile exact message
IDs and revisions, current channel membership, unresolved older roots, new
replies, edits, removals, full bodies and required media. Keep contradictions
until an exact source check resolves them. For the
[IC scan](DAILY-CLOSEOUT.md#individual-contributor-slack-intake), reuse the
same output path, account, scope and fixed bounds to resume saved pages.
Use a fresh cutoff for the final delta. A terminal page alone cannot settle
a decision. Manager coaching and private team evidence stay in manager scope.

## Acknowledge decisions after verified daily readback

Save private evidence under `reports/RUN/` in the installation or private
folder. Verify exact source, decision, owner, latest response and saved
outcome. Hash the actual saved proof file using SHA-256. In a separate
`reports/RUN/communications-ack.json`, use the current run ID, matching
lowercase email, edition (`ic` or `manager`) and exact pending versions.

```json
{
  "owner_email": "owner@example.test",
  "edition": "ic",
  "run_id": "RUN",
  "verified_readback": true,
  "decisions": [
    {
      "source": "slack",
      "id": "EXACT_PENDING_ID",
      "version": "EXACT_PENDING_VERSION",
      "decision": "no_action",
      "evidence": "reports/RUN/decision.json",
      "proof_sha256": "SHA256_OF_DECISION_FILE"
    }
  ]
}
```

Use `gmail` or `slack` and `actionable` or `no_action`. Omit unresolved entries.
For a complete Gmail interval only, optionally add a top-level
`gmail_cutoff` object with `evidence` and `proof_sha256`. Its evidence JSON
must contain the matching `owner_email`, `edition`, `run_id`, `source: "gmail"`,
`scope` copied from `scopes.gmail`, integer `after` equal to the last checked
`inbox_sent` staged cutoff, integer `before` equal to the new exclusive end,
and the actual `query` in the form
`after:<after minus one> before:<before> (in:inbox OR in:sent)`.
Include positive integer `pages`, `next_page_token: null`, the full unique
`message_ids` array, `complete: true` and `verified_readback: true`.
A cutoff requires every staged Gmail item settled and all returned IDs
reviewed. Use `decisions: []` for a cutoff alone. Skip the cutoff on any gap.

From the installation, run only for actual verified outcomes.

```sh
python3 scripts/communications_ack.py --folder workspace/personal --receipt reports/RUN/communications-ack.json
```

Read back the new manifest. Verify the exact acknowledged IDs are absent,
unresolved IDs remain and only a proven Gmail interval advanced. A stale
version, changed grant or conflicting writer requires reconciliation before
retry. The helper validates local evidence and scope. It performs no provider
reads or writes and cannot certify the contents of a human or model decision.
Keep the existing daily import, final delta and full-coverage gates.
