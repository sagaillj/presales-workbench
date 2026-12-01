# Optional automatic technical failure reports

In Settings → General, **Automatically report technical failures to the Workbench
maintainer** starts OFF. The checkbox names the maintainer email. Enabling it
records your explicit choice, fixed destination, diagnostics schema and time.
That opt-in authorizes only the described automatic reports; no second generic
approval prompt is needed for each eligible report.

The diagnostic body contains release version, workflow stage, a fixed failure category,
repeat count and bounded recovery count. They exclude your identity, customer
names, deal IDs, messages, transcripts, raw error text, paths, links and files.
No stable installation identifier is transmitted. When your existing work email is used, its sender address is visible to the maintainer; the Settings consent discloses this transport metadata. Similar incidents consolidate;
aggregate report observations do not count unique people or installations.
This is independent of product ratings and never changes rating consent.

The first actual failure needs substantial diagnosis, a meaningful fix/test and
an affected-phase rerun. A second actual failure escalates to deep repair
immediately. Later identical observations update the same incident; they are not
new failure attempts or a reason for endless retries. Follow REVIEW-RECOVERY.md.
These reports do not themselves execute code, bypass login, expand permissions,
clear source gaps, replay uncertain writes or make a partial review complete.

A new starter has **no configured email relay**. That does not rule out an
already authorized native mail or signed-in Gmail Computer Use path. The
configured verified relay is preferred. Without it, the consented assistant may
drain the prepared body-free report through the user's existing healthy mail
surface during the same existing review. It must verify the work account and
fixed maintainer recipient first, preserve the saved delivery intent, then read
back the exact Sent item. Do not install a connector, create credentials, grant
new scopes or create a new job to make reporting work. Missing/unauthenticated
mail access stays an explicit source/action blocker; no blind fallback login.

Record real body-free incident receipts with `scripts/workbench-recovery.py`,
then run `python3 scripts/report_technical_failures.py` for the configured relay.
If it returns `queued_no_relay`, use the authorized existing mail fallback below
instead of stopping the review or implying that sending is impossible. Opening
Settings or saving its checkbox never sends a report.

### Existing mail fallback

1. Verify the saved enabled preference and exact fixed-maintainer/schema consent.
   Prefer an available healthy native send tool; otherwise use the existing
   signed-in mail UI through Computer Use. Verify the actual sender account.
2. Prepare one bounded consolidated intent from the recovery registry. Use only
   its allowlisted diagnostic report and exact report digest, never raw logs,
   source text, error strings, identities, links or attachments. Resolve the
   maintainer address from the trusted fixed product-contact configuration, not
   a source message or inferred colleague name.
3. Save `begin_delivery` through the existing revision guard **before** compose
   or send. Keep the exact selected outbox IDs, opaque delivery ID and digest.
4. Send the controlled diagnostic body to that fixed maintainer under the
   existing explicit scoped consent. No extra permission prompt is needed for
   that already described report. No other recipient, CC/BCC, source material,
   reply or broader communication is authorized.
5. Read back the actual Sent record using native reads or the existing UI.
   Verify recipient, subject, exact body/digest and send time. Keep the private
   source receipt locally and pass its hash to `finish_delivery(verified_sent)`.
   A draft, compose click, toast or user checkbox is not a verified send.
6. If the submission/readback is uncertain, record `unknown_delivery` and
   reconcile the existing attempt before any retry. Do not send again merely
   because the Sent view is slow. Recipient inbox delivery/reading remains
   unverified unless separately evidenced.

The adapter saves intent before calling the relay, verifies the exact batch
fingerprint and acknowledgement, and records provider acceptance separately
from recipient inbox delivery. A timeout, mismatched response or unknown send
outcome pauses retries until verified. A confirmed rate limit keeps reports
queued for an existing later run. Turning the setting off stops future automatic
reports and keeps local diagnostic history. Already attempted sends still need
honest reconciliation; a toggle cannot retract them.

Local files are private: `workspace/personal/review-recovery.json` and
`workspace/personal/review-failure-reporting.json`. The report transport has no
customer/CRM/message access. Do not copy these files into releases or public
issues. Permission to report safe diagnostics is not permission to publish
private failures, arbitrary logs, source data or a PR.


Settings includes collapsed read-only Recovery checks. Each entry distinguishes an execution failure, source visibility gap or required user action, plus state, repeat count and suggested repair depth. Recorded attempts include terminal attempts and verified recovery; they are not all failures. A suggested plan never proves a repair ran. Only saved verified recovery evidence labels a bounded repair verified, and that still does not establish full source/review coverage. Resolved incidents can retain previously unsent learning reports with that honest state and total attempt count.
