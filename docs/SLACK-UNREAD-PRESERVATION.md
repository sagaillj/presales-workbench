# Preserve Slack unread state during reviews

Preserve the current user's Slack unread state, especially unread DMs. A user's
explicit request to preserve unread state includes narrowly restoring a boundary
consumed by this review, within that user's existing UI permissions. Installing
this package grants no read-state mutations or inherited personal authorization.
If that scope is absent, use state-preserving reads and obtain authority before
restoration. No messages, reactions, broad cleanup, source access or new cadence.

Prefer verified read-only Slack connector methods or search-result reads that
leave conversation and thread unread state intact. Confirm the actual method's
read-state behavior before using it. Keep the exact-boundary UI guard for any
fallback that can mark a conversation or thread read. Do not use unread flags as obligation capture,
task completion, source coverage or a signal that a human handled an ask.

Before opening a conversation, message permalink, thread or native media/file
viewer that can reveal a conversation:

1. Capture the current workspace, signed-in user, exact conversation and any
   affected thread. Record whether each scope was read, unread or unknown and
   the exact first-unread message boundary, using actual UI evidence. Capture
   both scopes if opening a thread can also affect its parent conversation.
   A badge/count or the newest message does not identify the original boundary.
2. Keep the observation linked to its saved UI artifact and actual clock. If the
   original boundary cannot be established without consuming it, continue in
   search or another healthy state-preserving surface. Do not open an unread
   scope just to discover which old boundary should have been saved.
3. If the agent opens it and immediately observes that its own uninterrupted
   action consumed unread state, check for newer human interaction before any
   restoration. Stop if the user used the surface, another read is apparent, the
   session was interrupted or ownership of the change is uncertain. A timestamp
   alone cannot prove the agent caused a read, nor rule out another device.
4. Restore **Mark unread from the original first-unread message**, using the
   exact previously captured message. Marking only the newest message unread
   loses the earlier unread boundary. Never mark a previously read scope unread.
   Never overwrite a newer human read. If the UI cannot restore the original
   boundary, retain the gap rather than using a nearby substitute.
5. Immediately verify the actual saved unread state and original boundary in
   the same verified scope. A menu click, copied repair prompt or successful
   navigation is not verification. Failed, stale or unknown outcomes remain
   unverified. Preserve completed source reads and task work independently.

Native media/file viewers need the same preflight. File Details followed by
View transcript can reveal a conversation beneath its sidebar even
when the file was reached from search. Capture every affected conversation's original
boundary before the transition, or use a search-only transcript surface. If a
viewer unexpectedly changes the underlying conversation, return to search and
record the transition. Unknown prior boundaries or unproved consumption never
justify a guessed Mark unread target or a preservation claim. Preserve completed
media research separately from the unresolved read-state gap.

## Saved-evidence guard

`app/slack_unread_state.py` is a pure local evaluator. It has no
Slack client, network, UI control, read-state mutation, storage or canonical
review writes. Calling it performs no restoration. 

The three entrypoints are:

- `preservation_status(before, after)`: compare exact observed state for reads
  that made **no** read-state mutation. Unknown state/boundary cannot pass.
- `restoration_preflight(before, consumed, opening)`: check a saved actual agent
  opening and recommend only the original boundary, never execute it.
- `verify_restoration(before, consumed, after, opening, restoration)`: require
  the same safe preflight, original restoration target, exact snapshot digest
  bindings and actual post-action unread readback. Use this path for any
  restoration; do not bypass it with the comparison-only entrypoint.

An observation has exactly `workspace_id`, `user_id`, `conversation_id`,
`thread_root_id` (null for a conversation), `state` (`read`, `unread`, `unknown`),
`first_unread_id` (null when unknown or read), `observed_at` (zoned actual clock)
and `evidence`. Evidence contains an absolute saved rendered-text `path`, its
`sha256`, and exact `identity_excerpt`/`state_excerpt`. A known unread boundary
also requires `boundary_excerpt` containing that actual stable message ID.
The identity IDs and boundary must occur in the referenced artifact; the helper
checks the current file hash and exact excerpts. A rendered surface that cannot
expose enough evidence remains unverified. Do not invent IDs or create a source
transcript to satisfy the guard. Screenshots can support human review, but this
text evaluator does not read pixels.

An opening receipt has `action` (`open_conversation` or `open_thread`),
`before_digest`, `consumed_digest`, `observed_at`, `uninterrupted`,
`human_activity` (`none_observed`, `observed`, `unknown`) and `evidence` with
`path`, `sha256`, `action_excerpt` and `continuity_excerpt`. Digests come from
`slack_unread_state.digest` of the exact saved observations. Link the actual
CUA action/readback and actual controlling-session evidence. A generated receipt
or assertion is not a replacement for that evidence.

A restoration receipt similarly binds `consumed_digest` and `after_digest`,
has `action: mark_unread_from_original_boundary`, `target_first_unread_id`,
actual `observed_at`, `uninterrupted`, `human_activity` and the same action
evidence fields. The original unread snapshot must immediately precede opening
(at most 60 seconds); consumption and restoration checks each allow at most
15 seconds for the guarded UI operation. These limits reject stale evidence,
not infer that a human was absent. Any observed or uncertain human interaction
blocks restoration even within the time limit. Where cross-device ownership
cannot be established, record unknown and avoid mutating read state.

The helper cannot independently prove the reviewer's UI interpretation or the
absence of invisible human activity. Its results describe evidenced snapshots,
not an unlimited future guarantee. Keep actual action and readback receipts
private; never change review source cursors or task state merely because unread
preservation passed or failed.
