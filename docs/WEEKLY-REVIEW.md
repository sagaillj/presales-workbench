# Private weekly signal review

## Where it appears

Open **Internal Work → Review this week’s signals** in the normal personal Workbench app. The card appears for the verified product maintainer in either edition when a qualifying sample exists. The work email must match the configured feedback contact and accepted reporting identity. The local app trusts its operating-system account. Keep the workspace private. Demo mode, shared contributor profiles and the standalone leadership preview do not offer this review.

The [local pilot](SIGNAL-PILOT.md) must be active with an authorized daily review and a verified profile and time zone. Silent mode is sufficient. Existing captures supply new examples. No historical import, separate agent, source query or calendar event is needed. On Friday the card opens for the week that began Monday in the profile’s time zone. It stays available through Thursday. No eligible cases means no card. Nothing in this review adds work tasks, savings, coaching records or notifications.

## How to judge the examples

1. Read the facts and evidence summary. Decide whether you would want a flag before Workbench reveals its choice.
2. Rate the suggestion as useful, correct but noisy, wrong or stale, or unverifiable. For deliberate silence, mark it as justified, a missed action, or unverifiable.
3. Review up to five examples. The sampler favors three suggestions and two deliberate silences, varies the role and category, and uses fewer when needed. Later team updates can fill unvoted slots. The first vote and rating stay local. No rating enables a feature.

| Signal | What the example can tell you |
| --- | --- |
| Technical win | How many criteria are open, blocked, demonstrated or explicitly accepted |
| Contribution credit | Whether a closed HubSpot deal matched the eligible Hex rows at the reporting cutoff |
| Manager team pattern | A broad theme, independent evidence count capped at five, exceptions and contradictory evidence. Requires at least three contributors |

Unverified coverage never counts as deliberate silence. Exact Hex matches and qualified team patterns with independent contradictory evidence are quiet examples. No individual coaching, personal activity, QCI, source links, names, quotes, demo material or customer identifiers enter the review. The wording comes from fixed templates. Use **Can’t verify** when a summary does not establish usefulness. It cannot establish source accuracy or the quality of the original wording.

For eight weeks of local counts by role, category, release and decision, run `python3 scripts/weekly_review.py counts` on the reviewer’s installation. Compare useful with all verifiable suggestions, and misses with all verifiable quiet cases. Report unknowns separately. The sample intentionally balances cases. It cannot estimate population frequency, unique people, deals or a team-wide accuracy rate. See [rollout criteria](LEADERSHIP-REVIEW.md).

## Optional team trial

**Team sharing ships off.** The [survey](FEEDBACK.md), [usage reports](OPERATIONS.md) and review have separate purposes and storage. The first two already use an Apps Script endpoint. The new review route requires a dedicated restricted Google Form in the approved private deployment. No review keys ship with Workbench. A successful feedback health check tells you nothing about this route.

1. Follow the [private collector checklist](SIGNAL-REVIEW-COLLECTOR.md) on the work side first. Preserve the combined service and test with synthetic data. Confirm participant approval, retention, destination, revocation and the authorized reviewer.
2. From a trusted terminal on the reviewer’s installation, run `python3 scripts/weekly_review.py enroll pull`. On an approved volunteer’s installation use `python3 scripts/weekly_review.py enroll submit` instead. Provide only the corresponding key at the hidden prompt. Enrollment never enables sending. Access is bound to this account, role, CRM identity and destination. The command refuses to replace an existing access file.
3. The participant chooses **My Profile → Workbench Usage → Local signal pilot**, reads the separate disclosure, checks the optional sharing box and selects **Save sharing**. Unchecking and saving stops future submissions. An in-flight request may finish. Existing submissions remain subject to the approved retention policy. Changing local pilot settings resets the choice. Access or permission mismatches suspend delivery.
4. During an already approved closeout, `usage-send` checks enrollment and sends a separate packet or refreshes the reviewer’s pool. The usage payload stays unchanged. Each enrolled, consenting installation can submit a single batch of at most five eligible examples for the due week, starting Friday. The first nonempty send fixes the batch. The reviewer refreshes at most once per successful local day while slots remain. Allow for staggered closeouts. Review after the team’s Friday runs or the next working day for better coverage.

`python3 scripts/weekly_review.py status` checks local status without a network call. `python3 scripts/weekly_review.py sync` uses the same access, consent and retry checks as closeout. After an uncertain response, the same batch can retry after 15 minutes. A failed or incomplete pull leaves the prior pool intact. Check status if there is no card. A synced empty sample or a sync failure cannot establish that there was no useful work.

Keep the private files under `workspace/personal/` out of Git, support bundles and shared storage. The access file contains a bearer credential. Local summaries and votes persist across weeks. Restrict backups and follow the approved retention process. Form submission time, role and unusual combinations can make a small group recognizable. For immediate suspension, disable the review route in the private deployment. Rotate keys privately when access changes and obtain fresh enrollment and opt-in before resuming.
