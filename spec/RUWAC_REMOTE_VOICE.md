# Remote terminal voice

## Proposed behavior

From a RUWAC Desktop SSH terminal, the user can explicitly share a local microphone with the selected remote coding agent. Codex uses its native voice controls and plays the conversation back through the local audio device when its CLI build and session support voice. Claude Code uses its native dictation controls where that client and account support the selected environment.

The first platform target is Linux desktop to Linux SSH. The two agents require independent acceptance. The Codex control is `/voice` or `F8`. Claude Code hold mode uses repeated keypresses sent by the terminal. Its tap mode can submit a prompt under Claude Code's own rules. RUWAC leaves those controls and submission decisions with the agent. Ordinary keyboard input, image and text paste, and existing shortcuts keep their behavior.

Claude Code documents a local microphone requirement and excludes ordinary SSH sessions. Verify native eligibility with the actual client even when it detects the forwarded device. If its native eligibility check prevents the flow, a separate local dictation path can insert an editable transcript through RUWAC's existing paste mechanism. That path needs its own acceptance and explicit disclosure of any transcription service used.

## Session and audio ownership

- The user enables microphone sharing for one selected terminal. Show its active state and provide a stop control. Capture stays off on connection, workspace restore and reconnect until the user opts in.
- Bind audio to the terminal's existing verified SSH endpoint and the selected agent launch. Audio uses a separate bounded stream on that authenticated route. Keep audio data away from PTY input, scrollback and daemon checkpoints.
- Stop capture, discard queued audio and remove temporary endpoints on stop, tab switch, focus loss or transport loss. A stale callback cannot reopen capture or deliver audio to a newly selected pane.
- Use an audio device scoped to the agent process on the remote host. Keep the system audio configuration and live terminals intact. Existing agents keep running, and voice can be enabled for a subsequent explicitly configured launch.
- Keep audio buffers bounded and ephemeral. A slow audio receiver can cause a reported audio interruption while terminal input continues. Status and test receipts contain device and transport state without recording spoken samples.

## Linux audio transport candidate

Use a private PipeWire graph on the desktop with a PulseAudio Unix socket. Forward that socket through the selected terminal's existing SSH master and expose the remote capture and playback devices through a process-scoped audio configuration. Keep the listener in an owned private directory. Verify the master's kernel identity before forwarding, and fail if the master disappears. Stop shuts down the private audio endpoint to disconnect open clients and cancels the SSH forward to refuse new clients.

On Fedora, the desktop needs a working PipeWire PulseAudio-compatible session,
WirePlumber, and the PulseAudio client tools. An SSH host running an ALSA
client needs the distribution's ALSA PulseAudio plugin. Fedora packages it as
`alsa-plugins-pulseaudio`. The plugin is needed on the SSH host even when its
audio is played on the desktop. RUWAC uses a process-scoped configuration, so
the SSH host does not need a system-wide audio server for voice sharing.

Generated input reached a process-scoped ALSA device over a verified master in six runs on Fedora. The exercised formats were 16 kHz signed 16-bit mono and 48 kHz float stereo. A fresh client was refused after every cancellation. The tests used the standard ALSA PulseAudio plugin from a signature-verified Fedora package in a temporary directory. A separate 16 kHz run also stopped an already-connected recorder by shutting down the private audio endpoint and confirmed that the same SSH master could still run a command. Three playback runs sent a generated 48 kHz signed 16-bit mono signal from a remote ALSA client and matched the full signal at the local private PipeWire sink. The fixtures establish the device, transport and revocation paths. Native agent tests, physical microphone and speaker tests, and the full desktop session lifecycle remain separate qualification cases.

The same desktop build passed isolated GTK tests on X11 and Weston Wayland
using generated SSH and audio children. Both agent controls started muted.
Switching tabs, focusing the other view in a split, or activating another
window stopped sharing while the original terminal remained live. Returning
focus kept audio off until explicitly enabled again. A separate generated
stereo test used real OpenSSH and PipeWire in both directions. Signed-in agent
voice and physical devices still require acceptance.

## Acceptance

1. Transfer a generated input signal to the selected process over authenticated SSH. Verify the selected capture device and signal at the remote consumer. Test input conversion, loss and recovery at the formats each supported agent actually requests.
2. Start a Codex voice turn using the native TUI controls, capture generated speech and play a reply locally. Keep the remote terminal process running through a capture stop and restart.
3. Dictate a known phrase into Claude Code and verify the resulting editable prompt. Test supported hold and tap controls, and record any native account or environment restriction. Submission stays under the user’s control or follows the agent’s explicitly selected native mode.
4. Switch between two remote tabs, close a pane, and drop the transport during capture. Verify capture stops, audio cannot reach the other endpoint, and the original PTY remains available for reattach.
5. Exercise a physical microphone, device permissions, idle resource use and typing during capture before claiming desktop acceptance. Generated audio establishes only the transport and device behavior it exercises.

[Codex CLI voice controls](https://learn.chatgpt.com/docs/developer-commands?surface=cli#talk-to-codex-with-voice) · [Claude Code voice dictation](https://code.claude.com/docs/en/voice-dictation)
