# Source routing for Workbench reviews

Use the current user's approved source scope and active account for each review.
Check the tools exposed to the actual chat or scheduled run. An organization
approval, saved setting or installed plugin name establishes availability only
after the run can read the intended account and source through that tool.

| Source | First choice when connected | Bounded fallback |
| --- | --- | --- |
| Slack | Read-only search, conversation/history and thread reads exposed by the Slack connector. Verify the workspace and user. | Open the existing signed-in Slack app or browser through approved Computer Use for the specific missed lanes or evidence. Follow [the Slack read plan](SLACK-READ-PLAN.md) and [unread preservation](SLACK-UNREAD-PRESERVATION.md). |
| Gmail | Gmail connector for approved incoming and sent windows. Read the current matching threads, including the exact latest author, send and reply evidence needed for reconciliation. | Use the existing signed-in surface for the unresolved window when already authorized. A required sign-in uses the supported handoff. |
| Calendar | Calendar connector for actual occurrences, changes, cancellations, links and calendar identity. Recheck individual occurrences or availability when a task depends on it. | Use the approved existing signed-in surface for unavailable detail, such as a requested visual calendar preview. |
| Google Drive and Docs | Drive connector for scoped lookup and sharing/read access. Use Docs read or supported export for the verified document and only the needed content. | Use the approved existing signed-in surface for genuinely unavailable content or rendering. Sharing and document changes keep their separate approval gates. |
| HubSpot and call recordings | HubSpot connector for verified portal records and activity. Use an available authorized transcript/source connector or linked transcript with original timestamps and speakers. | Use the approved existing signed-in source where access and identity can be verified. Preserve gaps when only a summary or partial transcript is accessible. |
| Wispr Flow and other local capture | Discover the user's real capture source. For Wispr Flow, use the approved supported local access or export where available. | Verify linked Zoom or Gong evidence where applicable, with provenance and missing portions kept explicit. |
| Hex and other selected sources | Prefer the connected connector or supported native tool when it exposes the official view. | Use an approved existing signed-in session when needed and verify the actual report, filters, identity and date range. |

## Reconcile the same review window across transports

1. Reuse the last successful cutoff and a bounded overlap. Use read-only
   connector tools first and keep native pagination inside the required scope.
   Check a known accessible record when an unfamiliar query reports zero.
2. For Slack, account for own DMs, group DMs, current deal/Slack Connect
   channels, direct tags and aliases, and new replies on older threads in the
   selected scope. Check readable bodies and required files, voice notes or
   transcripts. A completed search page establishes only the evidence that
   surface returned. Check search filters, rank/page limits and whether the
   query includes automation authors when assignment or status alerts depend on
   them. Use a supported recent-reply search and exact reads of known thread
   roots when a channel-history query misses replies to older messages. Use
   Slack read methods with verified state-preserving
   behavior. For a method that may affect read state, the exact unread-boundary
   guard applies before opening the scope.
3. Record the exact unresolved capabilities, scopes or windows. Use the
   approved fallback for those gaps only. Deduplicate the union by stable
   source record IDs and edit versions. On a transport change, begin from the
   saved cutoff with overlap and reconcile stable IDs. Keep provider-specific
   page cursors with their original transport and query.
4. Save the actual reviewed range, checked pages or extent, identities, stable
   evidence links, cutoff and gaps in existing private source receipts. Reuse
   their existing details field to identify the transport and any fallback.
   Run the required closing delta through its explicit cutoff. Advance a
   successful checkpoint after all required coverage is reconciled. Preserve
   prior good checkpoints and completed work through partial runs.

Connector scope, known identity, read-state preservation and coverage are
separate checks. Reuse the current user's actual source approval. Use the
supported handoff for an auth failure and honor permission denials. For a
missing capability, use only a fallback already authorized for that source
and scope. External sends, record changes, sharing, bookings and connector
installation follow their own authorization and native readback requirements.
