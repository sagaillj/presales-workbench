# Review timing and completion

In either edition open **My profile → Workbench Usage**. Under **Review timing
& completion** select Daily or Hourly. The panel reads saved results when
you open the usage view or choose Refresh. It makes no model
calls. An active timer advances locally from the most recent observation.
Refresh to verify its outcome. One hour is the outer limit.

## Compare weeks

The panel shows the current local week to date and five previous weeks.
Compare similar workloads and use completed-week rows for week-over-week
comparisons. A small sample can swing the average. Check these three measures
together. Green bars show the completion percentage. Blue bars compare the
average duration with the longest weekly average shown. A dash means the
measurement was unavailable. Expand **Weekly details** for exact counts.

- **Verified completion** divides verified finishes by ended attempts. A sealed
  daily execution must carry matching origin clocks, completed verified stages
  and no conflicting state. Usage-only completion stays unverified. Hourly
  includes verified decisions and quiet checks with actual evidence. A failed
  attempt counts even if a later retry succeeds. Paused schedules and active
  attempts are outside that denominator.
- **Timing** uses actual starts and finishes on all timed ended attempts.
  Check the verified mean separately. A quick failure can lower the overall
  average. Median is the middle value. The 95th percentile is the smallest
  time by which at least 95% of the timed runs have finished. With fewer than
  twenty observations it usually equals the maximum. An expired usage lease
  without a real finish has no measured duration.
- **Observed provider USD per verified finish** includes the available usage
  across ended attempts, including failed work and retries. The denominator
  includes verified quiet checks. Missing observations stay unknown, and
  incomplete intervals can understate usage. Provider observations do not
  establish a bill or incremental spend.

Daily clocks merge a matching Codex usage window, review trace, local manual
launch and sealed daily receipt by run ID. The earliest observed start and
last actual finish cover the whole attempt. Manual starts that fail before
registration can be counted from the local timing archive. Hourly uses the
communication worker, including its associated calendar and meeting work.
Standalone CRM discovery, assignment preparation and five-minute Slack polls
remain separate. Use `scripts/workbench-hourly-week.py` for all daytime costs.

Missing starts compare the currently verified schedule to elapsed eligible
windows since its last recorded update. A missing start does not establish why
a slot was missed. Never infer a failed review, a sleeping computer or an
opt-out from an absent receipt. Old schedules without stable history cannot
be compared retrospectively. Unknown outcomes and missing starts are distinct.

## Private team comparison

A teammate may choose **Download my weekly summary** in this panel. The
download contains only aggregate counts, durations, rates and measured cost for
each review type, with calendar dates for the windows. It omits source content,
names, account, installation and run identifiers, exact event times and personal
work items. Small weekly samples can still reveal activity. Downloading the
file does not send it anywhere. Use only an approved sharing channel.

To compare teammates, select up to 50 voluntarily shared files under **Compare
shared summaries**. Use distinct local filenames to identify the senders.
Choose one snapshot per person with the same through-date for a direct
comparison. The selected files are read in the browser, never uploaded.
Expand each row's weekly trend. Collapsing the comparison clears the imported data.
The app checks file structure and count consistency. It cannot authenticate
a sender from this file, infer that two files belong to one person or prove
population-wide coverage.

These local measurements do not change reporting consent or add automatic
uploads. An optional local CLI preview is available with
`python3 scripts/run_metrics_report.py`. Use `--weekly-only` for the same
aggregates as the download. The default output includes exact local attempt
times and should remain private.

## Private user detail integration

The private maintainer view and intake service are outside this repository.
The manager usage view passes a `renderUserTiming` callback to
`WorkbenchAdoption.mount`. In the private view, call it with the current
user's detail container and the already validated **named** reports for that
one user each time the selected account or its data changes.

```js
renderUserTiming(detailContainer, {work_email: selectedEmail, reports: selectedReports})
```

The callback is also available as `WorkbenchRunMetrics.mountUser`. Pass an empty
list to clear prior measurements. It never fetches a team directory or infers
the user from visible text. It rejects mixed identities, retains the latest
weekly snapshot per installation and shows up to six reported weeks. Gaps
between reporting weeks remain unknown.

Named v1 reports provide reported daily outcomes. Actual daily durations require
the separate v2 detailed-reporting capability and consent. The public capability
manifest currently lacks that flag. Each detailed report can contain up to 28
post-consent daily attempts for the week. Active attempts stay outside the
completion denominator. An expired lease or missing finish supplies no duration.
The private display labels reported completion separately from the stronger
local verification measure. Hourly trends and verified completion can be
compared through the optional local summaries above.
