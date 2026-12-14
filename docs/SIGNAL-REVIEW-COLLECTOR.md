# Optional private review collector

The [in-app check-in](FEEDBACK.md) sends feedback to Apps Script, which records it in Google Forms. [Usage reporting](OPERATIONS.md#required-automatic-aggregate-reporting) has separate storage. The review route can share the same Apps Script deployment. It needs its own restricted Form, separate participant consent, and a private read credential. Shipping the starter does not configure or activate this route.

## Private deployment checklist

1. Obtain approval for the destination, who can participate, who reviews, how long responses are kept and how to request removal. Review the additional disclosure before opting in. Existing usage acceptance, a survey response and silent mode alone give no permission to send examples.
2. Create a separate private Google Form with just one **Paragraph** item titled exactly **Workbench signal review v1**. Disable email collection, response edits and published response summaries. Turn off **Limit to 1 response** because [Apps Script cannot submit with this setting enabled](https://developers.google.com/apps-script/reference/forms/form#hasLimitOneResponsePerUser()). Restrict Form and script access to approved maintainers. Keep the respondent URL private. Do not link a spreadsheet or enable notifications. The route does not need a public form link.
3. In the approved Apps Script project, add [SignalReview.gs](../scripts/feedback-collector/SignalReview.gs). Keep the private project's current handlers and existing reporting configuration. Add the dispatch below in the existing POST handler after the request size guard and JSON decoding, before legacy validation, logging or acquiring a lock. The [starter example](../scripts/feedback-collector/Code.gs) already includes it. Do not replace the private combined service with the feedback-only starter.

   ```js
   if (packet && packet.route === 'signal_review') return wbSignalReview_(packet);
   ```

4. Set these **Script Properties** through the private project's settings. Keep all three keys distinct, independently generated and confidential. Use at least 32 random bytes per key encoded as unpadded base64url. Do not put keys or IDs in public files, URL parameters, client-side JavaScript or logs.

   | Property | Purpose |
   | --- | --- |
   | `WB_REVIEW_FORM_ID` | The new Form's editor ID |
   | `WB_REVIEW_SUBMIT_KEY` | Write-only enrollment credential for approved participants |
   | `WB_REVIEW_PULL_KEY` | Read credential for the designated reviewer's installation only |
   | `WB_REVIEW_SIGNING_KEY` | Server-only key to detect edited or manually inserted responses |
   | `WB_REVIEW_ENABLED` | Set to `true` only for the approved pilot |

5. Verify the existing deployment's access policy and exact HTTPS destination before granting access. Confirm that none of the private handlers logs request bodies or exposes Script Properties. Exercise the receipt and retrieval paths against a separate approved test Form with synthetic examples first. Check that replaying the same IDs stores only one copy, the participant credential cannot read responses, and ordinary feedback and usage still work.
6. Verify the approved Form ID against its editor URL. Check the **Responses** tab for a linked spreadsheet before activation and after any sharing change. This is a manual check. Stop if responses go anywhere outside the restricted Form. Promote the tested route only after verification. Enroll the selected installations privately. Verify a separate explicit opt-in on each sender.

Use a private terminal in the installation directory. Run `python3 scripts/weekly_review.py enroll submit` on an approved participant's installation or `python3 scripts/weekly_review.py enroll pull` on the designated maintainer's installation. Enter only that role's key at the hidden prompt. Keep it out of command arguments, chat and shared files. The signing key stays in Apps Script. Enrollment alone leaves participant sharing off. Confirm the local state with `python3 scripts/weekly_review.py status`.

## Data and behavior

An authenticated `submit` POST accepts one to five examples. Each contains a random ID, role, source-local Monday, release version and strictly typed facts. A technical example has criterion counts. A credit check has a deal outcome and a match flag. Team patterns are manager-only and use fixed categories, a capped support count and exception and conflict flags. The Form stores canonical signed batches. Keys, names, source links, quotations, task text and customer identifiers are excluded. Submission timestamps, roles and rare combinations can still identify a small team. Restrict access accordingly.

The service verifies the stored response before acknowledging its exact IDs. After an uncertain save, repeat only the original examples and IDs. A conflicting reuse fails. The collector allows up to 200 new batches per UTC day across the pilot. A private `pull` POST reads a single week in pages of up to 100 examples. Workbench follows the cursor for up to five pages. If more than 500 examples arrive in a week, the client treats the refresh as incomplete and discards the partial result. The public GET route never returns review examples.

Valid source Mondays range from 15 days before through one day after the UTC date to accommodate local time zones. The collector scans a bounded response window and verifies signatures before use. Stored responses remain until the approved maintainer removes them.

The signature verifies that the configured relay recorded the batch. It cannot prove the underlying facts, identify a participant or reconstruct the original wording. Shared enrollment keys grant submission access to any holder. Keep the pilot small, revoke or rotate the write key when participation changes and rotate the read key if reviewer access changes. Treat invalid records, mismatched signing keys and unavailable sources as coverage gaps. Never count a failed retrieval as zero findings.

## Pause and verification

Set `WB_REVIEW_ENABLED` to `false` to stop both review routes while leaving other reporting unchanged. Review the affected Form and the existing signing key before resuming. A signing key change invalidates earlier signatures. Use a separate approved Form for a fresh signing key, preserve prior records under the agreed policy and reconcile pending sends before re-enrollment. Do not switch a running cohort to a new destination without fresh approval.

Run the offline tests from the repository root with `node --test scripts/test_feedback_collector.cjs scripts/test_signal_review_collector.cjs`. They simulate Forms, locking, receipt failures and pagination. They do not contact Google or verify a live deployment.
