# Evidence for the daily recap

The daily recap counts outcomes that match a saved local readback. The assistant
must verify the actual result in the authorized source before saving that
readback. A file digest checks local consistency. It cannot authenticate HubSpot
or independently confirm that the assistant inspected a record.

## Save a readback

Use the private `workspace/personal/` folder for a portable review. For a dated
manager review, use the directory containing the dated JSON. Keep proof in that
review root under `recap-evidence/`. The file name is the lowercase SHA-256 of
the **exact bytes saved**, plus `.json`. Use a regular file of at most 1,000,000
bytes. Never include credentials, source bodies or transcripts.

This fictional example shows the readback for two verified call logs in a
partially completed review. Use the actual owning run, source IDs and
timezone-aware verification time from the approved readback. Include the
matching `owner_email` when the review has one.

```json
{
  "run_id": "example-daily",
  "actor": "workbench",
  "kind": "calls",
  "state": "verified",
  "verified": true,
  "verified_at": "2026-12-10T20:07:00Z",
  "ids": ["101", "102"]
}
```

Save the JSON object as `proof` using the private folder `root` selected above.
Reuse an identical receipt on retry. Keep other files intact.

```python
import hashlib, json

raw = json.dumps(proof, sort_keys=True).encode("utf-8")
reference = "recap-evidence/" + hashlib.sha256(raw).hexdigest() + ".json"
path = root / reference
path.parent.mkdir(exist_ok=True)
try:
    with path.open("xb") as handle:
        handle.write(raw)
except FileExistsError:
    if path.read_bytes() != raw:
        raise ValueError("Check the existing receipt before continuing")
```

## Attach it to the owning run

In the [review execution envelope](DATA-CONTRACT.md#actual-review-execution-and-automatic-recovery-ingestion),
use the same `run_id` on `run` and `review`. The readback time must fall between
the real start and finish. For a dated review, include `started_at` and
`finished_at` in the review. Replace the example receipt string below with
`reference` from the previous step.

```json
{
  "run_id": "example-daily",
  "workflow": "daily",
  "calls_logged": ["101", "102"],
  "stage_outcomes": {
    "calls": {"state": "partial", "verified": true, "reason": "One remaining log needs readback."}
  },
  "recap": [{
    "kind": "calls",
    "actor": "workbench",
    "title": "Logged calls",
    "detail": "Two call logs were read back.",
    "verified": true,
    "ids": ["101", "102"],
    "receipt": "recap-evidence/<sha256>.json"
  }]
}
```

- For calls, use the actual HubSpot CALL IDs as positive decimal strings.
  Include only successful readbacks in `calls_logged`. The reader requires
  a verified calls stage with state `completed`, `complete`, `verified` or
  `partial`. In a partial stage, verification covers only the saved subset.
  The displayed count comes from the intersection of receipt IDs, logged IDs
  and the card's IDs when supplied. A dated writer without recap text can put
  the reference on `stage_outcomes.calls.receipt`.
- For other recap cards, use the same proof structure with the applicable
  `kind`. Include the matching set of stable outcome `ids` in the card. If the
  review contains that stage, it must also be verified. Numeric counts come
  from the IDs. For `tasks_added`, use that proof kind and the new stable
  task IDs. Only matching `items[].id` entries contribute to additions.
- Never generate proof for an unconfirmed write, a local checkbox, a queued job
  or a repeated observation of prior work. Missing evidence remains a gap.
  An unsuccessful run earns no credit. A later failed or contradictory calls
  stage supersedes earlier results for the same run. Repeated call IDs count
  once within the displayed history of up to 30 runs, including combined manager history.
- The UI keeps older unsupported descriptions in **Unverified history**.
  Source files remain intact. Time saved is an estimate based on the
  call-logging assumption for the supported IDs.
