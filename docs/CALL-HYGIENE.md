# Call logging and deal hygiene

Run only when the relevant workflow is enabled in workspace/profile.json and its required sources are approved. Report skipped or inaccessible sources without silently expanding scope.
## Establish the evidence

Verify the current user’s CRM owner ID and current ownership at write time. Match the held meeting to the correct deal using account, rep, stakeholders, timing and the actual call context. Ambiguous matches stay pending. Do not manufacture calls for invitations, portal builds, general team meetings or activity counts.

Use the calendar occurrence’s exact start when available; otherwise use the recorded meeting start and label the fallback. Interpret timezone-less notes in the verified user timezone, not automatically as UTC. Deduplicate by source meeting ID and existing deal timeline before attempting a save. Keep a local attempt ledger with intent, source, target, result and readback so an uncertain request is not retried blindly.

## Preserve the source and save correctly

Follow [CALL-NOTES.md](CALL-NOTES.md). Preserve the complete original summary/transcript and exact clocks privately, then publish 1 to 6 source-grounded natural sentences or brief parallel points in the CALL body, usually 3 to 6 when warranted and never padded. Remove speaker/person markup, UUID headers, filler and operational bookkeeping. Keep material uncertainty and accepted next steps faithful. One useful original link is optional. This supersedes older verbatim-paste defaults; no new write authority is granted.

Use a customer-facing call type for customer discovery, technical calls or demos, and the proper internal prep/team-sync type for internal deal work. Resolve valid option values from the connected portal, not a guessed enumeration.

For local counts, use `app/call_metrics.py` on actual saved native activity types: the `Internal - ` family includes partner calls, while `Internal - Custom Demo Build` remains a separate build. Keep completed customer-facing families separate, and retain blank/unknown types as unclassified. Count the complete paginated current-user, current-month inventory. These logged-record counts never establish attendance, customer acceptance or official scorecard credit.

For HubSpot use the matched deal activity timeline: Activities → Calls → Log Call, or a native tool that can prove the equivalent saved CALL association. Do not use a standalone review index as evidence of saving to the deal. After a permitted save, read back the call ID, associated deal, owner, start time, type and body on that deal’s timeline. A draft or submit click is not completion. If the result is uncertain, inspect the existing timeline before retrying.

An AE may bring the SE into a held customer call before a formal SE assignment.
The current assigned-deal roster must not filter the approved recording inventory
or matched-call reconciliation. Verify the actual participants, deal and purpose,
then review the matched deal's notes, Tech Win and SE status even when the CALL
already exists. Record an evidenced no-change decision or a specific pending
permission/source gap for each field. A saved CALL alone is not full reconciliation.
This grants no SE assignment, status change or other CRM write; honor the user's
existing field permissions and do not displace another SE.

## SE status, Tech Win and notes

These require separate applicable permission. Discover the new user’s exact property names, option definitions and manager/team rules. Suggested semantics to verify:

- Active: concrete current or scheduled SE work and a clear next step.
- Tracking: credible likely support with a review/re-engagement trigger.
- Completed: SE support is finished or no clear SE next step remains, with evidence and a reason. The sales deal can still be open.
- Tech Win: capture explicit, scope-specific customer acceptance or remaining technical concerns. Internal preparation, a generic compliment or a checkbox cannot establish Yes. Preserve a validated scope and caveats if another scope is still under review.

Do not infer state from an old date or inaccessible source. Draft leadership-readable notes with current state, supported outcomes, next action/owner/date, technical-win path and biggest risk. Preserve useful prior notes. Keep credited revenue, Led/Assisted credit, call count, user completion and technical acceptance separate.

Record exact before/after values and source evidence for every authorized update; recheck ownership immediately before changing anything. No automatic stage, amount, owner, reassignment, message or calendar changes are part of this workflow.
# Use the user's actual capture tool

Discover and verify the user's own call-capture source during chat onboarding.
Fellow, Granola, Wispr Flow, conferencing transcripts and other tools can supply
evidence when actual access and source fidelity are verified. Do not assume one
provider or read a recorder's files merely because its app is installed. Ask how
the user captures calls when discovery is inconclusive; if they use nothing,
offer current organization-approved options without silently enabling recording.


## Deal-note quality

Follow [DEAL-NOTES.md](DEAL-NOTES.md) before any permitted SESA/CSA save.
Record substantive customer/deal progress, the SE’s actual work, risks and the
remaining path to technical acceptance/close. Keep agent logistics, channels,
bookings, checkboxes and audit receipts private. Operations-only completion
leaves CRM notes unchanged. Run `python3 scripts/check_deal_note_quality.py
--input <payload.json>` after semantic source review and before an authorized
save; verify exact native readback afterward. This gate grants no CRM authority.
