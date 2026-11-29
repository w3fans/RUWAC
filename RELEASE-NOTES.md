RUWAC v0.4.93 release changes.

- Release terminal output subscriptions promptly after their clients disconnect,
  including when the engine is idle. Send only revisions newer than the
  subscription acknowledgment.
- Record and validate each Debian and Ubuntu version in the portable package
  test receipt.

See README.md and the acceptance documentation for qualification scope and dependency advisories.
