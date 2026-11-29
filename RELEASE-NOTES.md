RUWAC v0.4.92 release changes.

- Reuse unchanged scrollback when assembling recovery checkpoints, reducing
  occasional typing stalls in busy sessions with long history.
- Update the RDP authentication dependencies to use curve25519-dalek 5.1.0,
  which fixes RUSTSEC-2026-0620.

See README.md and the acceptance documentation for qualification scope and dependency advisories.
