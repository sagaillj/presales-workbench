# Weekly QCI template

Status: not installed. Suggested cadence: Friday at 6:00 PM in the verified user timezone, after checking the daily closeout. Reuse an existing weekly task when appropriate.

## Prompt

Check the owner's private `workspace/personal/hourly-qci-evidence.json` for specific
feedback, goal progress and contributions already staged by existing checks. Verify source
and goal links, then reuse the relevant evidence. In Manager Edition the
manager's own QCI uses their own goals and feedback. Direct-report 1:1 notes
stay private to the authorized manager.

Use `python3 app/qci_review.py capture workspace/personal/private-delta.json` for changed evidence only and `python3 app/qci_review.py weekly YYYY-MM-DD` to verify and index the private packet. Use its returned evidence path for the feature receipt. Keep private contributions and owner drafts out of shared views.

Use the presales-weekly-qci skill in this project and docs/QCI.md. Read the current user’s verified profile, manager, actual quarterly goals, prior weekly packet and latest closeout. Review the accessible held-call inventory and source-linked feedback through the real cutoff. Separate observed behavior from reports, recommendations and unreviewed material. Link coaching to a later eligible call and any supported result. Save a concise weekly packet and index under the personal workspace, update the Coaching view, and prepare one unsent update for the verified current manager. Preserve manual additions, source coverage, fingerprints and completed decisions. No extra model runs, schedules, messages, uploads or CRM changes are authorized by this review. Report meaningful highlights, gaps and next-call practices without inventing consistency, ratings, adoption, saved time or revenue lift.

For the manager draft, follow docs/ACTION-CARDS.md and docs/DATA-CONTRACT.md: read the exact latest incoming and sent conversation, acknowledge actual requests and verified completed outcomes before adding useful unresolved questions, preserve edits and sent stages, and retain verified Slack desktop routing plus the browser fallback. Source hashes do not certify conversational meaning. Nothing is sent automatically.

Hourly comparison receipts: reconcile a stale ready/pending occurrence against the saved call-audit source result using the exact meeting, source fingerprint and Calendar occurrence. A reasoned matching exclusion clears that stale flag without logging a CALL. Changed evidence, missing reasons and unmatched occurrences remain pending. Use `scripts/workbench-hourly-week.py`; counts and source coverage remain separate.
