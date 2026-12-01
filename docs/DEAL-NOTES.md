# Deal notes people can use

This governs proposed SESA/CSA deal notes. Deal-note upkeep is subject to the
current user’s specific CRM permission. It does not authorize external writes.

## What belongs in the CRM note

Write for a sales leader opening this deal without the audit trail. Explain the
customer's situation and why now, the relevant use case, the SE’s substantive
conversation or delivered technical work, what that established, and what still
stands between the team and technical acceptance or close. Name the actual owner
of a known next step. Use an evidenced date; omit an unknown date rather than
inventing one. Distinguish technical validation from commercial dependencies.

Use short natural sentences. A short dated update is usually enough. Where a
richer framework is useful, retain Notes / Why now and use case / Outcomes /
Tech Win / Risks and next step. Outcomes means the customer's supported result or
success measure, not an automation counter or invented baseline. Preserve useful
existing context and customer caveats. Do not bury current risks beneath repeated
historical preambles or boilerplate. Avoid a full unknown-field checklist.

Attribute actions accurately: a prepared asset is prepared, a sent answer is
sent, an acknowledged resource is received, and customer technical acceptance
requires evidence of acceptance. Workbench or an agent preparing material does
not establish that the SE delivered or validated it. Do not infer adoption,
production readiness, attendance, acceptance or close from internal preparation.

## What stays in private operations records

Channel creation/membership, welcome-message housekeeping, demo-portal generation
status, calendar bookings, draft preparation, checkboxes, logged-activity IDs,
audit receipts, native readbacks, source fingerprints and checkpoint updates
belong in the existing private ledgers and source records. They are not a reason
to append CRM prose. Keep exact evidence links there. A concise source link can
be retained in a CRM note where it helps a reader inspect the actual deal proof;
never paste machine receipts or local paths.

When a logistics action reveals a real deal fact, record that fact: for example,
'The rep confirmed no SE work is needed until the security review,' rather than
'Created a channel and asked the rep about timing.' Customer-requested Slack
integration or channel automation can itself be a genuine requirement. Do not
remove such requirements merely because they mention Slack.

An operations-only completion is reviewed and recorded locally as
`unchanged_operations_only`; do not write identical or newly redated CRM notes.
This is a completed review disposition, not missing deal work, and does not
reopen the user's completed task. If current notes contain old logistics, reread
live state and original deal evidence before proposing a cleanup. Preserve rich
technical history and immutable readback receipts. A cached note is not current
CRM proof. Do not bulk strip historical text or replace it with guessed facts.

## Required review before saving a proposed note

1. Read the current live note and latest specific conversation. State the
   substantive deal change. If there is none, leave the CRM note unchanged.
2. Check deal relevance, actor attribution, current evidence, the remaining path
   and whether acceptance is actually supported. Every factual addition needs
   original evidence. Explain missing evidence locally; do not assign a customer
   or the SE new work merely because an agent cannot find a source.
3. Save a local payload and run
   `python3 scripts/check_deal_note_quality.py --input <payload.json>`.
   A successful receipt is a content gate, not native completion or permission.
   Its hash must match the exact proposed prose. A changed draft requires a new
   review. A failed gate requires correction before saving.
4. Apply only an authorized update to that exact deal and verify exact native
   readback. Keep before/after, source/task IDs, original excerpts, review receipt
   and readback in the user’s private reconciliation ledger. Never present successful
   lint as semantic proof or successful CRM publication.

Payload example (synthetic, do not publish):

```json
{
  "deal_id": "123",
  "note": "11/30: the SE demonstrated routing with the customer. Routing met the stated requirement; integration ownership remains unresolved before technical sign-off.",
  "substantive_delta": "Routing demonstrated; integration ownership still open.",
  "deal_evidence": [{"source_url": "https://example.invalid/call/123", "excerpt": "The routing works for us, but we still need an integration owner."}],
  "review": {
    "deal_relevance": true,
    "actor_attribution": true,
    "latest_evidence": true,
    "remaining_path": true,
    "no_invented_acceptance": true
  }
}
```

The author performs the semantic review. The local checker requires that review
and evidence and catches known machine/audit phrasing; it cannot prove that a
quote supports every sentence. Never set the review fields automatically merely
to pass the checker.
