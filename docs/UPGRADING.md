# Upgrade without losing your workspace

Stop the existing Workbench server. Download and extract the new release, verify
its checksum, then run from the new release:

    python3 scripts/upgrade_existing.py /path/to/your/existing/starter

The helper verifies both manifests and records local edits before replacing app
files. Compatible edits are reapplied using the verified upstream baseline.
Overlapping edits stop the upgrade for review. It preserves the
entire workspace (profile, source approvals, personal state, progress and history)
and backs up replaced app files under workspace/upgrade-backups. It never grants
access, installs schedules or sends anything. Restart the existing Workbench and
verify your version, progress and an existing saved task. For a first install use
the normal onboarding instead. Keep the prior ZIP for rollback.

The installer restores missing bundled icons, fonts and background images
from the verified release, even when their checksums were unchanged between
versions. It verifies each restored file and records its path in
`restored_assets`. The backup includes the prior customization journal when
assets are repaired. Existing edits still follow the normal conflict checks.
Private headshots, customer logos and deleted code are outside this repair.

## While Workbench is open

An eligible copy checks the public GitHub release hint every five minutes
in local code. There is no model call or relay. On discovering a new stable
version it can stage the verified bundle under the existing automatic update
policy. A running app keeps its current version. The usual install point is
the approved daily review.

For earlier installation, enable installation at launch in update settings.
On a clean start, Workbench rechecks the staged release, checksum, preferences
and activity before applying the upgrade and restarting itself. Active work,
an offline check, a preview hold or a source checkout can defer the upgrade.
This option is off by default. Existing versions must first upgrade normally.

## Daily automatic updates

Automatic updates are ON by default. During the existing daily review,
`python3 scripts/check_updates.py` checks the fixed public GitHub release channel
at most daily, downloads a newer stable release, verifies its checksum, version,
complete manifest and safe ZIP paths, and queues that exact release. No newer
version means no download. Normal update status stays quietly in Settings. A network failure leaves the
current installation in place. No separate schedule is created.

When the command returns `workflow_action`, the assistant completes the update
in the SAME daily review without requesting another version approval: stop only
this installation's verified server, run `python3 scripts/check_updates.py
--install-staged`, restart on the existing local URL, and verify VERSION plus saved
progress. The installer refuses a running app, unmanaged installation or development
checkout. It uses the local change journal, conflict preflight, backup and rollback
helper above. Overlapping edits or failed checks remain exact Settings update diagnostics. Resolve the blocker during the existing review and retry; never overwrite edits or turn routine updates into personal tasks.
An installed receipt records file verification, not proof of restart or UI readback.

Explicit acceptance of Workbench terms adopts automatic updates during the existing daily review. A legacy `auto_install_enabled: false` setting is migrated when that policy is explicitly accepted, with prior settings preserved under `update-policy-backups`. Reading Settings never performs this migration. A later deliberate opt-out remains respected; normal pending state never asks for version approval or a copied update request. Legacy exact-version queue APIs remain compatible for existing scripts, but are not the normal user flow. The entire private workspace, local customizations, source approvals, schedules, saved career choices and task progress remain intact. Updates grant no source access, messages or business writes.

An actual local review hold in `data/workbench-local-preview.json` with `active: true` prevents automatic installation until the requested local review and publication are complete. Preserve its reason/provenance, record the hold as diagnostics and continue the business review. Do not fake a version bump or replace a newer private preview with an older published base. Unmanaged or development installations require a verified source-level reconciliation, never a generic installer.

`--check-only` reads metadata only. `--force` refreshes metadata rather than waiting
for its cache. Legacy `--outcome` reporting remains supported, with exact VERSION
readback required for installed. Older installations need one normal upgrade to
this release before its automatic update behavior can run. Never replace a private
development checkout with the generic starter.

The private workspace also holds product feedback and writing preferences. These
stay in place during the upgrade. Verify the downloaded checksum against the
matching GitHub release, then the included manifest.

## Your Markdown change journal

`workspace/LOCAL-CHANGES.md` is the private record of your app, workflow and
settings customizations. It contains a restorable packet with exact file bytes,
hashes and available original baselines, plus preference snapshots. Appearance
is saved locally too, so a changed local port need not lose your theme. Source
data, progress, feedback answers, credentials and access grants are not copied
into this journal. Keep the whole `workspace/` when updating; do not upload it.

The server checks for file changes at most once a minute while open, records
settings saves, and the upgrade helper always captures immediately before an
update. You or your assistant can capture immediately with:

    python3 workbench.py capture-changes

The helper reapplies non-overlapping edits and preserves user-added source files.
If both the release and your edit change the same lines, it stops before replacing
app files. On the first upgrade from an older release, an edited file may lack its
original baseline; the Markdown still preserves your full local version for your
assistant to reconcile. No conflict markers or unreviewed code are executed.

For an older install with missing baseline bytes, the assistant can recover its
original versioned release, verify its checksum/manifest against that version,
then pass `--baseline-folder /path/to/verified/original/release`. Only bytes whose
hash matches the installed manifest can supply that baseline. Do this source
research before asking the user to resolve a routine upgrade problem.

The internal pilot uses one in-app acknowledgement with a confirmed work email
for aggregate and named reporting. It links this installation’s past and future
reports in private Team usage. The user accepts personally. Older anonymous
receipts or download signups cannot authorize that link. Existing named receipts
remain valid. During an outage, the sender keeps the latest unsent snapshot for
each week and retries previously attempted payloads unchanged.

The version appears at the bottom of the personal and manager views. The
existing five-minute release check shows **Update available** when it verifies
a newer stable version. **Update now** stages that exact package and verifies
its checksum before stopping the current local server. It uses the same backup,
manifest checks and workspace-preserving installer as the existing update path.
Managed installs restart on their existing address. Development checkouts and
preview holds stay outside this action.

## Profile and pipeline visuals

Follow [Profile and pipeline setup](PROFILE-VISUALS.md) during this approved workflow. Verify rendered headshots, assigned deals and logos, and current Hex coverage. Retry only missing or changed evidence within current scope.
