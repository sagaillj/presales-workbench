---
name: presales-weekly-qci
description: Build the current user’s weekly coaching/QCI evidence, compare later calls with their actual goals and feedback, and prepare an unsent manager update. Use for weekly wraps and quarterly-review drafting.
---

# Presales Weekly Qci

Read ../../../docs/QCI.md and the current private profile/goals. Use the newly verified manager and the real reviewed source extent. Preserve timestamps, stable evidence chains, manual notes, contradictory evidence and gaps. Earlier behavior is baseline; one positive example is not sustained improvement. Save the personal evidence packet and update Coaching using ../../../docs/DATA-CONTRACT.md. Drafts, adoption, customer acceptance and revenue are separate states. Do not send the manager update or invent goals, metrics or ratings.

Check workspace/profile.json preferences.modules before running this workflow. Respect opt-outs and source-read approvals from onboarding; a selected workflow is not source access or write permission.

Reuse `workspace/personal/hourly-qci-evidence.json` on both editions. Per QCI.md, capture only changed attributed owner contributions, goal progress, feedback and development from existing reads. Group related actions by project, distinguish beneficiaries from verified outcomes and omit private team notes. Verify `python3 app/qci_review.py weekly YYYY-MM-DD` against the owner view before recording completion. Use the user's actual review questions for requested quarterly or annual drafts. Keep private evidence out of team views and shared state.

When presenting an action, follow ../../../docs/ACTION-CARDS.md: question/request first, short recommended answer, optional context and unsent replies. Preserve settled decisions and user progress.

Hourly comparison receipts: reconcile a stale ready/pending occurrence against the saved call-audit source result using the exact meeting, source fingerprint and Calendar occurrence. A reasoned matching exclusion clears that stale flag without logging a CALL. Changed evidence, missing reasons and unmatched occurrences remain pending. Use `scripts/workbench-hourly-week.py`; counts and source coverage remain separate.
