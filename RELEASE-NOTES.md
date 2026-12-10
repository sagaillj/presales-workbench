# Workbench v0.15.3

- Count verified daily-review receipts even when Codex usage capture could not bind to the owning chat. A review recorded by both paths counts once. Daytime checks and polls stay out of daily totals.
- Keep tokens and provider cost tied to measured daily-review windows. Missing measurements remain unavailable.
- Record local diagnostic categories when the daily runner context or Codex binding is unavailable, so setup issues can be traced without collecting source content.
