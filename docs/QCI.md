# Weekly coaching and QCI

Run only when the relevant workflow is enabled in workspace/profile.json and its required sources are approved. Report skipped or inaccessible sources without silently expanding scope.
Read the current user’s researched profile, current quarterly goals, previous weekly packet and source coverage. Do not use the demo practices or another person’s manager feedback as the user’s plan. If goals are missing, ask a focused question and still prepare a clearly labeled evidence preview.

Build a deduplicated inventory of work calls actually attended in the selected week. Include relevant internal work, but do not infer attendance from an invite. Review accessible transcripts/recordings against applicable goals, using the actual speaker, timestamp and reviewed extent. A summary is triage evidence, not proof of a behavior throughout a call. Unreviewed segments are unknown, not misses.

Capture manager coaching, customer/rep feedback, recognition, missed commitments, useful artifacts and deal/customer outcomes from available authorized sources. Distinguish direct observation, customer report, manager observation and recommendation. Preserve contrary evidence and exact source coverage.

Use the chain: feedback → behavior to try → a later eligible call → observed behavior → customer/deal result → next action. Behavior before the feedback is baseline evidence, not proof the feedback was applied. One strong example does not demonstrate consistent improvement or an official rating.

Keep at most a few useful active practices, each with a prompt and proof rule. For example, asking for desired outcomes, showing the relevant finished result first, or closing on the decision/owner/date can be practices when they fit the user’s actual goals. Do not insert irrelevant features to satisfy a generic template.

## Credit work beyond the role

Use the existing hourly and daily reads. On both editions collect only work attributable to the verified owner. Look for peer mentoring, onboarding, shared playbooks, pilots, AI working groups, reusable demos or cross-team work, even without praise or a deal. A manager might have coached across pods or built a process other teams adopted. Verify the author's actual contribution. Decline attendance alone, generic thanks, proposed work and credit for somebody else's output. Never import a report's private coaching, performance assessment or a confidential 1:1. Exclude sensitive details about beneficiaries.

Compare with the owner's known role, level and remit at the time. Routine supervision may be core work. Mark expanded scope only with a concrete reason. Leave scope unknown when ambiguous. Credit the action separately from adoption or measurable effect. A guide written for ten people does not establish ten readers. Keep contrary evidence. If attribution is unclear, omit the claim.

## Reuse the private evidence ledger

The owner ledger is `workspace/personal/hourly-qci-evidence.json`. Hourly staging is automatic for eligible completed reviews. In the existing authorized daily review, pass only changed observations already in hand to `python3 app/qci_review.py capture workspace/personal/private-delta.json`. No new reads, provider calls, agents or schedules. Skip unchanged sources. Use a private JSON object with `owner_email` and `qci_evidence` (1–64 items per batch). Each item needs these fields.

- Supply `kind`, offset-aware event time `at`, `author`, brief exact `excerpt`, factual `relevance` and direct HTTPS `source_url`. Use only approved work Slack, Gmail, CRM, Gong or explicitly approved QCI document links. Avoid tracking or credential parameters. Never copy full transcripts.
- Use `positive_feedback` for specific recognition of this owner or `goal_progress` with a `goal_reference` matching a current saved goal in `workspace/profile.json` → `qci.goals`. Unmatched observations stay private under Evidence to check and are excluded from weekly highlights. For a `development` example, record the owner's observed behavior in first person as `action`, plus `owner_email` and `attributed: true`. Include the learning or later practice in relevance.
- For `contribution` include the verified `owner_email`, `attributed: true`, stable lowercase `project_id` slug, `title`, first-person `action` beginning with "I " and `beneficiary`. Include `scope` (core or expanded) with `scope_basis` only if known. Add `outcome` and `outcome_verified: true` only when that linked source verifies the result. Preserve the same project ID across later observations. Reuse event times, links and excerpts to avoid duplicate credit. Link a later result to the later evidence.

Confirm the command's verified count. Treat failures as gaps. Keep user notes intact. Never put the ledger, its excerpts or a performance draft into ordinary cards, shared state, reporting, manager updates or team views.

## Weekly closeout

Save a concise weekly packet under `workspace/personal/qci/`: highlights, gaps, customer/deal impact, goal progress, next-week focus, source-linked moments, artifacts, review-ready snippets and source gaps. Maintain an index. Preserve manual additions and stable evidence/feedback IDs; reuse unchanged source fingerprints and reassess changed or pending material only.

Run `python3 app/qci_review.py weekly YYYY-MM-DD` with the owner's actual local through-date for the week. This writes the private source-linked portion under `workspace/personal/qci/verified/` and indexes the latest snapshot for each Monday in `index.json`. Keep narrative and manual additions separate. Reuse unchanged packets. Check the returned `evidence_path`, week, example count, source links, index and private profile view before recording completion under FEATURE-EXECUTION.md. A week without linked evidence gets a coverage or no-matches receipt. Never fabricate a highlight. A partial review remains partial.

Before preparing or refreshing an unsent manager update, follow ACTION-CARDS.md: read the latest exact incoming and sent manager conversation, preserve answered questions and completed outcomes, and respond naturally to any actual remaining ask. Verify the manager’s current name and identity and save the exact Slack workspace/conversation binding with the original browser fallback when available. Reuse an existing ready draft to that person rather than creating multiple competing messages. Never send it automatically. Use DATA-CONTRACT.md for permitted Coaching practices and shareable highlights. Keep private evidence in the owner view on both editions. Never publish a private packet wholesale.

## Five-minute performance review

Open the private profile and choose current or previous calendar quarter or year. This editable first pass uses saved owner evidence only. It prioritizes verified outcomes and work beyond the role, groups related work by project and includes compact examples of goal progress, feedback and learning. Check the linked examples, fill material evidence gaps, then revise the text locally. Drafting is on demand and does not submit, send, rate or book anything. On a requested assisted revision, use the actual review questions and current goals, group the weekly evidence and mark unsupported claims as needing evidence. Do not invent adoption, hours saved, revenue lift, technical acceptance or competency ratings. Efficiency and business impact remain distinct; use measured or explicitly user-reported figures and name missing baselines.

## Action presentation

Follow ACTION-CARDS.md. Lead with the exact ask and recommended answer; keep supporting context optional.
