# Workbench v0.15.1

- Do for me groups queued tasks for 30 minutes and offers **Run now** after the local Codex runner is verified. The batch shows live status and clears verified tasks individually.
- Existing scheduled checks continue through the upgrade. Test both triggers with your own approved connectors and verify the restarted app before pausing a scheduled check. See [DFY setup](docs/SCHEDULING.md#verify-the-queue-triggered-runner).
- Submitted or dismissed weekly feedback clears from the work view. The saved submission and retry records remain available to Workbench.
