# Going out of office

Open **Settings** and select **Out of office** in Personal or Manager Workbench. Both views use your own verified work account. Select an inclusive date range, choose the destinations to update, and check the status of each destination after Save. Open a saved row to see its provider status and source links. Edit reuses the existing calendar records when Workbench can verify them.

Workbench reads a bounded window of existing holds from Google Calendar. An exact shared-calendar match appears with the primary hold. Import leaves Slack and Gmail untouched. Workbench shows when it could only check part of the window.

For a shared vacation calendar or a verified contact default, ask Work Codex to verify the account, current reporting relationship in Slack, exact calendar ID, and team naming format. Record the verified details in the local `workspace/personal/ooo-connections.json` file with `verified: true`, `email`, `manager`, `manager_slack_id`, `shared_calendar`, `shared_calendar_id`, `segment`, and `team`. Optional `timezone`, `holiday_country`, and `holiday_province` make the picker reflect your locale. Slack requires your signed-in Slack profile to match your Workbench identity. Reopen the app once these connection details are verified.

Workbench uses the available connector for each destination. Where the signed-in Work Codex session can verify the account but lacks a supported write, it can try Computer Use for Calendar and all-day Gmail. Approval or sign-in requirements remain visible in the plan. Workbench must be running to activate a scheduled Slack status. Slack expires the verified status at the end of the range and Workbench preserves any status you set afterward.

Gmail vacation replies use full days. A timed plan shows the effective Gmail dates and asks you to review any unavailable step. Workbench offers Delete only when it can safely verify what it will remove. Calendar invitations that were already declined stay declined until you respond to them yourself.

## Deal coverage

After Workbench verifies your primary Calendar hold, it checks for upcoming deal commitments that overlap your absence. Existing authorized Calendar reads can also pick up a native out-of-office event or a self-organized Sabbatical booked elsewhere. External changes appear on the next relevant read. A confirmed cancellation or move supersedes the old dates. An incomplete page cannot remove a hold solely because it was absent.

Both Personal and Manager Workbench show only the signed-in owner's verified, open assignments. A meeting must overlap the absence or a deadline must fall inside it. The end of the absence is exclusive. A manager's time off does not turn a direct report's commitments into coverage requests. The check relies on [verified deal context](DEAL-DOSSIERS.md) and an absence observed in the past seven days. CRM ownership and Calendar commitments must have been checked within 48 hours. Missing evidence leaves the card hidden, so absence of a card does not guarantee coverage.

Each suggestion includes the conflict, the SE's documented contribution when available, the next step and a source link. A named backup requires verified eligibility and availability for that commitment within the last four hours. Otherwise the draft asks for help finding coverage. With prepared replies enabled, review the private draft before sharing it with your manager. Workbench neither sends the request nor changes the deal owner.

Use only primary Calendar records already in scope for the existing review and include their original ID, status, event type, organizer and start/end fields. Preserve explicit cancellations. Refresh the affected deal's verified commitments when a meeting moves or is covered. The local coverage cache keeps hashed event IDs, absence times and observation times. This check adds no searches, model calls or schedules.
