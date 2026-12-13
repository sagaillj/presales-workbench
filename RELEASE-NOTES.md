# Workbench v0.17.4

## Changes for ICs and managers

- Daily and daytime reviews retain completed work. Resumable Slack and Gmail reads keep unfinished decisions separate from discovery. A failed read needs its own verified recovery before closeout.
- Optional quiet local checks use five-minute Slack slots and hourly Gmail, HubSpot and Calendar windows, weekdays from 9 a.m. to 5 p.m. in the approved local time zone. No push service or new user alerts. The installed app must be open. Source access and existing native jobs are preserved. See [scheduling](docs/SCHEDULING.md).
- The CRM index uses changes to the record, including backdated activity, with overlapping windows and a daily wider check. A hit still requires verification in the source.
- Assignment prep uses two independent workers, verifies ownership and keeps polling read-only. Calendar gaps rotate for rechecks. Desk and browser updates retain exact task identities.
- Team review preserves larger histories, checks roster changes, limits source access per report and retries unfinished work. Meeting actions need current evidence.
- Idle views do less work. Update discovery checks public release metadata every five minutes in eligible installed copies and backs off after failures. Update installation remains part of the existing daily workflow.
- The weekly review separates estimates, measured cost and missing usage. The release keeps the current model selection and existing review standards.

## Upgrade

Use the stable starter and checksum with the included upgrade procedure. Preserve personal data and compatible customizations. If local changes conflict, leave the previous installation in place and resolve the reported conflict. Source checkouts require an explicit Git update. Recheck the native daily prompt against the current template.

## Included reliability work from the 0.17.3 candidate

- Refreshes preserve unrelated tasks, weekly decisions and newer calendar observations. Malformed keyed records fail before saving. Retiring part of a group separates its remaining actions.
- Completion, feedback and estimated savings use the same task identity. Practice work and accepted recommendations earn no time credit.
- Daily recap requires [matching readbacks](docs/DAILY-RECAP-EVIDENCE.md). Repeated CALL IDs count once in the displayed history. Older unsupported claims remain visible in Unverified history. Completed opens from either work area.
- Manager hourly checks use the verified installation profile and applicable recurring permissions. Weekly counts include local receipts and deduplicate overlapping legacy slots.
- Both assistants share demo and review guidance. The first approved review can show a useful action early while setup continues.
- Daily instructions load by workflow. A local resume index, compact hourly evidence and scoped progress receipts reduce repeated context. Keep full source checks, model settings, native confirmations and approval gates.
- Light checks consult only relevant guidance. Unattended Do for me runs use one scoped queue read and one coordinator ID. Optional finish and block receipts omit repeated task content while retaining the original records. Draft guidance distinguishes ownership from confirmed progress.
- On Python 3.10 the app can open without the Python 3.11 TOML reader. The legacy native schedule preview stays unknown when its configuration cannot be verified.

No accounts, job IDs, work history or new permissions ship in this release.
