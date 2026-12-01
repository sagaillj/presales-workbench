# Workbench v0.9.2

- Add search-first guidance for preserving Slack unread boundaries during approved setup and reviews.
- Add a local evidence guard for original-boundary preservation and any separately authorized restoration, including checks for stale receipts, changed identities and human activity.
- Document bounded UI recovery for verified conversation filters, transcript controls and abbreviated/loading message counts.
- Keep restoration, source coverage and task completion separate. Unknown read-state outcomes remain unverified.

The guard performs no Slack actions or network calls. Each user retains their own permissions; this update adds no messages, automatic restoration, source access, active jobs or reporting consent. Existing progress and user edits are preserved.
