RUWAC v0.4.88 release changes.

- Make smart-card authentication optional in the RDP connector. The desktop
  uses password sign-in and leaves it disabled, removing the unused
  `winscard` and `heapless` dependencies. The separate RSA advisory remains.

See README.md and the acceptance documentation for qualification scope and dependency advisories.
