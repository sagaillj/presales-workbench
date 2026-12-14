# My local usage trends

Open **My local usage trends** in the pilot to compare the current week and five previous weeks in the installation's local time zone. The details start collapsed. ICs and managers see their own installation. There is no team ranking, notification or automatic outreach.

## What the numbers mean

- **Daily and hourly reliability** uses existing [review timing and completion](RUN-METRICS.md) receipts, even when activity tracking is off. Verified finishes include evidenced quiet checks. Every ended attempt counts, including failures and retries. Missing starts stay unknown. Compare completion and verified duration before concluding that more runs helped.
- **Activity** is optional. A trusted interaction in the visible, focused Workbench tab starts the estimate. Time stops at loss of focus, when hidden or 30 seconds after the last interaction. A new session starts after 30 minutes away. A session can cross midnight. Sessions measure use of this local app. There is no authentication event to count as a login.
- **Weekly change** compares the last two completed Monday–Sunday weeks. Changes in completion use percentage points. Activity totals include weekends. A dash indicates missing or insufficient evidence. A zero baseline cannot support a percentage change. Early opt-in weeks and missing observations suppress activity comparisons.
- **Daily detail** lists only measured days. Short visits may round to zero minutes. Reading without interaction, sleeping devices, network interruptions and closing a tab can all undercount time. Less time could mean the same work got easier.

## When a decline deserves a look

The pilot compares the fraction of verified workdays with observed activity. It requires four completed weeks since opt-in, known coverage for every weekday, three or more eligible days and at least one observed active workday each week. The first two weeks must have at least six active workdays combined. Both later weeks must fall to half that combined baseline rate or below. Confirmed absences and days off are excluded. A missing week cannot trigger a decline.

For example, a person active on all ten earlier workdays and two of five days in each later week meets the threshold. If each later week had two confirmed days off, two of three days falls above the threshold. The local suggestion is to check measurement coverage and usefulness. It cannot establish disengagement, performance or a reason to contact a teammate.

## Calendar evidence

Only with local activity enabled and existing recurring Calendar approval may the approved review pass a verified primary calendar summary to `python3 scripts/signal_pilot.py capture workspace/personal/pilot-delta.json`. No additional provider read, job or model call is required. Use only elapsed local dates fully covered since activation and an actual check within the last 24 hours. The shape below uses synthetic values.

```json
{
  "workdays": {
    "owner_email": "ic@example.test",
    "calendar_verified": true,
    "calendar_id": "primary",
    "timezone": "America/New_York",
    "checked_at": "2026-12-11T16:00:00-05:00",
    "days": [
      {"date": "2026-12-09", "status": "working", "complete": true},
      {"date": "2026-12-10", "status": "away", "complete": true}
    ]
  }
}
```

Use `working` for verified working days, `away` for confirmed out-of-office dates, `off` for confirmed nonworking days and `unknown` for ambiguous coverage. Supply `complete: false` when data is incomplete. An empty or partial calendar search alone cannot establish availability. Conflicting observations with the same timestamp become unknown. Older observations cannot replace newer ones. Calendar access changes can invalidate prior coverage. Never add event bodies, names of colleagues, absence reasons or attendance details.

## Local boundaries

Each activity request carries the pilot binding and revision plus elapsed seconds. The browser batches once a minute during interaction and flushes on blur or hide. The server bounds overlapping intervals and groups sessions by its own clock. The pilot captures no keys, text, pointer positions, web addresses or screen contents.

Local aggregates live under `workspace/personal/signal-activity-*.json` and `signal-workdays-*.json`. The files hold daily seconds, session counts, the most recent activity timestamp and dated calendar classifications with verification times. Each update keeps the current six-week window in that file. A new opt-in, verified identity, edition or time zone starts a separate measurement scope. Disabling measurement stops new activity and hides previous activity. It leaves saved files private and unchanged. The pilot adds no fields to usage reports, private team reporting or downloads.
