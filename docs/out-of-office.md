# Out of office preview

The palm button appears below Settings in Personal Workbench after its local connection details are set up. The date picker uses the regional public holiday calendar and all-day holidays visible on your work calendar. Holiday highlights are informational.

Set up with your own signed-in work connectors. Ask Work Codex to verify the current Calendar account, exact team vacation calendar and Slack profile before saving local settings. The settings live in the ignored `workspace/personal/ooo-connections.json`. They include your verified `email`, `name`, `manager`, IANA `timezone`, `shared_calendar`, `shared_calendar_id`, `segment`, and `team`. The last two fields are the labels used in your team's shared calendar titles. Optional `holiday_country` (US or CA) and `holiday_province` override the regional holiday selection. A verified `manager_slack_id` enables a profile link. Add your verified `slack_id` and set `native_slack_status` to true if you use the Slack status integration.

Select a date range and the destinations to update, then choose Save. Workbench shows what was confirmed and anything that needs attention. Slack status activates while Workbench is running. Gmail browser updates support all-day ranges. Slack profile status supports plain text. Workbench links to the contact's profile in the planner.

Current and upcoming entries can be opened to review destination details. Use Edit to load an eligible entry into the form. Workbench updates the verified calendar event in place. Use Cancel edit to return it to the list.
