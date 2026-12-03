RUWAC v0.6.1

- Use `ruwac engine activate` after updating to prepare the installed engine for new sessions. From another machine, use `ruwac --host HOST engine activate`.
- Existing sessions and their processes stay on their original engine. Use `ruwac engine status --json` to see the running engines and where new sessions will start.
