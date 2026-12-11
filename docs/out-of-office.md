# Going out of office

Open the palm button from Personal or Manager Workbench. Both views use your own verified work account. Select an inclusive date range, choose the destinations to update, and check the status of each destination after Save. Open a saved row to see its provider status and source links. Edit reuses the existing calendar records when Workbench can verify them.

Workbench reads a bounded window of existing holds from Google Calendar. An exact shared-calendar match appears with the primary hold. Import leaves Slack and Gmail untouched. Workbench shows when it could only check part of the window.

For a shared vacation calendar or a verified contact default, ask Work Codex to verify the account, current reporting relationship in Slack, exact calendar ID, and team naming format. Record the verified details in the local `workspace/personal/ooo-connections.json` file with `verified: true`, `email`, `manager`, `manager_slack_id`, `shared_calendar`, `shared_calendar_id`, `segment`, and `team`. Optional `timezone`, `holiday_country`, and `holiday_province` make the picker reflect your locale. Slack requires your signed-in Slack profile to match your Workbench identity. Reopen the app once these connection details are verified.

Workbench uses the available connector for each destination. Where the signed-in Work Codex session can verify the account but lacks a supported write, it can try Computer Use for Calendar and all-day Gmail. Approval or sign-in requirements remain visible in the plan. Workbench must be running to activate a scheduled Slack status. Slack expires the verified status at the end of the range and Workbench preserves any status you set afterward.

Gmail vacation replies use full days. A timed plan shows the effective Gmail dates and asks you to review any unavailable step. Workbench offers Delete only when it can safely verify what it will remove. Calendar invitations that were already declined stay declined until you respond to them yourself.
