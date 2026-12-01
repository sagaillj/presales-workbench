# CALL notes that capture the conversation

This editorial policy supersedes older verbatim-summary CALL defaults in this
project. It never grants access or CRM authority to another operator. Keep the complete original summary and
available transcript in private source evidence. Publish a short, faithful recap
in the CRM CALL body. This changes editorial content, not logging permissions,
matching, activity timestamps/types, deduplication or exact saved verification.

Write 1 to 6 natural sentences or brief parallel points, usually 3 to 6 when the
content warrants. Never pad a short call to meet a minimum sentence count. Capture the meeting’s
purpose, the actual people’s contributions, supported outcomes and material
risks or limitations. Include next steps only when someone actually accepted
them; distinguish a suggestion from an agreement and a target from a promise.
An internal discussion does not establish customer acceptance. A historical
commitment remains historical and does not become a new task because a recap
was cleaned up. Do not force a sales methodology or a remaining path to close
onto a call that did not discuss one.

Use names only when identity is supported by the conversation and matching
context. Otherwise say “a colleague” or describe the unresolved fact in plain
language if it matters. Remove “Unknown speaker,” numbered speaker labels,
provider person markup, repeated filler, transcript mistakes, raw UUID headers
and agent bookkeeping. Do not turn a broken transcription into an invented
fact. Leave an uncertain detail out when immaterial; retain material uncertainty
plainly. Keep product claims as what was discussed unless independently proven.
One useful original source link is optional. No source UUIDs, local paths or
large raw source paste belongs in the customer/deal-facing prose.

Preserve the full raw source privately, exact source clocks, reviewed transcript
extent, matching/identity rationale, accepted commitment evidence and coverage
caveats. Keep activity timestamps unchanged during a body-only cleanup, including
any unresolved minute-versus-seconds precision limit. An important timing caveat
can be stated naturally if it affects understanding; the routine logging receipt
belongs in private records. Never erase earlier before/readback receipts.

Before a permitted save:

1. Read the current native CALL body and its actual original source. Save the
   exact before value and a private hash-bound source archive.
2. Draft the recap and compare every factual statement and accepted next step
   with exact speaker/time passages. Confirm actual identities without guessing.
3. Run `python3 scripts/check_call_note_quality.py --input <payload.json>`.
   The checker verifies 1–6 reviewed summary units, without padding, body/hash binding, actual
   archived excerpt/timestamp matches and known transcription/bookkeeping leaks.
   Explicit semantic review remains necessary; passing checks do not prove truth.
4. Apply only within existing authorization. Existing-body edits keep the native
   connector’s required approval gate. Verify the exact saved body and unchanged
   activity fields afterward. An uncertain submit is never a reason to duplicate
   the CALL or retry blindly.

The checker input has `call_id`, `deal_id`, `summary_units`, the exact rendered
`body`, optional `source_url`, `source_coverage`, `private_sources` with local
`path`/SHA256/`kind`, actual `call_evidence` with source path/locator/excerpt, and
explicit review fields from `call_note_quality.REQUIRED_REVIEW`. Summary units
render as one paragraph, followed by the optional source link. The helper is
read-only and grants no CRM, send, booking or source-access authority.

SESA/CSA notes remain a separate gate under [DEAL-NOTES.md](DEAL-NOTES.md).
They explain current deal state. A CALL recap records the conversation as it
happened and must not borrow later outcomes without clearly dating that context.
