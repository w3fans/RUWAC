RUWAC v0.6.30

- Desktop tabs now share the row evenly when an ended or disconnected tab is replaced. Previously the replacement could stay narrow until another tab was opened.
- Sessions started after su - USER are now listed and attached from a direct login of the same user, and the other way round. New sessions use the engine that is already running, and the saved history stays the same.
- When no engine is running, ruwac -ls says so and shows the folders it checked.
- These changes are in the desktop and the ruwac command. Open a new desktop window to get the tab fix. Running engines and terminals do not need a restart.
