RUWAC v0.6.0

- Explicit microphone and playback sharing over the verified SSH connection for remote Codex and Claude Code sessions. New sessions and reconnects require fresh consent. Generated audio passed over real SSH and PipeWire. Signed-in and physical audio acceptance remains pending.
- Faster display of decoded RDP updates and correct frame-ready events for negotiated desktops.
- Per-engine inventory reports sockets, versions, PIDs, sessions and clients. Update status reports the selected SSH endpoint.
- The desktop uses stable RSA 0.10.0 through the reviewed Picky and SSPI compatibility patches. The unsuppressed dependency audit passed.
- The native Web Preview verification uses the active virtual monitor's origin.
