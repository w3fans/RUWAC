# RUWAC acceptance status

## Published reconciliation for v0.6.30, 2026-12-24

Release v0.6.30, commit `9f2882ac40d44aa9032371ea45ed44197c6a35a0`,
is the current maintenance baseline. Publication verified 18 assets and
six attested subjects. The signed CLI and desktop RPM pairs passed
verification on Fedora 43, 44, 45 and Rawhide x86_64, and the update was
installed on Fedora 45 while an older engine kept its live terminals.
[Release](https://github.com/w3fans/RUWAC/releases/tag/v0.6.30)

[Release notes](../RELEASE-NOTES.md) and the [changelog](../CHANGELOG.md)
describe each version since v0.6.13. The external and physical checks listed
as open below remain open.

## Published reconciliation for v0.6.13, 2026-12-04

Release v0.6.13, commit `4a110302f503507f97263a099060226df73f7ac4`,
was the maintenance baseline on that date. Publication verified 18 assets and
six attested subjects. The signed CLI and desktop RPM pairs passed
verification on Fedora 43, 44, 45, and Rawhide x86_64. Each Copr build
ran 27 CLI tests. The portable CLI passed installation and smoke checks
in Debian 12/13 and Ubuntu 22.04/24.04 userspaces.
[Release](https://github.com/w3fans/RUWAC/releases/tag/v0.6.13) ·
[Stamped source checks](https://github.com/w3fans/RUWAC/actions/runs/47366182739) ·
[Copr build](https://copr.fedorainfracloud.org/coprs/zvegelj/apps/build/11435103/)

On Fedora 45 the signed CLI showed the Copr-supported commands in both
`ruwac --help` and `ruwac update --help`. The update check reported both
packages current and left their installation records and update status
unchanged. A disposable terminal used v0.6.13 after rollout, and the two
older engines with live terminals retained their process identities.
[Update help change](https://github.com/w3fans/RUWAC/pull/51)

On an isolated Mutter display, the signed v0.6.13 desktop kept both colors
in all 38 checkable rows of dense scrollback after exceeding the engine's
style budget. The same check passed with the v0.6.13 engine and with a
disposable copy of the running v0.4.84 engine binary. An outside-edge
selection in a plain shell reached 67 visual rows in a 38-row viewport.
The fixture checked the selection bytes and confirmed scrolling stopped on
release. Each fixture reported zero remaining test processes.
[Native scroll and selection fixture](../ruwac/tests/integration/selection_history.py)

### SSH endurance and portable updates

The signed Fedora 45 CLI ran for one hour against two isolated OpenSSH
endpoints with 20 windows, four producing sustained output, and eight
simultaneous attachments. The test verified 484 inputs byte for byte,
recovered from 120 forced drops and 120 clean detaches, and preserved the
fixture PTYs. Both engines returned to 52 file descriptors after clients
detached. Their combined peak sampled RSS was 24.5 MiB. This run covers
loopback OpenSSH and terminal clients.

The attested v0.6.12 to v0.6.13 Debian package upgrade passed in Debian
12/13 and Ubuntu 22.04/24.04 userspaces. Each upgrade preserved the old
engine and live shell. The updated CLI continued to send input to the
old engine, and a controlled fixture restart restored session identity
and history under the new engine. Native Proxmox installation remains
an open acceptance case.
[Portable CLI installation](../README.md#ubuntudebianproxmox-cli)

### RDP clipboard and remaining physical checks

The signed v0.6.13 desktop passed 66 byte-exact text transfers in three
authenticated loopback RDP sessions. Tests covered literal backslashes,
Unicode text and emoji in both directions. A separate local check of the
WinPR library shipped with Fedora 45 reproduced escaping in the conversion
used by GNOME Remote Desktop 51.0.
[GNOME clipboard issue](https://github.com/w3fans/RUWAC/issues/13)

Physical microphone and speaker tests, signed-in Codex and Claude Code
voice, and external Windows and GNOME desktop input and clipboard checks
remain open acceptance cases. The generated voice and RDP results below
remain associated with their tested versions.

## Published reconciliation for v0.6.12, 2026-12-04

Release v0.6.12, commit `53943b7295dc761c5c4e664a57dd65162707f060`,
passed the development release checks. Publication readback verified 18
assets and six attested subjects. The signed CLI and desktop RPMs passed
repository and package verification on Fedora 43, 44, 45 and Rawhide x86_64.
The portable CLI passed installation and smoke checks in Debian 12/13 and
Ubuntu 22.04/24.04 userspaces. A native Proxmox installation remains pending.
[Release](https://github.com/w3fans/RUWAC/releases/tag/v0.6.12) ·
[Stamped source checks](https://github.com/w3fans/RUWAC/actions/runs/47326448382) ·
[COPR build](https://copr.fedorainfracloud.org/coprs/zvegelj/apps/build/11434296/)

With the signed Fedora 45 CLI, an authenticated OpenSSH fixture terminated
the local attachment while leaving its outer terminal open. The SSH
transport exited, terminal settings were restored, and a fresh attachment
reached the same remote PTY processes.
[SSH attachment change](https://github.com/w3fans/RUWAC/pull/45)

The Fedora 45 rollout started new work on v0.6.12 and preserved older
engines with live sessions. In an isolated Mutter test, both
`ruwac engine gui` and **Updates → Open updated engine** opened the installed
version from a current desktop attached to an older v0.4.84 engine. Both
paths preserved the old engine socket, PTY PID and saved workspace.

The signed desktop passed two-way audio forwarding over authenticated
loopback SSH using generated stereo audio and isolated Linux audio graphs.
The test also checked disconnect cleanup and device loss. Physical
microphone and speaker checks and signed-in Codex and Claude Code voice
acceptance remain pending. The [clipboard and RDP matrix](RUWAC_CLIPBOARD_RDP_TEST_MATRIX.md)
tracks physical input and external desktop testing separately.

Incoming Unicode clipboard text on the affected GNOME Remote Desktop
configuration remains tracked upstream. The same escape sequences
were reproduced with stock Fedora FreeRDP.
[RUWAC issue #13](https://github.com/w3fans/RUWAC/issues/13)

### Signed desktop and SSH maintenance checks

- **Terminal clipboard and images.** The signed Fedora 45 desktop passed
  nested copy and selection, Wayland middle-click paste, and six native
  image-key checks at each of two display sizes and with a v0.4.84 nested
  client. The checks verified PNG draft contents and absence of submission.
  The nested clipboard and image test corrections preserve the original
  behavior assertions.
  [Nested clipboard fixture](https://github.com/w3fans/RUWAC/pull/48) ·
  [Image-key fixture](https://github.com/w3fans/RUWAC/pull/49)
- **Authenticated SSH.** In generated loopback sessions, the signed desktop
  passed 20 fixture checks from a saved agent launch and 18 from a saved SSH
  terminal launch. Switching views cancelled pending delivery, and reconnect
  preserved the original process. An exact-source helper passed eight
  jump-host and seven transfer-recovery checks. Interrupted SFTP and rsync
  recovery recorded zero authentications to replacement hosts.
  [SSH image fixture](../ruwac/tests/integration/ssh_image_paste.py) ·
  [Recovery fixture](../ruwac/tests/integration/ssh_recovery_identity.py)
- **Remote graphical workspace.** Thirteen distinct RDP checks passed across
  the fixed and negotiated framebuffer runs on an isolated Mutter display.
  They covered text and PNG clipboard, shortcut routing, drag cancellation,
  reconnect and resolution changes. One forced loopback disconnect recovered
  in 601 ms with the neighboring transports and terminal processes preserved.
  The signed desktop also passed 16 Web Preview checks, including original
  SSH identity, redirects, WebSockets and closing a single preview.
  [RDP fixture](../ruwac/tests/integration/rdp_clipboard.py) ·
  [Web Preview fixture](../ruwac/tests/integration/web_ssh_preview.py)

The desktop checks used generated input and an isolated compositor. The
external Windows and GNOME cases, physical input and signed-in voice remain
separate acceptance work in the existing matrices.

### Local terminal typing on signed v0.6.12

The [typing benchmark](../ruwac/tests/benchmarks/typing_latency.py) ran the
signed CLI on a six-vCPU Fedora 45 x86_64 VM alongside GNU Screen 5.0.2 and
tmux 3.8. Each path received 120 ASCII keystrokes in each of three trials per
scenario. The 20-window scenario preloaded 5,000 lines per window. All
4,320 keystrokes completed. Each cell gives the median of the three run-level
p50 and p99 values in milliseconds.

| Quiet windows | Direct PTY p50 / p99 | GNU Screen p50 / p99 | tmux p50 / p99 | RUWAC TUI p50 / p99 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 0.14 / 0.23 | 0.28 / 0.44 | 0.38 / 0.79 | 2.04 / 2.67 |
| 5 | 0.15 / 0.21 | 0.30 / 0.41 | 0.40 / 0.81 | 2.12 / 2.73 |
| 20 | 0.14 / 0.20 | 0.36 / 0.47 | 0.48 / 1.26 | 2.52 / 3.44 |

Median RUWAC daemon RSS was 6.7, 8.3 and 317.9 MiB respectively. The
655.8 MiB peak includes all four test paths and the history prefill. The
test measures local terminal echo. Physical input, desktop painting,
SSH network delay and RDP are outside its scope.

In a warm-cache startup run, signed v0.6.10 and v0.6.12 both reached the first
local TUI grid in about 5.8 ms at the median across 90 starts per version.
The benchmark used a 5 ms polling interval.
[Startup fixture](../ruwac/tests/benchmarks/startup.py)

Use this release as the baseline for reproducing defects and measuring
regressions. Keep the platform and physical acceptance gaps visible when
qualifying later changes.

## Published reconciliation for v0.6.11, 2026-12-04

Release v0.6.11, commit `48b81e6ff21dc5970730c58a4d1e8dfecf3d0ac7`,
passed the 19 development release gates and exact-source quality, privacy
and advisory checks. Release readback verified 18 assets and six attested
subjects. Both Fedora testing RPMs and the per-user bundle direct readers
to the advisory results for their exact source commit.
[Release](https://github.com/w3fans/RUWAC/releases/tag/v0.6.11) ·
[Stamped source checks](https://github.com/w3fans/RUWAC/actions/runs/47306591722)

The signed CLI and desktop RPMs passed repository and package verification
on Fedora 43, 44, 45 and Rawhide x86_64. During the Fedora 45 rollout, a
disposable terminal used the new engine and both older engines with live
terminals retained their process identities. A subsequent
`ruwac update check` confirmed both packages were current and left the
installed package records unchanged.
[COPR build](https://copr.fedorainfracloud.org/coprs/zvegelj/apps/build/11433914/)

With the signed Fedora 45 desktop on an isolated Mutter display, wheel
scrolling preserved both colors in all 43 checkable rows of dense
scrollback against each of the v0.6.11 and v0.4.84 engines. The fixture
exhausted each engine's history style budget. A separate outside-edge drag
in a plain shell reached 68 visual rows in a 43-row viewport, checked
the exact selection bytes, and stopped autoscrolling on release. These
results cover generated PTYs and compositor input. Physical touchpad
behavior and nested RDP clipboard acceptance remain separate cases.
[Controller sizing results](RUWAC_CONTROLLER_SIZING.md)

## Published reconciliation for v0.6.10, 2026-12-04

Release v0.6.10, commit `f9134553225280eb03dd7276a07c0bca324c4732`,
keeps `ruwac update --help` and the read-only status aliases out of the
Fedora package transaction path. Release readback verified 18 published
assets and six attested subjects. The signed Fedora 45 rollout preserved
the older live engine and routed a disposable session to v0.6.10. The
installed `ruwac update check` confirmed both packages were current with
the installed package records unchanged.
[Release](https://github.com/w3fans/RUWAC/releases/tag/v0.6.10) ·
[Stamped source checks](https://github.com/w3fans/RUWAC/actions/runs/47284263873) ·
[COPR build for Fedora 43, 44, 45 and Rawhide](https://copr.fedorainfracloud.org/coprs/zvegelj/apps/build/11433558/)

### One-hour authenticated SSH terminal test

The test used the signed Fedora 45 x86_64 CLI with SHA-256
`6ce6393215c301edddffb23476afc3381243ed2b93b85623e65ffdd9d451445c`.
It ran on Linux 7.3.4 with OpenSSH 10.6p1, using generated terminals over
two isolated loopback SSH servers. It exercised 20 windows, four producing
sustained output, and eight concurrent SSH attachments. Over 3,600 seconds
it verified 484 exact input transactions,
including Unicode, through 120 abrupt transport drops and 120 graceful
detach-and-reattach operations. All 20 pane processes retained their
identities. Both engines returned to 52 open descriptors after the clients
detached.

The test wrote its passing result after both engines stopped. Its shell
launcher then exited with an error. A short repeat with the corrected
launcher passed and exited successfully, and cleanup was verified for both
runs. This covers authenticated OpenSSH transport and persistent PTYs.
External network conditions, physical input and RDP remain separate cases.

## Published reconciliation for v0.6.9, 2026-12-04

Release v0.6.9, commit `aaf06dde73e6afec3b76d1f324b49e82d25d314b`, passed
all 19 required development release gates. Quality, privacy and unsuppressed
advisory checks passed for the stamped source. Release readback verified all
18 published assets and six attested subjects.
[Release](https://github.com/w3fans/RUWAC/releases/tag/v0.6.9) ·
[Stamped source checks](https://github.com/w3fans/RUWAC/actions/runs/47270992158) ·
[Publication workflow](https://github.com/w3fans/RUWAC/actions/runs/47270992138)

The Agents view discovers recognized foreground agent processes on preserved
engines and opens their exact panes. Foreground process evidence identifies
the program and its terminal. Provider activity and approval state remain
unknown without separate provider evidence.
[Preserved-engine agent discovery](https://github.com/w3fans/RUWAC/pull/41)

COPR built and published signed CLI and desktop x86_64 RPMs for Fedora 43, 44,
45 and Rawhide. During the Fedora 45 rollout, a disposable session used the
new engine while the v0.4.84 engine retained its five live terminals and three
attached clients. The installed CLI’s `ruwac update check` reported both
packages current without changing the RPM database. A GTK/Xvfb fixture used
the signed RPM binaries and a disposable v0.4.84 engine to verify foreground
agent discovery, exact pane navigation and refusal to open a stale pane target.
[COPR build](https://copr.fedorainfracloud.org/coprs/zvegelj/apps/build/11433370/)

## Published reconciliation for v0.6.8, 2026-12-04

Release v0.6.8, commit `b2f936208267fa01f379edb603965b6ae15f74de`, passed
all 19 required development release gates. Quality, privacy and unsuppressed
advisory checks passed for the stamped source. Earlier sections retain their
findings for the revisions named there.
[Release](https://github.com/w3fans/RUWAC/releases/tag/v0.6.8) ·
[Stamped source checks](https://github.com/w3fans/RUWAC/actions/runs/47256709749) ·
[Publication workflow](https://github.com/w3fans/RUWAC/actions/runs/47256712226)

COPR built and published signed CLI and desktop x86_64 RPMs for Fedora 43, 44,
45 and Rawhide. During the Fedora 45 rollout, a disposable terminal used v0.6.8
and the preserved engine kept its five live terminals. The installed CLI’s
`ruwac update check` reported both packages current without changing package
state. A GTK/Xvfb fixture using the signed binaries passed local foreground
agent discovery, project filtering and refusal to open a stale pane target.
[COPR build](https://copr.fedorainfracloud.org/coprs/zvegelj/apps/build/11432875/)

Release readback verified all 18 published assets and six attested subjects.
The portable CLI passed terminal lifecycle checks in Debian 12 and 13 and
Ubuntu 22.04 and 24.04 userspaces. Native Proxmox installation and the external
Windows RDP matrix still require acceptance.

### Local terminal typing on signed v0.6.7

The Fedora 45 x86_64 benchmark used signed RUWAC v0.6.7, GNU Screen 5.0.2
and tmux 3.8 on the same host. Each topology received 120 active ASCII
keystrokes in each of three trials per scenario. The 20-window scenario
prepared 5,000 history lines per window first. All 4,320 keystrokes completed.
Each cell gives the median of the three run-level p50 and p99 values in
milliseconds. [RUWAC v0.6.7](https://github.com/w3fans/RUWAC/releases/tag/v0.6.7)

| Quiet windows | Direct PTY p50 / p99 | GNU Screen p50 / p99 | tmux p50 / p99 | RUWAC TUI p50 / p99 |
| --- | ---: | ---: | ---: | ---: |
| 1 | 0.15 / 0.22 | 0.28 / 0.87 | 0.38 / 0.74 | 2.08 / 3.48 |
| 5 | 0.15 / 0.30 | 0.30 / 0.53 | 0.41 / 2.25 | 2.15 / 4.71 |
| 20 | 0.15 / 0.53 | 0.36 / 0.73 | 0.49 / 1.34 | 2.78 / 4.87 |

These measurements cover local terminal echo timing. Physical input, desktop
painting and SSH network latency have separate test cases.

### Voice and physical input

The Linux remote voice transport has generated-audio coverage over
authenticated OpenSSH and PipeWire. Physical microphone and playback, and
signed-in Codex and Claude Code native voice remain separate acceptance cases.
The desktop fixtures use generated peers and disposable sessions. Physical
keyboard, touchpad and clipboard checks are tracked separately.
[Remote voice](RUWAC_REMOTE_VOICE.md) ·
[Clipboard and RDP matrix](RUWAC_CLIPBOARD_RDP_TEST_MATRIX.md)

## Published reconciliation — v0.4.98, 2026-12-01

Release v0.4.98, commit `3148feaf6f0c2d0c8e20bd054c8816e3772a208b`, passed
all 19 development-release gates and exact-commit quality and privacy checks.
The palette optimization reuses a lookup for adjacent identical cells. The
stamped build preserved exact plain and compact wire frames and passed native
plain-shell selection, legacy-client, large-grid, and scrollback checks.
[GitHub release](https://github.com/w3fans/RUWAC/releases/tag/v0.4.98) ·
[Palette change and pre-release benchmark](https://github.com/w3fans/RUWAC/pull/18) ·
[Quality and privacy checks](https://github.com/w3fans/RUWAC/actions/runs/46638328520)

Both x86_64 RPMs reached Fedora 43, 44, 45, and Rawhide in the shared COPR.
The Fedora 45 rollout preserved one running engine and five original
terminal processes. A separate instance of the newly installed engine
completed 16 subscription connect-and-close cycles with an unchanged final
descriptor count.
[COPR build](https://copr.fedorainfracloud.org/coprs/zvegelj/apps/build/11414524/)

All 18 published files and six attestations verified. The portable CLI
passed installation and session lifecycle tests in Debian 12 and 13 and
Ubuntu 22.04 and 24.04 userspaces. Physical input and clipboard, the external
Windows RDP matrix, and native Proxmox testing remain unqualified. The
desktop dependency audit still reports `RUSTSEC-2023-0071`.
[Published asset workflow](https://github.com/w3fans/RUWAC/actions/runs/46638328837) ·
[RustSec advisory](https://rustsec.org/advisories/RUSTSEC-2023-0071.html)

On Fedora 45, three paired runs of each render workload against the exact
installed v0.4.97 and v0.4.98 RPM binaries produced identical frames.
Median mostly blank frame time fell from 0.887–0.920 ms to 0.709–0.739 ms.
In three paired typing runs per workload, the median of run p50s fell
from 2.134 to 1.984 ms with one quiet pane and from 2.331 to 2.159 ms
with 20 busy windows. The median of run p99s rose from 2.766 to 3.160 ms
in the quiet case (limit 3.766 ms) and fell from 5.661 to 4.839 ms in the
busy case (limit 7.076 ms). Both performance checks passed over 3,072
keystrokes with zero timeouts. These measurements cover generated local PTYs
and render RPCs. Physical keyboard-to-display latency remains unmeasured.

## Published reconciliation — v0.4.97, 2026-12-01

Release v0.4.97, commit `e02b7d46568bd779db8bc31f4425fc930a362fa6`, passed
all 19 development-release gates and exact-commit quality and privacy checks.
The remote Fedora launcher checks both installed RUWAC packages and uses the
existing administrator path when DNF5 package state is unreadable to the
connecting user. An isolated Fedora 45 case verified an upgrade through the
shared repository and kept the fixture terminal session alive.
[GitHub release](https://github.com/w3fans/RUWAC/releases/tag/v0.4.97) ·
[Fedora update fix](https://github.com/w3fans/RUWAC/pull/15) ·
[Quality and privacy checks](https://github.com/w3fans/RUWAC/actions/runs/46608229207)

The shared `zvegelj/apps` COPR published the CLI and desktop RPMs for Fedora
43, 44, 45, and Rawhide on x86_64. The Fedora 45 rollout preserved one
running engine and all five original terminal processes. A separate instance
started from the installed package and completed 16 output subscription
connect-and-close cycles with the same final descriptor count.
[COPR build](https://copr.fedorainfracloud.org/coprs/zvegelj/apps/build/11414021/)

All 18 published files matched their digests and six artifact attestations
verified. The portable CLI passed installation and terminal lifecycle checks
in Debian 12 and 13 and Ubuntu 22.04 and 24.04 userspaces. Physical input
and clipboard, the external Windows RDP matrix, and a real Proxmox host
remain unqualified for this release. The desktop audit continues to report
`RUSTSEC-2023-0071`.
[Published asset workflow](https://github.com/w3fans/RUWAC/actions/runs/46608229032) ·
[RustSec advisory](https://rustsec.org/advisories/RUSTSEC-2023-0071.html)

## Published reconciliation — v0.4.94, 2026-11-30

Release v0.4.94, commit `8c16f5f60c0aca7225f0f085abb4300677fde7ee`, passed
all 19 development-release gates and exact-commit quality and privacy CI.
COPR published matching CLI and desktop RPMs for Fedora 43, 44, 45, and
Rawhide on x86_64. The Fedora 45 update preserved the existing engine and
all five live terminal process identities. An isolated check of the
installed CLI passed 16 output subscription connect-and-close cycles, and
its plain and palette render responses matched v0.4.93 in four cases.
[GitHub release](https://github.com/w3fans/RUWAC/releases/tag/v0.4.94) ·
[COPR build](https://copr.fedorainfracloud.org/coprs/zvegelj/ruwac/build/11408091/)

All 18 release files matched their digests and six official artifact
attestations verified. The portable CLI passed on Debian 12 and 13 and
Ubuntu 22.04 and 24.04 userspaces. Physical clipboard, external Windows
RDP, and a real Proxmox host still need acceptance. The desktop RSA
advisory remains visible in the dependency audit.
[Desktop dependency advisory results](https://github.com/w3fans/RUWAC/actions/runs/46332159296)

With a fixed released frontend and generated local terminal input and
output, two 160×50 trials each used 64 input events per engine. Median
latency went from 3.551 to 3.112 ms and from 3.322 to 2.983 ms. The 80×24
trials were mixed. These measurements cover generated local echo.

## Published reconciliation, v0.4.92 (2026-11-29)

Release v0.4.92, commit `3e613c89d98e7c017543449abb3e717b51e7ac88`, passed all
19 release gates. Both RPMs reached Fedora 43, 44, 45, and Rawhide. The Fedora
45 package update preserved the running engine and five live terminal processes.
An isolated socket confirmed the installed engine starts at v0.4.92. All 18
GitHub asset files matched their published digests and six attestations verified.
[GitHub release](https://github.com/w3fans/RUWAC/releases/tag/v0.4.92) ·
[COPR build](https://copr.fedorainfracloud.org/coprs/build/11406962/)

A follow-up test upgraded the attested amd64 CLI from v0.4.91 to v0.4.92 on
Debian 12, Debian 13, Ubuntu 22.04, and Ubuntu 24.04 userspaces. The original
engine and shell kept their process identities. The new CLI reattached and
sent Unicode input to the old engine. A subsequent start of the v0.4.92 engine
recovered both pre-upgrade and post-upgrade output and marked the old pane ended.
Physical clipboard, external Windows RDP, and a real Proxmox host still need
acceptance. The desktop RSA advisory remains visible in the dependency audit.

## Published reconciliation — v0.4.90, 2026-11-29

Release v0.4.90, commit `2050643c1a2633cccf5cbb14f4bc17cb414695cb`, passed
all 19 required source gates and 33 engine lifecycle checks. Automatic
retirement preserves the default engine when its desktop is open, including
an RDP-only workspace. The verified Fedora 45 update preserved the running
engine and all five live terminal process identities. A new local session
can use the installed engine while existing panes continue on the old one.
[GitHub release](https://github.com/w3fans/RUWAC/releases/tag/v0.4.90) ·
[COPR build](https://copr.fedorainfracloud.org/coprs/build/11405798/)

Both RPMs reached Fedora 43, 44, 45, and Rawhide. The 18 GitHub asset files
matched their digests and six attestations verified. The version controller
automatically advances the stable line from `0.4.99` to `0.6.0`. Controller
and package metadata checks covered this rollover. A downstream mOS
installation through the rollover remains untested.

The v0.4.89 TUI optimization reduced terminal output per keystroke in a
controlled one-pane comparison from about 681 to 169 bytes. Measured median
key echo was 2.65 ms with RUWAC, 0.30 ms with Screen, and 0.42 ms with tmux.
These measurements cover generated local terminal input and output.
Physical clipboard, external Windows RDP and Proxmox host acceptance remain
open. The desktop dependency audit still reports the RSA advisory.
[v0.4.89 release](https://github.com/w3fans/RUWAC/releases/tag/v0.4.89)

## Published reconciliation — v0.4.88, 2026-11-29

Release v0.4.88, commit `a1f6992f63f318d853eecd0abcb3c8b05c17e1ac`, passed
all 19 release gates. The installed Fedora 45 CLI and desktop updates
preserved the engine and all five existing terminal process identities.
Both RPMs reached Fedora 43, 44, 45, and Rawhide in COPR. All 18 GitHub
files matched their published digests and six attestations verified.
[GitHub release](https://github.com/w3fans/RUWAC/releases/tag/v0.4.88) ·
[COPR build](https://copr.fedorainfracloud.org/coprs/zvegelj/ruwac/build/11405461/)

The default desktop build dropped the optional smart-card dependencies
including `heapless`. The remaining desktop RSA advisory and maintenance
warnings are reported by the unsuppressed dependency audit. Native
password authentication, reconnect, and GNOME pointer checks passed in
isolated fixtures. Physical clipboard, external Windows RDP, and a real
Proxmox host still require acceptance.

## Published reconciliation — v0.4.87, 2026-11-29

Release v0.4.87, commit `db54aca7d85568fe1a01594e84bed55fbe395b59`, passed
all 19 required release gates and 31 engine lifecycle checks. The new
retirement path checks for sessions and attached clients inside the daemon
and preserves engines that have a desktop endpoint. Existing engines can
continue serving their terminals across a package update. The verified Fedora
45 rollout preserved the old engine and all five original terminal processes,
including their process start times.
[GitHub release](https://github.com/w3fans/RUWAC/releases/tag/v0.4.87)

The 18 published GitHub files matched their digests and all six artifact
attestations verified. COPR published both RPMs for Fedora 43, 44, 45, and
Rawhide. The portable CLI passed tests in Debian 12/13 and Ubuntu 22.04/24.04
containers. Acceptance on Proxmox hardware remains pending.
[COPR build](https://copr.fedorainfracloud.org/coprs/zvegelj/ruwac/build/11405310/)

An isolated one-pane comparison measured 200 local key echoes per frontend.
Medians were 3.01 ms for RUWAC, 0.25 ms for Screen, and 0.36 ms for tmux.
Physical GTK, RDP, and network latency are outside this measurement. The
desktop advisory job still reported the RSA vulnerability and eight
`heapless` warnings. Physical clipboard, GNOME handover, and the external
Windows matrix remain separate acceptance scopes.
[Advisory results](https://github.com/w3fans/RUWAC/actions/runs/46237076489/job/141265368189)

## Published reconciliation — v0.4.81, 2026-11-15

[v0.4.81](https://github.com/w3fans/RUWAC/releases/tag/v0.4.81), commit
`b4a64eb048c396268a3fb535345c8b880b63e8cf`, is delivered. The normal release
workflow passed all 19 required source gates, verified 18 published assets and
qualified the CLI/desktop pair and repository metadata on Fedora 43, 44, 45 and
Rawhide. An authorized Fedora 45 desktop update preserved active GUI, engine
and agent process identities; post-install verification checked 1,117 pinned
proofs. Installed files and running GUI/engine versions can still differ.

The tab-row fill, structural scanner correction and successful SFTP fixture
cleanup described below as the next batch shipped in v0.4.79. v0.4.80 added
checkpoint row reuse for the measured busy-history typing workload. v0.4.81
prevents wide Unicode output in one-column views from stopping the engine and
clips GTK painting and pointer hits to each pane's visible rectangle.

The actual published Fedora CLI and portable CLI each passed 40 narrow/wide
real-PTY cycles with the same child process. Isolated GTK controls verify the
divider paint/hit correction. Published portable packages also passed install,
PTY, persistence, reinstall and removal checks in Debian 12/13 and Ubuntu
22.04/24.04 userspaces. The 2,400-key frontend and busy-history comparisons
passed their recorded latency, CPU and memory gates; these are generated local
measurements, not physical GTK, RDP or WAN latency claims.

The headless advisory check is clean. The desktop RSA finding
`RUSTSEC-2023-0071` and three maintenance warnings remain unsuppressed; the
advisory job is not green. Physical clipboard/input, real GNOME handover,
Windows acceptance on the established validation path and an actual Proxmox
host remain unqualified. These outstanding acceptance scopes do not impose a
blanket development-release freeze. The dated historical sections below are
retained unchanged.

## Published reconciliation and next maintenance — 2026-11-15

v0.4.78, commit `b5474d26913aba3380feddef36724453894a57a4`, is delivered.
All 19 source gates, 18 published assets, 24 runtime/native phases, four COPR
targets and four portable CLI userspaces passed. The 2,400-key comparison
passed latency, CPU and memory limits. A verified Fedora desktop update
preserved nine existing process identities; 947 pinned proofs verified after
installation. The rustix warning is resolved; RSA and maintenance findings
remain unsuppressed. Physical clipboard, GNOME handover, Windows and Proxmox
acceptance remain separate open requirements.

The next maintenance batch addresses the owner's unused tab-row space,
publishes the qualified structural scanner correction used to distinguish
0.4.78's numeric-address false positive, and removes successful SFTP fixtures'
repeatable bulk data. The published 0.4.78 GUI reproduces the unused-row case
in an isolated native compositor. Candidate native, source, package and
published-artifact checks are required before claiming these changes delivered.
Historical sections below retain their original evidence and limitations.

## Published reconciliation and dependency maintenance — 2026-11-14

v0.4.77, commit `11eee6fa0d1570106da4f73424418067ba106321`, is delivered.
All 19 frozen source gates, 18 downloaded assets with six attestations,
24 published-artifact acceptance phases, four COPR repositories and four
portable CLI userspaces passed. The 2,400-key comparison passed latency,
CPU and memory budgets. The verified Fedora desktop update preserved all
nine existing application process identities. These remain isolated fixture
results, not physical clipboard, GNOME handover, Windows or Proxmox acceptance.

Current maintenance updates rustix 1.1.5 to the upstream patched 1.1.6 for
RUSTSEC-2026-0486. The isolated lockfile audit against the recorded advisory
database removes that warning; fresh build, runtime, audit and publication
checks are still required. Cargo reselects existing Windows-only dependency
edges in errno, gio-sys and tempfile within their declared ranges, without
changing those packages' versions or checksums. Windows runtime validation
remains pending on the established R7 path. The separate RSA finding and
maintenance warnings remain unsuppressed.

The dated sections below retain their original evidence and limitations.

## Published reconciliation — 2026-11-14

v0.4.76, commit `2d75780cb26d979067ef24bcaca477824285d807`, is delivered.
The dated candidate sections below retain their original scope and are not
current publication blockers. All 19 frozen source gates, 18 downloaded assets
with checksums/provenance, 24 actual-public acceptance phases, four COPR targets
and four portable CLI userspaces passed. An authorized Fedora desktop update
preserved active GUI, engine and agent process identities.

The published RDP client passed the generated clipboard-timeout case for
61 seconds, including native keyboard input, framebuffer change, stale reply
rejection and saved-profile reconnect with restored transfers. The published
frontend also passed the 2,400-key latency/CPU/memory regression comparison.
These do not certify physical Claude selection, a GNOME greeter, external
Windows interoperability, physical Proxmox or busy-history latency.

Publication verification exposed a binary-scanner false positive in a duplicate
LLVM fallback-address word. A reviewed structural check qualified the exact
published artifacts without suppressing a policy term. The current maintenance change integrates that check
in the public scanner; private literals and unknown instruction/table forms
must continue to fail. Its source and publication gates remain required. Known dependency
advisories remain open and unsuppressed.

## RDP clipboard timeout candidate — 2026-11-14

Baseline: v0.4.75, `90841a300e5e13b86909c412deb6ab056b4505a0`.
An isolated authenticated RDP peer reproduced a healthy desktop closing when
its clipboard data response arrived after the ten-second deadline. The
candidate disables CLIPRDR transfers until explicit reconnect, invalidates
pending callbacks and ignores late responses without closing display/input.
A generated saved-profile regression passed a 61-second connection check,
changed framebuffer, native keyboard delivery, local clipboard preservation,
stale-offer rejection and reconnect with restored clipboard transfers.
All 277 desktop unit tests and ten selected native RDP regression groups pass.

These are isolated Mutter input and generated loopback-peer results. They do
not reproduce a physical GNOME greeter or certify external Windows/Fedora
interoperability. Other handover/network failures remain unqualified. Normal
release gates and actual published-artifact checks are still required; this
section records candidate evidence and does not claim published delivery.
Owner GUI processes, engines, terminal programs and RDP sessions were preserved.

## Input regression investigation — 2026-11-13

Baseline: v0.4.74, `2da3e92368578017251ba40440842810ddbae93f`.
An isolated native Wayland/real-PTY test reproduced an application-owned
PRIMARY selection that could be pasted with the mouse but could not be copied
with Ctrl+Shift+C. The candidate lets explicit keyboard copy promote that
view's approved selection while retaining focus, pane, serial and ownership
checks. New input, a new selection, focus loss and ownership changes invalidate
it; Ctrl+C without a current selection remains an application interrupt.
A delayed-IPC native negative control also reproduced an interrupt while an
approved selection was loading; the candidate queues explicit copy until that
bounded, same-pane response arrives.

The candidate reserves Alt+M for Machines and Alt+digits for workspace tabs;
other plain Alt letters pass to the application. Agents remains available from
its button. Native input checks cover exact Alt+A/X/S bytes, keyboard copy,
interrupt restoration and stale-selection refusal. Existing native word and
Shift-selection coverage remains separate from physical hardware acceptance.

Repeated GNOME RDP handovers remain under investigation. Read-only live
metadata showed “GNOME handover limit reached”; corresponding server logs
recorded transport failures and aborted handovers. This is not a verified
inactivity timeout diagnosis. Keep bounded handover-loop protection and
one-use redirect tokens; do not increase retries, restart live desktops or
claim this input patch fixes the disconnections. The recovery counter may
retain an earlier attempt after a view reconnects.

These are candidate results, not a new publication or physical acceptance.
The normal release controller and full exact-source gates still apply.

## Source reconciliation — 2026-11-08

Published baseline: v0.4.72, `da6b856b56b700157ad70c12d0dc422053200631`.
Releases v0.4.57–v0.4.72 delivered remote Web Preview, palette frames,
event-driven terminal wakeups, bounded clipboard/image paths, selection
autoscroll and word selection, stable tabs, terminal recovery controls,
source COPR packages and a portable CLI/DEB lane. The dated v0.4.56 assessment
below is historical; its unshipped-feature statements are not the current backlog.

The independent 2026-11-08 audit was source-only. Physical input, multi-host
clipboard/RDP, endurance, a real Proxmox host and controller-owned GTK sizing
remain separate acceptance work. The RSA advisory remains unsuppressed.
Development patch releases continue through the existing controller and gates;
remaining milestone acceptance is not a release freeze. Each candidate needs
its own exact-source receipts and publication checks.

Future shortcut evaluation: consider a short second-digit window for Alt+11,
Alt+22 and similar access beyond ten tabs, while ordinary Alt+3 acts immediately.
The precise mapping and accidental-repeat behavior need evaluation before coding.

## Current source reconciliation — 2026-11-04

Reviewed source: `338c53e40ae0ce12b530d8d64dc54eecd9638f58`. The tagged source baseline is
v0.4.56, commit `a4be3f60dc12667e2e3bf5c727ba1b8b0ae7de7c`.
This update reconciles source and retained evidence; it runs no new runtime,
physical-device or external-host acceptance. Later release candidates require
separate acceptance and publication checks.

| Increment | Implemented / source evidence | Qualification boundary |
| --- | --- | --- |
| v0.4.53 | Non-sizing CLI/SSH viewer (`--viewer` / `-O`), canonical PTY preservation and older-daemon refusal; dependency maintenance. | Retained delivery at `9a8553788a1a683bab61e4dda28f251af5cd30ae`: 19 frozen categories, nine public assets, 28 actual-public runtime phases, nine selection cases, two offline Codex drafts and four companion suites. This supersedes the *unreleased candidate* wording in the dated v0.4.52 entry below. |
| v0.4.54 | Claude Code image draft attachment; source-built Fedora/COPR packaging; retirement of competing per-user command links while keeping running engines. | Source changes exist. This reconciliation does not certify every provider, package upgrade or live installation. |
| v0.4.55 | Copy machine action beside Save, opening the new copy for editing; remote Fedora installation/update through COPR. | Source behavior is documented in the changelog; real distribution and session-preserving upgrade acceptance remains distinct. |
| v0.4.56 | DNF metadata refresh and repository restriction for remote package checks/updates. | The pinned cloud audit records published source and exact-commit quality/privacy success with the RSA advisory job failing separately. No fleet-wide or clean-security qualification follows. |
| After v0.4.56 | Public CI invokes real-PTY viewer and older-daemon refusal fixtures; ordinary untagged pushes skip source publication; Claude paste supports older daemons and shortened ready footers. | Source at the reviewed commit contains these changes. Their presence is not a completed v0.4.57 release or a new public-artifact acceptance receipt. |

The [viewer contract](RUWAC_VIEWER_SIZING.md) distinguishes hosted real-PTY gates
from the separately qualified authenticated SSH fixture. A viewer accepts input:
it excludes sizing votes and is not an authorization barrier. Desktop viewer
controls, controller takeover/release and pan/fit remain open.

Remaining work is ordered in the [cloud work plan](RUWAC_CLOUD_WORK_PLAN_2026-11-04.md).
Remote-service dialog and typing instrumentation have separate maintainer branches;
do not duplicate them or describe them as shipped. Generic cross-machine Wayland
PRIMARY, physical/external clipboard and input, endurance, complete distribution
qualification and the unsuppressed RSA finding remain open. Preserve the dated
receipts below; their candidate statements describe their original checkpoints.

## Released v0.4.52 — reconciled 2026-10-31

Commit `fca85c5ec0bc5a22a1895d363458fc9e025bb940` completed all 19 frozen
categories, nine public-asset checks, 25 actual-public runtime phases, nine
selection-delay/cancellation cases, two offline Codex draft-image cases and four
companion suites. Six guarded installations preserved configurations and live
process identities; final fixture and bounded-unit checks on seven hosts passed.
See the [v0.4.52 release](https://github.com/w3fans/RUWAC/releases/tag/v0.4.52).

This release includes queued RDP wheel impulses, asynchronous history-copy
intents with context/timeout/size refusal, healthy-terminal advisory indicators
and exact-version release-note guards. Physical-device, external Windows,
busy-output/target-change and endurance qualification remain separate. The known
RSA advisory remains unsuppressed; this is not a clean security qualification.

The next unreleased candidate adds explicit non-sizing CLI/SSH viewers and
updates crypto-bigint/ctutils. Sixteen real PTY/TUI cases, three authenticated SSH
cases, published-v0.4.52 compatibility refusal, headless/desktop units and focused
focus/style/recovery/nesting/projection regressions pass. Its complete frozen
gate, public artifacts and installation qualification have not run. These
candidate results do not establish a new delivered release or full controller
sizing. See [viewer scope](RUWAC_VIEWER_SIZING.md).

## Released v0.4.51 — reconciled 2026-10-29

Exact commit `dba654e86a738299e51f26a6f32d37ea8e787012` completed all
19 frozen acceptance categories. Nine downloaded public assets passed checksum,
provenance and packaging qualification. The downloaded binaries passed 24 runtime
phases, two actual offline Codex draft-image cases and four companion suites.
Six scoped installations preserved configurations and then-current live process
identities. Final fixture and bounded-unit scans on seven hosts were clear.

The new projection regression covers seven cases, including hidden-pane output,
visible output and explicit/stale refresh. The same hidden-output assertion fails
against released v0.4.50. A controlled 19-pane/four-client workload measured quiet
render traffic falling from 4.65 MB/s to 3.4 KB/s; checkpoint writes did not improve.
Generated Mutter tests additionally exercised held-Shift drag with smooth and
discrete wheel events in both directions on the released v0.4.50 GUI. This is
isolated native input, not an owner physical-device or fast-release-delay pass.
Older canonical history still contains text/wrap metadata rather than full styles.

Hosted [quality/privacy](https://github.com/w3fans/RUWAC/actions/runs/40955489364)
and [tagged build](https://github.com/w3fans/RUWAC/actions/runs/40955489060)
passed for this commit. The advisory job failed separately on known RSA0071;
maintenance and yanked-version warnings remain recorded. libz-sys 1.1.31 fixes
the newly detected RUSTSEC-2026-0418. No RSA reachability proof, clean security
qualification, physical gesture matrix, external Windows pass or endurance pass
is implied. See the [v0.4.51 release](https://github.com/w3fans/RUWAC/releases/tag/v0.4.51).

The [2026-10-29 audit response](RUWAC_AUDIT_RESPONSE_2026-10-29.md)
tracks remaining findings. Later code changes require their own qualification;
this receipt does not qualify an unreleased candidate.


Public results summarize qualification without publishing host identities, accounts,
network topology, credential references or operational troubleshooting. Detailed
receipts and original reports are archived privately outside Git.

## Delivered v0.4.43 — reconciled 2026-10-25

Commit `1d49ae20a1e0b42be3312171fe9ee50da513c012` passed all nineteen
required frozen categories, integrity/provenance checks for all nine public assets,
and twelve runtime phases on actual published binaries. The runtime phases cover
headless operation, sessions, native clipboard/tab/reconnect behavior, PRIMARY
epochs, original-endpoint routing, packaging reproducibility, terminal ergonomics,
Web Preview, SSH Web Preview, RDP clipboard ordering, new-terminal desktop
environment and image paste. Qualified installations preserved configurations and
existing GUI, daemon and terminal process identities; GUIs need reopening to load
the installed update. These results qualify the scoped release, not the whole
product requirements ledger.

The optional native GNOME Shell 50 selection companion additionally passed managed
installation (28 checks), Unicode (21), ownership guards (33), startup failures
(11) and standalone package/schema checks against the final local and actual
published binaries. Counts overlap. This uses isolated compositors, generated
peers, authenticated loopback SSH/RDP and explicit remote GTK input relays. It does
not prove the physical or external-host clipboard matrix. Account publication
permission and per-connection approval remain explicit; installation does not
enable them automatically.

Owner feedback confirms scrolling, terminal-tab selection paste and automatic
GNOME sign-in after reopening v0.4.40, and screenshot paste into Codex in a fresh
desktop-launched v0.4.42 shell. These are specific journeys, not blanket acceptance.
One isolated native Ctrl+V run received no payload; the unchanged focused retry and
actual-public suite passed. The original failure remains retained with cause
unresolved. An earlier prototype SessionMode restoration refusal also remains
tracked; later successful isolated cycles do not establish its cause.

Physical input/clipboard-manager timing, actual cross-machine application PRIMARY,
external Windows interoperability, controlled recovery cycles, the segmented
one-hour soak and the observed development workflow remain open. The RSA advisory
is unsuppressed. Hosted quality, privacy and release-build jobs passed for this
commit; the advisory job failed separately. See the
[v0.4.43 release](https://github.com/w3fans/RUWAC/releases/tag/v0.4.43).

The older sections below retain their original evidence scope. References to an
unreleased epoch or native-selection candidate are historical and do not undo
later release receipts; they also cannot qualify later changed code.

## Released v0.4.40 baseline — reconciled 2026-10-24

Commit `5b62c3404397bd7591e5f5c9351a77ff96178619` completed all nineteen
required frozen acceptance categories. All nine published assets passed integrity,
provenance and installation qualification; nine actual-public runtime phases
passed, including terminal ergonomics, RDP clipboard ordering and native Web Preview
with original-SSH routing. The eight terminal ergonomics cases cover full-screen
wheel up/down, click-only mouse mode and offset splits as well as clipboard/SIGINT
and inline history. These are generated native input and authenticated fixtures,
not a physical keyboard/touchpad or external-provider conversation pass.

Actual owner external GNOME sign-in, Windows interoperability, physical Wayland
input, clipboard-manager persistence and generic cross-host Wayland PRIMARY
injection remain unqualified. The RSA advisory remains unresolved; see
[dependency security](RUWAC_DEPENDENCY_SECURITY.md). Reopening after installation
loads the new GUI while preserving daemon-owned terminal processes; reconnecting
RDP after reopening is an accepted boundary.

New changes after this baseline require their own frozen acceptance and public
artifact qualification. In particular, the current remote-selection epoch fix is
development work, not part of the v0.4.40 receipt.

## Historical prepublication notes and earlier evidence

The notes below retain what was known before v0.4.40's final release. References
to a changed candidate or a run still required are historical and do not undo the
completed baseline above. They also cannot qualify a later changed candidate.

Prior published baseline (2026-10-23): v0.4.39, commit
`8e792df38731a1b6c11a9896f965ca33de4023b2`, completed all 16 required frozen
local gate categories, retained 72 runtime/artifact groups, and verified all nine
published assets and their install/runtime qualification. This is scoped operational
qualification, including generated/authenticated loopback input. Physical cross-host
selection paste, real clipboard-manager persistence and the reported external GNOME
login remain unconfirmed. The advisory job reported three vulnerabilities on that
release; see the dependency security ledger. Its source and installed artifacts are
available on the [v0.4.39 release page](https://github.com/w3fans/RUWAC/releases/tag/v0.4.39).

The terminal/clipboard/Web Preview development candidate has changed beyond that
release. Historical evidence below does not qualify it: a new complete frozen run
and the additional interaction/browser checks are required before publication.
The current gate adds `terminal-desktop-ergonomics`, `rdp-clipboard-ordering`
and `web-preview` to the historical requirements. These require executed
keyboard/inline-scroll, clipboard event-order/backpressure, and native browser
plus original-SSH preview evidence. Current preflight includes 194 desktop
unit/transport tests, native terminal key/scroll checks, and real WebKit/OpenSSH
HTTP/WebSocket lifecycle checks. A complete source/binary-frozen run remains
mandatory; passing preflight or older GNOME reconnection checks cannot substitute
for that run. The release adapter refuses publication without all nineteen gates.

Native terminal preflight also reproduces and fixes dropped wheel events in a
full-screen mouse-reporting PTY application: wheel up/down, click-only mouse mode
and a right-hand mixed split require exact widget-local coordinates. The failing
baseline received pointer motion but no wheel input. The corrected eight-check
terminal suite passes; this is generated application input, not an authenticated
provider conversation or physical touchpad acceptance.

The Web fixtures use an owned Mutter compositor, native GDK keyboard/pointer
callbacks, real WebKit pages and generated OpenSSH identities. Two generated SSH
servers on one fixture host advertise the same loopback port through a test-only
process-local port translation. This proves connection/origin isolation, not a
separate-machine or physical-input result. Checks cover browser/terminal
clipboard and Ctrl+L isolation, mixed splits, ephemeral storage, explicit
restoration, changed-profile cancellation and stale-forward refusal. Closing a
preview preserves its original SSH PTY. Physical clipboard-manager persistence,
external HTTPS development servers and the complete physical-input matrix remain
separate qualification limits.

Stabilization reconciliation (2026-10-20): this table retains historical evidence
through v0.4.31; historical PASS rows do not qualify the changed candidate.
Changed candidates require a complete final source/binary-frozen stabilization
run. Historical rows alone leave that candidate run **NOT RUN**; the project
release adapter requires its current executed receipt before publication.
Unexecuted preflight work is not a pass. External Windows, physical Wayland input and live provider
acceptance remain **BLOCKED** until the corresponding authorized resource and
executed evidence are available. Generated loopback controls cannot satisfy them.
RDP reconnection after GUI reopening is explicitly accepted; cross-process RDP
transport preservation is not a completion requirement.

The project release adapter requires a configured frozen acceptance runner and
its receipt before publication. `scripts/acceptance-gate.py` checks every required
technical gate, hashes of the current source and compiled applications, executed
evidence hashes, and the staged source again before commit. Missing, failed,
blocked or preflight-only required gates hold publication. External/physical
resource gates remain separate and can keep full product acceptance incomplete.
Hosted source publication also waits for exact-commit quality/privacy checks;
dependency advisories remain separate and unsuppressed.

| Area | Result | Scope |
| --- | --- | --- |
| SSH terminal image-paste delivery | NOT RUN (final stabilization candidate) | Thirteen existing real SSH/GDK delivery and cancellation groups remain covered. Private launch preflight adds saved-action capture, frontend restart, local-split isolation, real ended-connection Reconnect and daemon replacement: 18 groups each for agent, plain SSH and agent with an older engine. Synthetic key-event probes establish actual owned-seat focus before claiming clipboard or testing deactivation. Owner-confirmed provider use remains separate from generated receivers. |
| Persistent SSH/agent launch identities | NOT RUN (final stabilization candidate) | Six storage/recipe units and three 18-group native journeys cover daemon-bound private records, original pane/PID, explicit provider metadata, real SSH, restart, reconstructed reconnect and replaced engines. The final frozen suite additionally exercises selecting the saved agent pane from a local split and the worker's membership refusal test. No retroactive binding of legacy sessions or external OpenSSH-configuration tracking is claimed. |
| Quick host menus, tab identity and status | PASS | Ten preflight native GTK/Wayland groups, including actual synthetic-seat Alt+M/Alt+A in both Map keys modes with collapsed actions, hostname tab titles and cached full-colour indicators. Final stamped qualification repeats these groups with an added idle-redraw guard. |
| Installation discovery and manual | PASS | 28 generated bundle/installer contracts, owned legacy-launcher migration, resource collisions and real `man` rendering; final RPM payload/lifecycle checks verify installed manual and app icon. |
| Explicit SSH key-access review | NOT RUN (final stabilization candidate) | Implicit startup/periodic probes and endpoint creation have been removed in the candidate. The explicit review requires Check, selection, confirmation and fresh source/trust/key inputs. Current OpenSSH and native GUI qualification is required; prior automatic-discovery evidence does not qualify this replacement. |
| Compact machine and saved-host agent actions | PASS | Eight real GTK/Wayland groups: one-row SSH/Codex/Claude/Kimi actions, explicit separate SSH setup, cancellation, saved-host/recent menus, install/key-authorization confirmations, real synthetic-seat keyboard chords, close/reopen geometry and session identities, and separator pixels after pane repaint. No external connection or key grant in this fixture. |
| Agent installation bootstrap | PASS | Nine generated download/availability/failure contracts and real official Codex, Claude and Kimi installation in separate disposable user homes, each followed only by `--version`. No provider login, model request or external-host deployment claimed. |
| CLI split dividers and status colour | PASS | Real kernel PTYs and nested RUWAC rendering, horizontal/vertical divider glyphs, intact application corners and canonical light-blue status colours. New engines reserve divider cells; preserved older engines keep their original layout. |
| Exact session identities and scoped closure | PASS | Ten actual CLI usability groups including repeated GUI-style names, exact-ID attachment, optional explicit session flag, ambiguity refusal and closure of only the selected generated session. |
| CLI/TUI login-shell compatibility | PASS | Eighteen actual startup groups against current and isolated older daemons, real Bash profile loading, named/detached/Screen creation, TUI window/split commands, unchanged custom argv, retained reattach PID and authenticated loopback SSH endpoint-local shell resolution. Ten synthetic discovery cases; no external-host claim. |
| Natural terminal grid bounds | PASS | Real kernel PTYs up to the 262144-cell boundary; large coloured replies, nonmutating invalid-size refusals, TUI resizing and shared-client sizing; larger checkpoint recovery and previous-reader refusal without file changes. Existing older daemons keep their limits. |
| Native large terminal canvas | PASS | Actual GTK/Wayland on an owned 4K virtual compositor: exact requested window geometry, allocation-to-grid-to-kernel agreement, all four rendered corners at 400×103 cells, repeated resizing and same child process. No physical desktop claim. |
| Clipped CLI status controls | PASS | Shared width-aware drawing and hit targets; actual PTY clicks on clipped Unicode labels and hidden-window arrows with current/older daemons; mouse-reporting application receipts distinguish local bar clicks from forwarded application events. |
| Split-pane exit collapse | PASS | Twelve real PTY/native GTK groups against current and isolated older daemons: two concurrent TUIs, GTK-only cases, full viewport, repaired focus, exact input bytes, nested survivors and attachment after exit. Completed split history follows ordinary pane-close semantics. Normal attached final exit now removes its completed session; explicit restored or previously ended history remains available until `-wipe`. |
| Terminal shell startup and exit | PASS | Real PTYs, native GTK and an isolated older daemon: explicit login-shell argv in new tabs/windows/splits, real Bash profile/rc, live-window fallback, acknowledged final-window/session removal, safe dead-window cleanup and explicit retained history |
| GTK Ctrl+A routing | PASS | Real tmux configured with Ctrl+A receives a single prefix; local RUWAC GTK prefix is Ctrl+Alt+A; CLI prefix remains Ctrl+A |
| CLI status controls | PASS | Actual bottom-row SGR clicks select windows; lowercase horizontal and vertical split shortcuts create persistent panes; nine CLI regression groups |
| Initial Dynamic RDP framebuffer | PASS | Native Save & Connect at three window sizes, actual Secret Service and loopback CredSSP, decoded-size traces exclude fallback frames; queued cancellation before worker startup and background connection preserve selection, clipboard and neighboring transports. External desktop placement remains separate. |
| Reconnect framebuffer dimensions | PASS | Initial client-size-aware authenticated loopback peer, three reconnects at 1400×868, bounded trace of decoded sizes excludes transient smaller frames after settling; external Windows window-placement remains unverified |
| Saved-profile reconnect controls | PASS | Four mapped editor/Save & Connect cycles, centered disconnected overlay without viewport change, targeted tab reconnect and preserved neighbor transports; synthetic unmapped-dialog GTK limitation remains documented |
| About and donation link | PASS | Native dialog construction; independently decoded static QR points to dedicated public support page; no payment submission, invoicing or payment credentials in RUWAC |

| Scrollable, collapsible machine groups | PASS | 123 generated profiles without pagination, native disclosure, search reveal/restore, preference preservation and restart persistence |
| RDP drag release and viewport stability | PASS | Actual authenticated loopback left/right release receipts, GTK gesture cancellation, tab-switch release, zoom remapping and preserved pan; synthetic input, external physical reproduction remains separate |
| Bulk Remmina metadata import | PASS | Generated native/legacy/Flatpak profiles; confirmation, cancellation, changed-file refusal, duplicate skipping and credential exclusion |
| Dynamic RDP and local host shortcuts | PASS | Owned Mutter 50.5, twenty Display Control reactivations and allocation-driven resize storm; real GDK Ctrl+Alt+Home and Ctrl+Alt+Enter events release focus and enter/exit fullscreen without reconnecting |
| Header Controls and optional dock | PASS | 32px native header; popover preserves terminal/RDP allocation, explicit dock takes layout space; synthetic GTK callbacks |
| Screen CLI aliases and readable session list | PASS | Eight real PTY groups including full-width bottom status through normal and beyond-limit physical resizes, detached/shared sessions, automation title, control-key navigation and kill cancellation; full GNU Screen language remains unsupported |
| Desktop appearance and font metrics | PASS | Six actual rendered background pixel checks, saved schema-3 preferences and PTY dimensions changed by font size; unavailable fonts fall back to Monospace |
| Remote agent launch configuration | PASS | Native SSH profile saves commands/backend; generated command/quoting tests; no real agent account or external remote installation claimed |
| Persistent remote agent session reuse | PASS | Thirteen actual loopback SSH/PTY groups: concurrent creation, detach, same-process reattach, independent sessions, three named agent windows in one shared session, exact input isolation, ended-history retention, exit without input fallback, adding an agent to an existing session and duplicate/unsafe-lock refusals; generated agents only |
| Remote CLI installation and external agent launch | PARTIAL | Verified prebuilt installation and prerequisite repair are recorded on authorized Linux hosts. Authenticated external native provider journeys remain separate from generated receivers and installer version checks. |
| Weston popup-after-resize compatibility | BLOCKED | Weston 15.0.1 exited in popup positioning on two owned displays; Mutter qualification is recorded separately; no physical desktop pass inferred |
| Strict warnings-as-errors desktop lint | NOT QUALIFIED | Existing GTK deprecation/dead-code warnings remain. Ordinary hosted Clippy passes; it does not establish warnings-as-errors qualification. |
| Automatic GDM sign-in | PASS (selected Fedora journeys) | Recorded authorized login/handover journeys and owner confirmation cover selected hosts. General GDM variants and physical mouse/resize acceptance remain separate; no new real login is implied by a synthetic regression. |
| Named CLI creation/reattachment, window titles and concurrent clients | PASS | Actual generated local PTYs; exact-name and recursion safeguards; two simultaneous clients |
| Nested prefix routing | PASS | Two through five real RUWAC layers and native GTK with actual tmux; synthetic GTK callbacks |
| Remmina default discovery | PASS | Generated native/legacy/Flatpak profiles; read-only source and explicit metadata import; credentials excluded |
| Verified opt-in system RPM updates | PASS | Official signed workflow provenance, actual Fedora DNF, generated fault tests, native GTK controls and isolated system timer; physical authorization remains separate |
| Persistent terminal daemon, CLI, Screen navigation and history | PASS | Rust units and real generated PTY fixtures |
| Independent attached-client selection, zoom and input | PASS | Disposable daemon, two real TUI clients, generated raw receivers; shared PTY sizing, closed-target repair and scoped/global deduplication |
| Native GTK profiles, SQLite migration and credential separation | PASS | Generated profiles, disposable Secret Service, isolated compositor |
| RDP authentication, framebuffer, text/PNG clipboard and focus ownership | PASS | Authenticated IronRDP loopback fixtures with generated credentials |
| Fedora RDP sign-in and bidirectional text/PNG clipboard | PASS | Authorized Fedora RDP host; GNOME Remote Desktop 50.2 / GDM 50.3; simulated local input |
| Windows RDP authentication and framebuffer | PASS | Windows test host; single authenticated connection |
| RDP latency, CPU and memory comparison | PASS | Authenticated same-endpoint RUWAC/FreeRDP X11 fixture, ten alternating trials and fifty actual observed frames per client; external/physical and 3K scopes remain separate |
| Windows dynamic display and external clipboard matrix | BLOCKED | Qualification incomplete |
| Single-operation large native clipboard paste | PASS | Actual 1 MiB GDK transfer and daemon/PTy Unicode fixture; one bracket pair, staging/ownership/limits/expiry; synthetic GTK callback |
| Desktop clipboard deadlines and stalled-provider cancellation | PASS | Real GDK/GIO on owned Wayland; generated incomplete provider, kernel-stream recovery and partial-file cleanup |
| SSH/SFTP integrity, progress, cancellation and persistence | PASS | Isolated authorized fixtures; generated files and keys |
| Explicit SSH jump routing and separate gateway/target trust | PASS | Two disposable OpenSSH servers; eight actual transport groups and four native editor groups |
| Remote agent image transport/consumption | PASS | External CLI route and native loopback route; complete external native launcher remains unqualified |
| PRIMARY and native middle-click dispatch | PASS | Real GDK/Mutter protocol, generated text, synthetic click dispatch, SGR routing and Shift bypass; physical input remains separate |
| Physical GTK/Wayland mouse, keyboard and touchpad acceptance | PARTIAL | Owner confirms tab shortcuts and selected copy/paste workflows, including selection sharing. The complete current-version mouse, resize and touchpad matrix remains unqualified; automated input does not substitute for it. |
| Upstream Fedora testing RPM payloads and private transactions | PASS | Actual separate core/desktop packages, executable versions, launcher/notices and prior-release upgrade/removal; private RPM database uses host libraries and --nodeps |
| Clean Fedora desktop DNF install/upgrade/rollback/remove | PASS | Fresh pinned Fedora 44 RAM filesystem, actual published RPMs, real dependency resolution without --nodeps; daemon, PTY child and generated private configuration survive |
| RPM signing/repository and complete binary security qualification | BLOCKED | Workflow provenance is distinct from a signed Fedora repository; desktop RSA advisory remains open |
| Desktop rustls security patch | UPDATED | Lockfile pins upstream-patched 0.23.46 for RUSTSEC-2026-0346 through RUSTSEC-2026-0349; authenticated TLS, clipboard and certificate regressions are mandatory release gates. The independent RSA finding is not suppressed. |
| Desktop RSA dependency advisory | FAIL | RUSTSEC-2023-0071 remains unsuppressed |

These results describe the published implementation baseline. In-progress codec
experiments do not establish Windows resize acceptance or full stable qualification.

Reproduce portable tests after building into a separate build directory:

```sh
cargo test --locked --workspace --manifest-path ruwac/Cargo.toml
cargo test --locked --manifest-path ruwac/desktop/Cargo.toml
python3 ruwac/tests/integration/client_focus.py --binary "$CARGO_TARGET_DIR/release/ruwac" --evidence "$EVIDENCE_DIR"
python3 scripts/test-privacy-check.py
python3 scripts/public-files.py --tracked
python3 ruwac/tests/integration/test_gdm_recognition.py
python3 ruwac/tests/integration/test_updates.py
```

Native authenticated clipboard fixtures are driven by
`ruwac/tests/integration/rdp_clipboard.py --help`. They generate their own loopback
server, disposable credentials and isolated clipboard state. Never point synthetic
credential or destructive fixture tests at production accounts.

Build and publication use the existing `build.sh` and `release.sh` adapters; the
installed controller assigns versions. GitHub source archives contain source,
not a claim of qualified Fedora binaries. Historical references are audited
separately and remain unchanged pending owner approval.

Reproduce PRIMARY and click dispatch with test-only Mutter, D-Bus and Python GObject dependencies:

```sh
python3 ruwac/tests/integration/primary_wayland.py \
  --binary "$CARGO_TARGET_DIR/release/ruwac" \
  --gui "$CARGO_TARGET_DIR/release/ruwac-desktop" \
  --evidence "$EVIDENCE_DIR" --spawn-owned-display
```

The fixture creates and stops its own compositor and child processes. Its
`--owned-display` mode refuses the normal user desktop runtime and requires an
explicitly named test display. Synthetic callbacks qualify protocol and dispatch
behavior, not physical mouse or touchpad operation.

One combined RDP stress run timed out during reconnect and resize. Isolated and
repeated combined tests passed. The cause of that intermittent failure has not
been established; it remains recorded in private qualification evidence.


## Ordered terminal output and process exit

One reader owns all output publication and the end event. After observing the
owned process exit it drains ready bytes before publishing end; a continuous
inherited writer is bounded by an 8 MiB post-exit drain. Later background output
does not alter ended history. Temporary closure/reopening of standard streams
retains output and the actual exit code. Readiness uses a separately owned
close-on-exec descriptor, prepared before child creation.

Owned Linux PTY cases include delayed callbacks, final bursts through 1 MiB,
closed/reopened streams and continuous inherited writers. The real daemon/CLI
fixtures retain exit, live-sibling selection, ended-history reattachment,
independent focus and crash recovery. The actual 128-pane metadata fixture also
passes with a 1,024-descriptor limit. These are generated local processes, not
external-provider or physical-input acceptance. Existing engines are preserved
and require deliberate replacement before using this backend implementation.


## Server identity before file authentication — 2026-10-20 preflight

Two independently trusted generated OpenSSH servers reproduce alias redirection
between transfer preparation and recovery. The previous adapter authenticated
to the replacement before refusing its different key. Current preflight checks
require zero replacement-server authentications for SFTP Resume, remote Discard
and rsync Recovery, while restoring the original endpoint still succeeds.
A server/trust rotation during a prepared rsync copy also yields zero replacement
authentications, preserves the destination and cleans its owned staging. A fresh
copy to the restored original server succeeds.

Seven real protocol groups pass with current journals and with journals created
by the earlier qualified adapter. Existing SFTP resume/encrypted-key, rsync file
and recovery suites also pass. These are owned loopback servers, generated keys
and files, with bounded process cleanup. They do not claim external server or
physical input acceptance. The normal frozen source/binary gates and actual
published artifact checks remain required for distribution.
