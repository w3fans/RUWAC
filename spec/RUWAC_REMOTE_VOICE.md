# Remote terminal voice

## Linux desktop support

The Linux SSH audio transport shipped in [RUWAC v0.6.0](https://github.com/w3fans/RUWAC/releases/tag/v0.6.0).
The generated transport fixtures and signed-in provider acceptance are tracked
separately below.

From a RUWAC Desktop SSH terminal, the user can explicitly share a local microphone with the selected remote coding agent. Codex uses its native voice controls and plays the conversation back through the local audio device when its CLI build and session support voice. Claude Code uses its native dictation controls where that client and account support the selected environment.

The first platform target is Linux desktop to Linux SSH. The two agents require independent acceptance. The Codex control is `/voice` or `F8`. Claude Code hold mode uses repeated keypresses sent by the terminal. Its tap mode can submit a prompt under Claude Code's own rules. RUWAC leaves those controls and submission decisions with the agent. Ordinary keyboard input, image and text paste, and existing shortcuts keep their behavior.

Claude Code documents a local microphone requirement and excludes ordinary SSH sessions. Verify native eligibility with the actual client even when it detects the forwarded device. If its native eligibility check prevents the flow, a separate local dictation path can insert an editable transcript through RUWAC's existing paste mechanism. That path needs its own acceptance and explicit disclosure of any transcription service used.

## Session and audio ownership

- The user enables microphone sharing for one selected terminal. Show its active state and provide a stop control. Capture stays off on connection, workspace restore and reconnect until the user opts in.
- The local microphone remains active throughout the share, including between recording turns. The private graph discards unused input locally to keep old audio from reaching a reopened recorder. Ending the share releases the microphone.
- Bind audio to the terminal's existing verified SSH endpoint and the selected agent launch. Audio uses a separate bounded stream on that authenticated route. Keep audio data away from PTY input, scrollback and daemon checkpoints.
- Stop capture, discard queued audio and remove temporary endpoints on stop, tab switch, focus loss or transport loss. A stale callback cannot reopen capture or deliver audio to a newly selected pane.
- Use an audio device scoped to the agent process on the remote host. Keep the system audio configuration and live terminals intact. Existing agents keep running, and voice can be enabled for a subsequent explicitly configured launch.
- Keep audio buffers bounded and ephemeral. A slow audio receiver can cause a reported audio interruption while terminal input continues. Status and test receipts contain device and transport state without recording spoken samples.

## Linux audio transport

Use a private PipeWire graph on the desktop with a PulseAudio Unix socket. Forward that socket through the selected terminal's existing SSH master and expose the remote capture and playback devices through a process-scoped audio configuration. Keep the listener in an owned private directory. Verify the master's kernel identity before forwarding, and fail if the master disappears. Stop shuts down the private audio endpoint to disconnect open clients and cancels the SSH forward to refuse new clients.

### Optional Fedora setup

On a Fedora workstation with a working PipeWire audio session, install any
missing desktop tools before opening the agent session. The voice helper uses
`pactl` and `pacat` from `pulseaudio-utils`, `dbus-run-session` from
`dbus-daemon`, and `stdbuf` from the installed Coreutils provider.

```sh
sudo dnf install pipewire pipewire-pulseaudio wireplumber pulseaudio-utils dbus-daemon coreutils
```

On the Fedora SSH host, install the ALSA PulseAudio plugin when using a
native ALSA client. The plugin belongs on the machine running the client,
including when playback happens on the workstation.

```sh
sudo dnf install alsa-plugins-pulseaudio
```

RUWAC points the remote agent process at the private forwarded audio socket.
A headless SSH host can use this plugin with no local audio server or sound
hardware. These packages are optional for ordinary RUWAC terminal use.

### Verification to date

The rebuilt desktop passed six Fedora 44 runs with OpenSSH, PipeWire and the
standard Fedora ALSA PulseAudio plugin. The fixtures checked remote capture
at 16 kHz signed 16-bit mono and 48 kHz float stereo, remote playback,
reopening without replaying the previous turn, and revocation without
ending the SSH master.

The same desktop build passed isolated Fedora 45 GTK tests on X11, Weston
and headless Mutter with a virtual input seat. OpenSSH and PipeWire carried
generated audio to and from stand-ins for both agents. The tests verified
focus revocation, terminal process continuity, and fresh consent after
workspace restoration and reconnect. Signed-in voice and physical devices
still require acceptance.

### Physical microphone and signed-in checks

1. On the Linux desktop, select the microphone and speakers you want RUWAC to
   use in system Sound settings. In RUWAC, open **Open remote agent…**, choose
   the SSH machine and agent, and select **Enable audio controls in a separate
   agent session**. Use a disposable agent session for this check.
2. In its terminal, click **Share microphone and speakers**. Wait for
   **Microphone and speakers shared** before starting the agent’s voice mode.
3. In a signed-in Codex CLI session that offers voice, enter `/voice` or press
   `F8`. Speak a short phrase and ask Codex to repeat it. Check that Codex
   understood the phrase and that you heard the reply on the selected speakers.
   Enter `/voice stop` to end the conversation.
   [Codex voice controls](https://learn.chatgpt.com/docs/developer-commands?surface=cli#talk-to-codex-with-voice)
4. In a separate Claude Code test, use an account signed in to Claude.ai and try
   `/voice hold`. If it starts, hold the configured push-to-talk key and check
   the draft before sending it. Record the exact message if Claude Code refuses
   dictation. Anthropic documents a local microphone requirement and excludes SSH
   sessions from supported dictation.
   [Claude Code voice requirements](https://code.claude.com/docs/en/voice-dictation#requirements)
5. Verify that **Stop sharing audio** ends sharing. Start sharing again and
   switch tabs. Returning to the original tab should leave sharing off until
   you opt in again. Repeat after reconnecting the disposable SSH terminal and
   verify that the same agent session remains available.

Record the RUWAC and agent versions, the device types, and the result of each
check. Keep spoken content and account information out of test evidence.

## Android, iOS and macOS handoff

Implement the session and audio ownership rules above using the platform’s
audio and permission APIs. Bind capture and playback to the verified SSH
connection and selected agent terminal. Stop both when that binding is revoked
and require fresh consent before resuming. Keep provider-native activation and
submission under the provider’s controls. The Linux PipeWire graph and its SSH
socket forward are Linux implementation details.

The Fedora host package provides `ruwac-mobile-voice` for mobile clients.
It uses the same process-private Linux voice lease as the desktop. Install
optional PipeWire and PulseAudio client tools from the Fedora setup above on
the SSH host to enable this transport. Terminal use does not depend on them.

Use a separate authenticated SSH exec channel and pass the launch ID, exact
engine socket, RUWAC executable and reviewed `job.query` target. The target
contains `session`, `window`, `pane`, `pid`, `started_ms` and `foreground`
with `pid`, `command` and `cwd`.

```text
ruwac-mobile-voice <voice-id> --engine <socket> --ruwac <executable> --reviewed-target <json> [--check]
```

Discovery with `--check` returns `RUWAC-PCM/1 available` followed by a
newline when the endpoint is ready. It does not open a lease. For streaming,
wait for `RUWAC-PCM/1 s16le 16000 1` followed by a newline before writing
microphone PCM on stdin and reading playback PCM on stdout. Both directions
use signed little-endian 16-bit mono at 16 kHz. SSH read boundaries can split
a sample. EOF on stdin closes the lease. A stalled stream or a changed
foreground also closes it. Media stays separate from terminal input.

Use the [portable protocol vectors](../engineering/fixtures/protocol-v0.json)
and [API contract](RUWAC_API_CONTRACT.md) for terminal and engine
interoperability. Audio travels separately from PTY traffic and checkpoint
state. Each native maintainer qualifies platform audio, signed-in provider
support and lifecycle behavior for their release.

## Acceptance

1. Transfer a generated input signal to the selected process over authenticated SSH. Verify the selected capture device and signal at the remote consumer. Test input conversion, loss and recovery at the formats each supported agent actually requests.
2. Start a Codex voice turn using the native TUI controls, capture generated speech and play a reply locally. Keep the remote terminal process running through a capture stop and restart.
3. Dictate a known phrase into Claude Code and verify the resulting editable prompt. Test supported hold and tap controls, and record any native account or environment restriction. Submission stays under the user’s control or follows the agent’s explicitly selected native mode.
4. Switch between two remote tabs, close a pane, and drop the transport during capture. Verify capture stops, audio cannot reach the other endpoint, and the original PTY remains available for reattach.
5. Exercise a physical microphone, device permissions, idle resource use and typing during capture before claiming desktop acceptance. Generated audio establishes only the transport and device behavior it exercises.

[Codex CLI voice controls](https://learn.chatgpt.com/docs/developer-commands?surface=cli#talk-to-codex-with-voice) · [Claude Code voice dictation](https://code.claude.com/docs/en/voice-dictation)
