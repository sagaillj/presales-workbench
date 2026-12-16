# Workbench v0.17.14

- The daily review uses one bounded Slack pass near closeout. It saves that pass as the final delta and reads a short tail only when the cutoff becomes stale.
- Slack finds new replies to older threads without rereading all earlier replies. It uses the approved signed-in fallback when available.
- The recap keeps inaccessible individual channels and older coverage gaps in source notes. A required source that remains inaccessible can still require attention.
- Confirmed calls that could not be logged and other evidenced unfinished required work stay visible in the recap.
