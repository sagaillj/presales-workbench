# Profile and pipeline setup

Do this work during the first approved orientation, an approved upgrade and
the existing review, including returning users. Use the saved work identity,
source approvals, feature switches and terms. Check each source independently.
Ask only for the specific missing sign-in or scoped approval when needed. Do
not open a login for disabled sources. Resume the missing step when available.
The page reads local evidence without initiating background account access.

1. **Headshots.** During approved Slack orientation run
   `python3 workbench.py detect-edition --approved-slack-read`. It saves the
   current operator's matching Slack ID and available Slack profile image.
   For a missing or broken portrait, inspect that exact profile through the
   approved Slack connector, or the existing signed-in profile when permitted.
   Require matching work email, Slack user ID and workspace. Preserve custom
   photos. Some Slack profile responses have identity fields without a photo.
   Setup also searches the Slack directory by username and accepts a photo
   only from one result matching both the verified email and Slack ID.
   When the image is still missing, use approved Computer Use on the signed-in Slack
   profile, verify the displayed matching photo, and record the verified
   `identity.slack_id` and `identity.slack_workspace_id` in the local profile.
   Save `workspace/personal/profile-input/headshot.json` with `verified: true`,
   matching lowercase `email`, `slack_id`, `workspace_id`, direct public Slack
   CDN `avatar_url` from that exact profile and aware `observed_at`. Run
   `python3 scripts/refresh_profile_visuals.py --import-headshot` for this
   user. For manager reports, use the separate verified roster process in
   [Manager review](MANAGER-REVIEW.md). No name-only matches, cookies,
   signed links or guessed URLs. Retain the last working image on a partial
   response. Verify the rendered photo loads, including after relaunch.
2. **Assigned deals.** After recording the verified orientation, if the user's
   CRM reads are approved and their deal module is enabled, run
   `python3 scripts/refresh_profile_visuals.py --approved-crm-read` once for
   the contributor. It checks the signed-in HubSpot user, owner and portal
   and reads their open Active and Tracking deals. It requires no schedule.
   On existing approved daily runs reuse the current complete deal inventory.
   If missing or stale, use `--recurring-crm-read` only under that recurring
   consent. On a failed read preserve saved evidence and give the exact
   access or coverage gap. Never clear a pipeline because a read failed.
   For managers use [Manager review](MANAGER-REVIEW.md) and the approved
   team pipeline command. Do not copy another contributor's workspace.
3. **Branding.** For each new or changed deal and each missing logo, use
   approved HubSpot deal-to-company associations and the verified partner
   association. Confirm the customer and partner company IDs separately.
   Reuse official images from those records or another user-approved source.
   On each approved deal read, inspect its associated companies using the
   corresponding HubSpot company record, including available logo and domain
   fields, or open that record's company card through approved Computer Use.
   Save locally as PNGs under `workspace/personal/profile-input/`, at most
   200,000 bytes and 1024 pixels per side, named `<deal_id>-company.png`
   and optionally `<deal_id>-partner.png`. Never send an account list to an
   image lookup service. Do not save HTML, SVG, credentials, remote image
   URLs or photographs from another installation. If unavailable, keep
   the correct neutral mark. Use one `<deal_id>.json` alongside the images:

   ```json
   {
     "verified": true, "observed_at": "2026-11-02T14:30:00+00:00",
     "email": "alex@example.invalid", "portal_id": "53",
     "owner_id": "45", "deal_id": "17",
     "company": {"company_id": "32", "name": "Example", "domain": "example.invalid", "sha256": "actual lowercase PNG digest"},
     "partner": {"company_id": "33", "name": "Partner", "domain": "partner.invalid", "sha256": "actual lowercase PNG digest"}
   }
   ```

   Use the signed-in operator's email and CRM owner ID even on a manager
   roster, string IDs, and actual timestamps and SHA-256 digests. Omit
   unverified associations or missing optional fields. Save replacements
   only after verifying the exact association and rendered image. Preserve
   matching good images during temporary access gaps. Remove a stale
   association only on a confirmed change by setting `partner_removed` or
   `company_removed` to true. Run
   `python3 scripts/refresh_profile_visuals.py --import-logos` with
   `--member <verified_roster_id>` only when checking a direct report.
   Verify each logo in Pipeline. The validated cache lives in
   `workspace/personal/profile-logos/`. Keep images and private evidence
   inside this workspace. Never include them in a release.
4. **Metrics.** Follow [onboarding](ONBOARDING.md) for current, matched Hex
   evidence and retain the latest good data if blocked. Use HubSpot worked wins
   as the default and Hex for comparison. For a verified report use a
   `hex_profile_url` only for that exact member's scorecard. Omit the link if
   only a team report is available. Never synthesize a link or metrics.

Run `python3 scripts/refresh_profile_visuals.py` without flags for the
local coverage check. For an authorized manager, repeat with
`--member <verified_roster_id>` for each report. Confirm My profile, its
photo and background, the assigned deals, loaded logos, scorecard period and
the manager equivalent where applicable. Check the current version in the
launched window. Report unresolved source access separately from optional
missing artwork. Do not fabricate zeros, block a review on a missing picture,
install a new schedule or extend any permission.
