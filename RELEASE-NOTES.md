RUWAC v0.4.86 release changes.

- Keep existing terminals running if the system refuses to start a worker for
  a new terminal. The failed launch reports an error and cleans up its child
  process.
- Start the engine socket with private permissions so simultaneous terminal
  launches can use it immediately.

See README.md and the acceptance documentation for qualification scope and dependency advisories.
