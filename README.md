# RUWAC

A Rust remote workspace with persistent terminals: one daemon owns PTYs; replaceable TUI and JSON clients control sessions, windows and stable panes.

Implemented: persistent daemon-owned children, independent attached-client focus, nested horizontal/vertical splits, zoom, paged scrollback, private Unix IPC and a separate compiled GTK desktop. The desktop supports keyboard marking/search, real GDK clipboard transport, private PNG staging and an embedded IronRDP client. Targeted real Windows authentication/framebuffer and Fedora GNOME service/login/display tests pass; saved mixed layouts can preserve a live Fedora RDP transport. Local and authenticated SSH Codex PNG draft attachment is implemented. Physical input, broader external clipboard, broader interoperability and qualified Fedora packaging remain open; see the completion matrix for exact acceptance scope. Private ended-history recovery after daemon loss is implemented with the limits below.

## Start here

RUWAC combines a terminal multiplexer with a native Linux remote-work desktop.
Use the CLI over SSH, the GTK desktop for saved machines and RDP, or both against
one persistent terminal daemon. Closing a frontend detaches it; your terminal
programs keep running until they exit or you explicitly stop them.

- **Try it:** [download a release](https://github.com/w3fans/RUWAC/releases/latest),
  then follow [Fedora testing RPMs](#fedora-testing-rpms),
  [Ubuntu/Debian/Proxmox CLI packages](#ubuntudebianproxmox-cli), or the
  [source installation](#install-and-open-the-workspace).
- **Learn the controls:** [first terminal session](#first-terminal-session),
  [desktop navigation](#desktop-navigation-and-diagnostics),
  [RDP and saved machines](#native-machine-and-rdp-controls), and
  [image paste](#pasting-screenshots-and-clipboard-text).
- **Develop it:** [build and test](#build-and-test-from-source),
  [repository map](#repository-map), [contribution guide](CONTRIBUTING.md), and
  the [current development index](spec/RUWAC_CLOUD_INDEX_2026-11-04.md) (reading
  order, source map and open work, usable with GitHub access alone).
- **Get help:** [report a problem](#feedback-and-bug-reports), read the
  [security policy](SECURITY.md), or [support development](https://idz.si/bs/ruwac-donate.html).

### Release and support status

RUWAC is an **engineering preview**. Release assets include upstream Fedora 44
x86_64 testing packages and bundles; these are not official Fedora repository
packages. Starting with v0.4.71, releases also include a headless Linux x86_64
CLI archive and Debian package, tested in Ubuntu 22.04/24.04 and Debian 12/13
userspaces. This does not qualify the GTK desktop or a physical Proxmox host. A version number or passing fixture is not a claim
of production security or universal RDP interoperability.

Linux desktop releases starting with v0.6.0 use stable RSA 0.10.0, which
addresses the RSA timing advisory RUSTSEC-2023-0071. The unsuppressed
advisory scans passed for v0.6.4. The scan still records maintenance warnings.
[v0.6.4 advisory check](https://github.com/w3fans/RUWAC/actions/runs/47133639885/job/144349741259) ·
[dependency assessment](spec/RUWAC_DEPENDENCY_SECURITY.md)
The headless workspace keeps its own lockfile and does not depend on IronRDP,
GTK or RSA. Read [acceptance status](spec/RUWAC_ACCEPTANCE_STATUS.md) for the
scope of tests and remaining limitations.

Updates preserve terminal processes and saved configuration. Reopen the GUI to
load updated code; RDP connections reconnect after reopening. Already running
programs and daemons keep the code and environment they started with.

**Preferences → Restore previous workspace on startup** is on by default.
Closing the desktop saves the tab layout and leaves terminal processes running.
Opening it again reconnects to those sessions. Turn this off to start with a
fresh workspace. You can still attach to existing terminals through **Sessions**.

When the updated engine has no saved layout, startup offers detached workspaces
on older engines. You can also use **Preferences → Restore from older engine…**
in the updated desktop. Close the older desktop and detach its clients first.

* **Reopen live** opens the old workspace in a separate window. Programs,
  connections and process IDs stay on their original engine.
* **Move to fresh shells…** lists the sessions for review. After confirmation,
  RUWAC starts one new local shell per eligible session, restores terminal tab
  titles and splits alongside your current tabs, and saves the new layout.
  It then closes the listed old panes and retires the older engine if empty.
  Save your work first. This ends old jobs and SSH connections. Shell state,
  working directories and scrollback do not transfer. Commands are never replayed.
  Sessions outside the saved layout and sessions containing ended or restored
  panes stay on their original engine.

To check which engine your terminals actually use, run `ruwac engine status`.
It reports both the installed CLI and the running engine without starting or
restarting anything. The GUI terminal footer also identifies a preserved older
local engine. An installed update does not change existing terminal processes.

On Fedora COPR installations, `ruwac update check` and **Updates → Check for
Fedora package updates** refresh the shared repository and list newer versions
for installed RUWAC packages. `ruwac --host HOST update check` queries the same
information on an authenticated SSH endpoint. Use `--json` for automation.

After updating, open **Updates → Open updated engine**, or run `ruwac engine gui`. This opens a separate
GUI window with its own socket, workspace and durable terminal history. Your
original window and terminals keep running. Programs stay on the engine that owns them. For terminal-only use, `ruwac engine new` returns argument arrays for
launching a new session or GUI; retain the included `RUWAC_STATE_FILE` setting
when reconnecting so engine restarts recover the same history. For the normal
per-user route, `ruwac engine activate` starts the installed engine from an
existing terminal and reports the active route. Run
`ruwac --host HOST engine activate` for the same action on an updated SSH
endpoint. Checkpoint
selection stays with that frontend/engine and is cleared from new PTY shells. A custom
`RUWAC_STATE_FILE` must be unset before requesting a separate engine.

New local sessions can start on the updated engine while existing sessions stay
on their original engine. When the CLI selects a running engine for new work,
it retires older engines that support automatic cleanup and have no sessions,
attached clients or desktop endpoint. To stop an engine that still holds ended
sessions, use an external terminal (outside RUWAC):

```sh
ruwac engine show
ruwac --socket /path/to/old-engine.sock engine stop
```

Use the exact socket listed by `engine show`. Engines that support safe stop
refuse while they still own live terminals or have attached clients. Closing a
GUI only detaches its views. Existing plain-text recovery checkpoints cannot
recover discarded colors. New styled history requires a matching updated engine
and GUI.

For engines that support confirmed restart, select the exact socket from
`engine show` and run the command from an independent terminal.

```sh
ruwac --socket ENGINE_SOCKET engine restart
ruwac --host HOST --socket REMOTE_ENGINE_SOCKET engine restart
```

Review the listed sessions, panes and clients. Type `restart` followed by the
displayed PID to end those live PTYs and start the installed engine on the same
socket. Saved history reopens read-only. Cancel to leave the engine running.
In the desktop, open **Updates → Restart…** for the selected engine from a
window on another engine. With an older engine, finish its running work and
detach before using the idle stop command.

`ruwac --host HOST engine status` checks an updated remote CLI and its running
engine through the existing verified SSH route. Older remote CLIs need updating
before they can provide this report; no remote engine is restarted automatically.

## Ubuntu/Debian/Proxmox CLI

Starting with v0.4.71, each tagged release builds the portable **CLI only** in
parallel with the Fedora packages. One x86_64 binary targets glibc 2.35 or newer.
The same Debian package is installed and exercised in pinned Ubuntu 22.04,
Ubuntu 24.04, Debian 12 and Debian 13 containers before publication. Tests cover
Unicode PTY input, native terminal attach/detach, history recovery and package
reinstallation without restarting the existing engine or shell. Debian userspace
coverage is useful for Proxmox; actual hypervisor-host acceptance remains pending.

Install the latest published CLI package on an x86_64 host:

```sh
(
  set -eu
  repo=https://github.com/w3fans/RUWAC
  release=$(curl -fsSL --proto '=https' --proto-redir '=https' \
    -o /dev/null -w '%{url_effective}' "$repo/releases/latest")
  case "$release" in
    "$repo/releases/tag/v"*) version=${release##*/v} ;;
    *) printf '%s\n' 'Could not resolve the latest RUWAC release.' >&2; exit 1 ;;
  esac
  printf '%s\n' "$version" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$'

  download_dir=$(mktemp -d)
  trap 'rm -rf -- "$download_dir"' EXIT
  cd "$download_dir"
  package="ruwac_${version}-1_amd64.deb"
  base="$repo/releases/download/v$version"
  curl -fsSLO --proto '=https' --proto-redir '=https' "$base/$package"
  curl -fsSLO --proto '=https' --proto-redir '=https' "$base/$package.sha256"
  sha256sum -c "$package.sha256"

  if [ "$(id -u)" -eq 0 ]; then
    apt install "./$package"
  else
    sudo apt install "./$package"
  fi
)
```

After installation succeeds, check the installed version and start a session:

```sh
ruwac -v
ruwac -S work
```

The package installs the CLI and its documentation. The package does not restart running
RUWAC engines. Use `ruwac engine status` to distinguish installed and running
versions. Follow the same download/install steps for subsequent releases: there
is **no RUWAC APT repository yet**, so `apt upgrade` alone cannot fetch them.

For an installation without root, download
`ruwac-VERSION-linux-x86_64.tar.gz` and its `.sha256` companion, verify the checksum,
extract it, and copy its `bin/ruwac` to a directory on your PATH such as
`~/.local/bin`. The archive includes dependency license notices and a source
manifest. Releases also include an OS test receipt and Sigstore provenance for
the archive, Debian package and receipt. ARM binaries are not provided by this lane.

## First terminal session

After installation, start a named session:

```sh
ruwac -S demo
```

Run your normal shell commands. Press **Ctrl+A, then d** to detach, list sessions
with `ruwac -ls`, and return with `ruwac -r demo`. Typing `exit` in the last shell
ends the session. The GUI opens with `ruwac gui`; use **New term**, **Machines**
(**Alt+M**) and **New RDP** to open your workspace. GUI prefix shortcuts use
**Ctrl+Alt+A** by default; terminal applications keep ordinary Ctrl+A.

### Attach from a smaller terminal without resizing shared work

List sessions with `ruwac -ls`, then attach using its stable session ID:

```sh
ruwac attach --session session_ID --viewer
ruwac --host SSH_HOST attach --session session_ID -O
```

`-O` is the short form of `--viewer`. A viewer keeps typing, window/pane navigation,
copy mode and local zoom, while its terminal dimensions do not vote in shared PTY
sizing. Its status bar says **Viewer** and shows the canonical size and any
cropping. The first implementation crops to the local terminal; use **Ctrl+A, [**
for history/copy mode. Local pan/fit and controller takeover remain future work.

A viewer cannot create/close shared panes or windows or change split ratios,
because those operations can resize other applications. Use an ordinary attachment
for shared layout changes. Viewer exits retain shared ended history.

Both local and SSH paths require a daemon advertising this capability. An older
daemon is refused before attachment; there is no automatic ordinary-attach fallback.
Updating installed files preserves existing daemons, so their running applications
keep their original code. Ordinary attachments keep the existing minimum-size
policy. See [viewer sizing](spec/RUWAC_VIEWER_SIZING.md) for scope and limits.

## Build and test from source

Clone the repository and work on a branch:

```sh
git clone https://github.com/w3fans/RUWAC.git
cd RUWAC
git switch -c my-change
```

Install a current Rust toolchain with Cargo, rustfmt and Clippy, plus Python 3.
The Fedora desktop build also needs native development libraries. The following
is the package set used by the Fedora quality workflow; skip desktop libraries
when working only on the headless core:

```sh
sudo dnf install git cargo rust rustfmt clippy gcc gcc-c++ pkgconf-pkg-config \
  gtk4-devel libadwaita-devel webkitgtk6.0-devel openssl-devel libssh2-devel \
  sqlite-devel python3
```

Build output and test evidence should live outside the checkout. Start with the
independent core (no graphical login is required):

```sh
export CARGO_TARGET_DIR="$(mktemp -d)"
export EVIDENCE_DIR="$(mktemp -d)"
cargo build --locked --manifest-path ruwac/Cargo.toml
cargo test --locked --workspace --manifest-path ruwac/Cargo.toml
python3 ruwac/tests/integration/spike.py \
  --binary "$CARGO_TARGET_DIR/debug/ruwac" --evidence "$EVIDENCE_DIR"
```

For the desktop, use the same target directory:

```sh
cargo build --locked --manifest-path ruwac/desktop/Cargo.toml
cargo test --locked --manifest-path ruwac/desktop/Cargo.toml
"$CARGO_TARGET_DIR/debug/ruwac" gui
```

The GUI command locates the sibling `ruwac-desktop` binary. Run it from your
actual graphical login for desktop clipboard access. Compilation and unit tests
do not replace real RDP, clipboard or physical keyboard testing.

To try terminal changes without attaching to your normal daemon, use a separate
socket in a private runtime directory:

```sh
export RUWAC_SOCKET="$(mktemp -d)/demo.sock"
"$CARGO_TARGET_DIR/debug/ruwac" -S development
# After detaching, return to this same daemon:
"$CARGO_TARGET_DIR/debug/ruwac" -r development
```

Keep that directory while its daemon is in use. Save your work and end test
shells before cleaning it up; do not remove another session's socket or kill
unrelated RUWAC processes. See [CONTRIBUTING.md](CONTRIBUTING.md) for format,
Clippy, integration and privacy checks. Public Cargo builds do not require the
maintainer's private release tools.

## Repository map

| Path | Purpose |
| --- | --- |
| `ruwac/crates/ruwac-core` | Session, window and pane state |
| `ruwac/crates/ruwac-daemon` | Persistent daemon and request handling |
| `ruwac/crates/ruwac-pty`, `ruwac-term` | PTYs and terminal emulation (both under `ruwac/crates/`) |
| `ruwac/crates/ruwac-cli`, `ruwac-tui` | Commands and terminal frontend (both under `ruwac/crates/`) |
| `ruwac/crates/ruwac-protocol`, `ruwac-clipboard` | Shared protocol and clipboard helpers (both under `ruwac/crates/`) |
| `ruwac/desktop` | Separate GTK/libadwaita workspace, RDP, SSH and Files |
| `ruwac/tests/integration` | PTY, remote connection and desktop acceptance drivers |
| `scripts` | Source inventory, installation, package and verification tools |
| `spec`, `docs` | Architecture, requirements, acceptance and development plans |
| `.github/workflows` | Contributor checks and release automation |

## Feedback and bug reports

Open a [GitHub issue](https://github.com/w3fans/RUWAC/issues) with the version
(`ruwac -v`), distribution, desktop/session type (Wayland or X11), steps to
reproduce, expected behavior and actual behavior. For remote problems, include
the client/server versions and whether the problem is in a terminal or RDP tab.
Mention whether the GUI was reopened after updating. Sanitized screenshots and
a small reproduction help; remove credentials, host details and clipboard data.
Report security vulnerabilities through [SECURITY.md](SECURITY.md).

For a contribution, fork the repository, create a focused branch, run the relevant
checks and open a pull request explaining the change and test results. First-time
contributors may need a maintainer to approve GitHub Actions. Maintainers review
and release changes; contributors do not need production credentials or release
access. See [CONTRIBUTING.md](CONTRIBUTING.md) and
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

The sections below provide the detailed feature and compatibility reference.

## Native engineering prerelease

The retained headless core has named target-specific commands and an optional compiled Rust GTK4/libadwaita client, with real GDK text clipboard transport and private PNG staging. See [the implementation and evidence report](spec/RUWAC_INTEGRATION_SPIKE.md), [ADR-001](spec/RUWAC_ARCHITECTURE_ADR.md), and [acceptance limits](spec/RUWAC_ACCEPTANCE_STATUS.md). Targeted authenticated RDP, image attachment and upstream testing-package acceptance are implemented; broader external-host interoperability, physical PRIMARY testing and official Fedora packaging qualification remain open. See the linked acceptance records for the exact tested scope.


The desktop is a separate Cargo workspace. Build it with `cargo build --locked --release --manifest-path ruwac/desktop/Cargo.toml`, using the same external CARGO_TARGET_DIR as the core. `ruwac gui` starts the sibling `ruwac-desktop`; Python GI is retained as a test oracle. Native dependencies are optional; only the desktop workspace includes IronRDP. After updating, close and reopen the desktop to load its new code: an already running GUI keeps its previous version. Daemon-owned terminal sessions remain available to reattach; RDP desktops reconnect after reopening. See the current engineering reports before treating fixture success as desktop acceptance.

Optional automatic GNOME sign-in requires local `python3-pillow`, `tesseract` and `tesseract-langpack-eng`. Enable it under the saved profile’s GNOME User Login section. The supported English Fedora GDM flow is verified on an authorized host; unknown screens and changed focus stop input. See [GNOME login behavior](spec/RUWAC_GNOME_LOGIN.md).

The desktop inventory uses system SQLite through rusqlite. Fedora desktop builds also require `sqlite-devel`; the installed desktop requires the SQLite runtime library. The headless daemon and CLI require neither. Private `machines.sqlite3` is canonical storage; `machines.json` remains a compatibility bridge for older windows. Conflicting or malformed storage is preserved and unsafe writes are refused. Closing old editors before concurrent edits avoids races with older releases that do not participate in SQLite transactions.

Release versions use numeric `major.minor.patch`, with odd minor numbers for beta and even minor numbers for stable. Repeated releases in the same lane advance the patch. Historical suffix tags are retained as earlier numbering mistakes; subsequent releases follow the numeric policy.


Launch the desktop from the same external build directory and socket:

```sh
"$CARGO_TARGET_DIR/release/ruwac" gui --session session_ID
# Repeated --session IDs on ruwac-desktop open additional persistent tabs.
```

Create windows with Ctrl-Alt-A c, split with Ctrl-Alt-A S or |, move between panes with Ctrl-Alt-A Tab, and zoom/restore with Ctrl-Alt-A z. Drag dividers to change persistent ratios. Ctrl-Alt-A [ opens canonical history: arrows/hjkl, Page Up/Down, g/G, Space to mark, Enter to save internally, / to search and Escape to return. Ctrl-Alt-A ] pastes that buffer. Ctrl-Shift-C/V use desktop CLIPBOARD separately. Ctrl-Alt-A d detaches; opening the same session again retains running programs and layout. Plain Ctrl-A is forwarded to the terminal application.

Double-click a word in a GUI terminal to select it into the mouse-selection
clipboard; hold Shift when an application handles mouse input. The terminal
client also copies double-clicked words in ordinary shell panes into its session
buffer and mouse selection. Applications that request mouse input keep their
normal double-click behavior. Unicode graphemes and genuine soft wraps stay
intact; Ctrl-Shift-C uses desktop CLIPBOARD separately.

Private configuration may set RUWAC_SCROLLBACK_LINES (default 50000) and RUWAC_SCROLLBACK_MIB (default 256; approximate cell budget). Copy view has an 8 MiB cap with visible truncation. RUWAC_SHORTCUTS remaps GTK accelerators for prefix/copy/paste; RUWAC_KEYMAP remaps prefix commands. Both remapping variables contain JSON objects, for example `RUWAC_SHORTCUTS='{"prefix":"<Control>b"}'` and `RUWAC_KEYMAP='{"x":"z"}'` (x invokes zoom). The TUI supports Control prefixes and prefix-command remapping. `v` toggles rectangular selection, `w/b/e` move by Unicode words, and `n/N` repeat searches. Oversized selections and cancellation preserve the existing internal buffer. See client help for the current configuration.

“New RDP tab” opens the in-process client. Supply an authorized host:port, username, a Secret Service profile reference and optional trusted CA PEM. The lookup uses attributes application=RUWAC and profile=the reference; secrets are not stored in the project. System certificate/hostname validation is mandatory. Fit/native/stretch/fullscreen and explicit send-key actions are implemented. Text and PNG CLIPRDR works in both directions with five clipboard policies, explicit send/receive and remote paste. Authenticated loopback sessions are tested; dynamic resizing is qualified against authenticated loopback sessions; external Windows/GNOME hosts remain unqualified.

If the remote clipboard stops responding, RUWAC disables clipboard transfers for
that connection while keeping the desktop and keyboard available. It reports
this in the connection status. Use **Reconnect** to enable clipboard transfers
again; late clipboard replies are ignored until then.

“Machines” toggles the sidebar; Alt+M searches names, full groups, endpoints and tags. Favorites and recent-use filters are available. All matching profiles appear in one scrollable list; group headings collapse or expand their machines. Choose a Remmina file explicitly to preview approved nonsecret metadata, then import it. The keyring checkbox copies available saved service passwords into RUWAC's Secret Service entries; existing RUWAC passwords are retained. Certificates and private key files are excluded. To update an existing endpoint's metadata, preview the file, explicitly select its endpoint identity, and use Review merge into selected endpoint. Review the field changes before Apply; local IDs, credential references, trust/key paths and preferences are preserved. Active endpoints and changes made after review require closing tabs or reviewing again. Cancel leaves metadata unchanged; Undo restores the previous private library. RDP entries open native tabs; SSH entries create daemon-owned SSH terminals. Native profile editing and Set/replace/forget credential controls are implemented.

## Use Codex voice over SSH

1. On the computer with the microphone, select your microphone and speakers in Sound settings.
2. In RUWAC, choose **Open remote agent…**, the SSH machine, **Codex** and the **RUWAC** backend.
   Keep the default command and check **Enable audio controls in a separate agent session**.
3. Choose a conversation. Click **Share microphone and speakers** and wait for confirmation.
   Give the remote audio devices a moment to connect, then press **F8** or enter `/voice`
   in a Codex session with voice access. Codex handles the conversation and sends voice
   data to its service. Use `/voice stop` and stop sharing when done.
4. Sharing stays on between turns. Leaving the pane stops it. To resume, share again
   before restarting voice. An ordinary SSH terminal cannot gain the private audio
   connection retroactively.

On supported Linux hosts the launcher uses `ruwac codex-voice` to resume Codex with
a private PipeWire connection. An older desktop with audio controls can use that
command directly in **Command** against an updated host. Custom commands and older
hosts retain their original launch. The adapter needs Python 3, Codex, PipeWire
with its ALSA plugin, WirePlumber, `dbus-run-session`, `pacat` and `pactl` on the SSH
host. On Fedora install `pipewire-alsa` alongside the [audio prerequisites](spec/RUWAC_REMOTE_VOICE.md#optional-fedora-setup).
The remote computer needs no physical sound hardware. The test used the Codex
0.177.4 voice helper, generated audio, OpenSSH and a local WebRTC peer. Account
access and physical microphone quality depend on your setup.

## Dictate into a terminal

Choose a terminal, open **Main menu → Dictate…** and select **Start recording**.
Choose **Stop and transcribe**, edit the draft and select **Paste into terminal**.
RUWAC pastes one line without sending Enter. This also works inside existing
SSH or agent terminals. The pasted text goes to the foreground program and
can appear in its history. Audio stays on the desktop running RUWAC.

Recording uses the desktop's default microphone through `pactl` and `parec`.
Select the input in Sound settings first. If you connect over RDP, enable
microphone redirection in the connecting client and reconnect if supported.
**Open WAV…** accepts a local 16-bit PCM recording (mono or stereo, 8–48 kHz).
Both paths accept up to 60 seconds. Losing dialog focus during capture cancels
the recording. Closing the dialog discards the draft.

For offline recognition, install [whisper.cpp](https://github.com/ggml-org/whisper.cpp/releases/tag/v1.8.3)
and place `whisper-cli` in your PATH or `~/.local/share/RUWAC/dictation/`.
Place the multilingual [ggml-base.bin](https://huggingface.co/ggerganov/whisper.cpp/blob/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-base.bin)
model in that directory. The tested model's SHA-256 is
`60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe`.
These optional files are installed separately. RUWAC does not download them
or contact a transcription service. Native agent voice controls remain separate.

## Pasting screenshots and clipboard text

Press **Ctrl+V** to attach a screenshot to a ready Codex, Claude Code, or Kimi
Code draft in a supported terminal. This includes local and supported nested
RUWAC sessions. Use an image-capable model in Kimi Code. When no image route
applies, the terminal application receives Ctrl+V as a control key.

Use **Ctrl+Shift+V** for explicit desktop clipboard paste. For an explicit
screenshot attachment, choose the agent's PNG action in **Controls**. It can
select the PNG from a clipboard offering both text and an image.

In a supported saved SSH terminal, RUWAC sends the PNG through the original
connection to the selected pane. The remote path route inserts the private PNG
path into that pane. Managed Kimi uses the agent's clipboard image reader.

Changing tabs, panes, active window, endpoint configuration or clipboard owner
cancels pending path delivery. A new image paste supersedes the previous one.
RUWAC never redirects the result to the newly selected terminal. An interrupted
operation may leave a complete private PNG in the remote cache; it does not
submit a provider turn or claim that a model has consumed the image.

New saved terminal and agent launches own a private OpenSSH control connection.
Implicit image paste opens another channel on that same authenticated connection;
it does not resolve the bookmark or jump configuration again. The socket owner
must be the original pane's SSH process. Missing, closed or replaced connections
refuse image upload without a new-network fallback; reopen the bookmark explicitly.

The remote receiver verifies the byte count and SHA-256 before reporting readiness.
The local uploader authorizes publication only while its cancellation ticket and
deadline remain valid. EOF or cancellation before that commit removes the temporary
upload. A later clipboard/focus change can leave an already committed private PNG
in the cache, but cannot redirect or paste its path into another terminal.

The original connection uses the selected OpenSSH route and verified host identity.
Saved SSH passwords and key passphrases stay in Secret Service; background image
paste does not open authentication dialogs or approve new host keys. Use the
normal connection setup when authentication needs attention. The byte count and
SHA-256 must match before an owned 0600 PNG is published in the remote owned
0700 cache directory. Temporary uploads are removed on ordinary failure.

The current receiver expects a Linux shell and standard coreutils on the remote
host. It bounds stdin, both output pipes and process exit with one deadline.
New saved SSH and agent launches retain their endpoint, provider and original
pane association across frontend restarts and independent windows. The private
catalog is bound to the running daemon and its pane/process identities. A new
local split does not inherit that SSH image destination. The Agents menu selects
the recorded window and pane. If the agent is still running on a preserved
engine, its row shows the engine version and opens a separate window connected
to that engine. Opening it preserves the agent and the other clients’ active
panes. Use **Updates** to see installed and running engine versions.

The Agents menu also lists local terminals whose foreground process is named
`codex`, `claude` or `kimi`. Search by provider, machine, session or the
observed working directory. RUWAC checks that the process is still in the same
pane before opening it. The entry reports terminal activity, with the agent’s
provider state shown as unknown.

Changed or deleted connection identities refuse image delivery and require
opening the current bookmark. Restoring launch metadata never starts a session
or an agent. Older sessions without launch metadata remain available through
Sessions; their endpoint is not guessed.

Reconnect rebuilds the explicit launch recipe with the current installed client.
Agent commands and backend choices are retained as nonsecret launch settings;
passwords and key passphrases remain in Secret Service. The catalog contains no
generated SSH argv or duplicate credential references. Private storage is bounded;
a failure to save is shown while the live connection remains usable. Changes to
external OpenSSH configuration do not redirect an existing protected image channel;
explicit reconnect uses the current configuration. Older catalog entries without
a protected transport remain usable as terminals and require reopening the bookmark
for implicit image uploads. A replaced
daemon gets a separate catalog; recovered ended histories are not treated as
verified live SSH connections.

## Machine workspaces and Files

Use Machines → New machine / endpoint or Network groups / defaults, and Edit beside an endpoint. Add endpoint retains the machine identity; duplicate creates new identities and credential references. Set/replace/forget credentials use system Secret Service. Metadata Undo restores the previous private library. RDP connects inside its tab. The SSH Terminal action opens a persistent terminal; use the separate Files action to open the native SFTP/rsync view. Files verifies known_hosts before authentication and offers navigation, upload/download, explicit overwrite and progress. Pause transfer retains a private journal and partial; Pending transfers… resumes or explicitly discards the selected job. Resume verifies the original server key before authentication, even if an SSH alias redirects to another trusted server; it also verifies the source, retained prefix and complete staged file before commit. Additional rsync SSH channels are pinned to the server verified by SFTP. Original files remain protected during overwrite and interrupted rename recovery. For encrypted SSH keys, configure the key file and the separate SSH key passphrase reference, then use Set / replace key passphrase; only the Secret Service reference is saved. SFTP transfers individual regular files up to 32 GiB, with 128 pending jobs. The Files view also offers staged rsync file/folder copies over verified key/agent SSH, explicit whole-destination replacement and interrupted-copy recovery. Partial rsync data restarts rather than resuming; see [file transfer limits](spec/RUWAC_FILES.md). Dynamic RDP uses negotiated Display Control; fit/native/stretch, zoom, fullscreen and Pan viewport remain available. See the current acceptance report for fixture evidence and remaining defects.

To create or reconnect to a named terminal session, run `ruwac -S d` in an interactive terminal. Use `ruwac -r d` to reattach without creating a missing session. Multiple clients can attach simultaneously, with independent selected windows and panes. Double Ctrl+A forwards the prefix into a nested terminal; Ctrl+A then o toggles the previous RUWAC window. Exact duplicate names require an explicit session ID. The same shortcut works with `ruwac --host SSH_HOST -S d`.

## Install and open the workspace

From the root of a released source checkout, build both workspaces and install
with the same external Cargo target directory. Desktop builds require the
[development libraries](CONTRIBUTING.md#build-and-validate), including SQLite.

```sh
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$(mktemp -d)}"
cargo build --release --locked --manifest-path ruwac/Cargo.toml
cargo build --release --locked --manifest-path ruwac/desktop/Cargo.toml
python3 scripts/install-user.py --build-root "$PWD" --target-dir "$CARGO_TARGET_DIR" --desktop
"$HOME/.local/bin/ruwac" gui
```

For a headless installation, build only the first workspace and omit `--desktop`.
`--target-dir` applies to source builds; testing bundles retain their verified
internal artifact paths. The source installer does not allocate a release version.
Private maintainer build/release adapters are not included in public source
archives; the Cargo commands above do not require them.

The per-user installer adds a RUWAC desktop launcher and commands in the standard user binary directory. `ruwac gui` starts or reuses the persistent daemon. Use New terminal for another session and Sessions to reopen a running one. Closing a terminal tab detaches it; automatic checkpoints and normal window close save terminal/RDP/Files tabs, split geometry and selected tab. RDP restores disconnected, and Files restores its directory without automatic authentication. `ruwac start` starts the daemon without a graphical client.

Tab widths stay steady during title/status updates, hovering and switching. Short names use shorter tabs when the tab set changes; long titles ellipsize within the existing width. Inactive tabs have borders and visible close buttons. **Compact tabs** reduces padding while keeping text and status icons readable; **Two tab rows** is also available in Preferences. Hold **Alt** to show the first ten shortcuts (**1–9**, then **0**); Map keys mode continues to send them to the application.

Type `exit` and press Enter in a GUI terminal to remove the finished session. If another window in that session is still running, RUWAC switches to it. Exiting the last ordinary local shell closes the empty window. A clean SSH logout after an explicit `exit` also closes its tab. Closing a tab with its close button simply detaches it.

A dropped SSH connection, restored history or the final tab of an explicit `--session` attachment keeps recovery controls. **Recreate** starts a fresh local shell or uses the saved remote launch. **New terminal** keeps the ended tab. **New & close** creates a local terminal before closing it. If creation fails, the old tab remains open.

The full headless suite and three genuine SSH remote-PTY detach/reattach cycles also pass on an authorized Fedora host. This does not establish external RDP login or physical-desktop acceptance. See [all remaining product gates](spec/RUWAC_PRODUCT_COMPLETION.md).

Use **Split tabs…** to place existing terminal, RDP or Files views side by side or above/below each other. **Separate views** returns them to tabs while preserving connections. RDP reconnect/disconnect, fit, dynamic resolution, zoom and fullscreen are visible in the native toolbar. Additional connection, remote-key and clipboard actions are under **RDP controls**. Clipboard ownership follows the focused canvas; local controls and Files cannot let inactive RDP sessions take over CLIPBOARD.

Drag a tab outside the window, or right-click its title and choose **Move tab to new window**. Its terminal, RDP or mixed split tree moves with its existing connections. Drag it back to a tab bar to combine the windows again. Closing the original window leaves detached windows running. Saved workspaces retain their tabs. Return detached tabs to the original window before opening or restoring a layout there; reopening a saved workspace gathers its tabs into one window.

New RDP connections and imported profiles default to **Dynamic resolution**. To update an existing library, run `ruwac-desktop --dynamic-rdp`; this updates saved RDP display modes and inherited group display defaults while retaining credentials and other preferences. Reopen the GUI and reconnect existing tabs to load the updated library. Servers without Display Control support use local scaling.

**Views…** lets you move one mixed view to its own tab or close it. Closing a terminal view detaches it; use Sessions to reopen its still-running programs. Closing RDP disconnects just that view. Closing Files pauses its transfer; reopen the same endpoint’s Files tab to resume or discard the retained job. Neighboring views and connections remain open. Empty workspaces can create a new terminal from the toolbar.

## Control another host

Use an existing SSH alias/key and verified host key. The endpoint must have RUWAC installed:

```sh
ruwac --host SSH_HOST describe
ruwac --host SSH_HOST start
ruwac --host SSH_HOST session list --json
ruwac --host SSH_HOST pane send-text --id pane_ID --file local-input.txt --json
ruwac --host SSH_HOST pane send-key --id pane_ID --key Enter --json
ruwac --host SSH_HOST attach --session session_ID
```

Global `--remote-binary PATH` and `--socket REMOTE_PATH` select an explicit executable/socket. Remote request content is literal JSON over stdin. Password prompting, agent forwarding and desktop forwarding are disabled. `describe` exposes actual endpoint capabilities and supports older live daemons through read-only aggregation; it does not upgrade or restart them.

## Desktop navigation and diagnostics

Tabs shrink to fit the available header space. Under **Controls**, enable
**Two rows of tabs** or **Compact tabs** to fit more sessions. The new-terminal
**+** stays visible after the tabs. Full titles remain available in tooltips;
very crowded rows can scroll horizontally and reveal the selected tab. These
presentation settings also apply to detached windows and preserve running
sessions. When a tab header has keyboard focus, arrow keys, Home and End move
between headers; Space or Enter activates one. Shift+F10 opens its tab menu.

Launch `ruwac gui`. By default, Alt+1–9 select workspace tabs 1–9 and Alt+0 selects tab 10. Hold Alt to see the labels. Tap the same digit twice within 800 ms for tabs 11–20, labelled 11, 22, 33 through 00. The first tap switches immediately. System shortcuts such as Alt+Tab stay on this computer. Tap AltGr (Right Alt) on its own to enable **Map keys**, shown in the header: those keys then go to the terminal program or remote desktop. A current RUWAC attached client receiving Alt+digits selects its own windows. Tap AltGr again to return to workspace tabs and local system shortcuts. AltGr held with another key always types keyboard-layout characters. The shortcuts work from terminal, RDP and Files views. Missing tabs are a no-op. Other unbound Ctrl+Alt and Shift+Alt shortcuts remain available to applications. Use `ruwac gui --theme system` to follow the desktop color preference, or `--theme light` / `--theme dark` explicitly.

`ruwac doctor --desktop` checks local runtime availability without changing it. `ruwac doctor --terminal` inspects the current terminal. After a crashed client leaves raw/no-echo attributes, run `ruwac doctor --terminal --repair` directly in that affected foreground terminal. Repair never targets another terminal and does not reset emulator mouse/private modes. Remote read-only checks use `ruwac --host SSH_HOST doctor`; remote terminal repair is refused.

## Address native workspace views

Run the desktop, then query its separate local API using the same daemon/socket target:

```sh
ruwac workspace describe --json
ruwac workspace list --json
ruwac workspace activate --id "$RUWAC_TAB_ID" --json
ruwac workspace focus --id "$RUWAC_VIEW_ID" --json
```

Use actual IDs returned by list; titles and numeric positions are not automation identities. Enable **Allow automation to change workspace focus** in the desktop menu before activate/focus. The permission resets to off for a new launch; `ruwac gui --allow-workspace-control` enables it for that launch. Listing needs a running GUI and never launches one. Clipboard contents and RDP input are outside this API. `input_focus_view` reports actual GTK input focus separately from remembered focus, which may briefly precede widget mapping. Background focus changes do not grant remote clipboard ownership.

The native **Views… → Focus** action selects one mixed-workspace view. IDs and each tab’s selected view persist in schema-three metadata. Older workspace files get a private migration backup; terminal programs continue running across desktop restarts.

## Recover history after daemon loss

The ordinary daemon checkpoints private metadata and a bounded canonical history tail under the standard user state directory. Restart restores the same session/window/pane IDs as ended history, without starting their old commands. Open Sessions to view it, use the existing copy controls, and choose New terminal to start a live session.

`ruwac rpc daemon.checkpoint --params '{}'` waits for a completed checkpoint. `ruwac rpc health --params '{}'` reports checkpoint progress/failures. Changed state saves every two seconds; a crash may lose changes since the last completed save. Attached terminals and the desktop status line warn while history cannot be saved. The retained tail is up to 50,000 lines or 512 KiB per pane, with explicit truncation counts. Internal clipboard buffers, input/request logs and credentials are not serialized; displayed output remains private terminal state.

Default state is `RUWAC/terminal-history.json` under `XDG_STATE_HOME` or the standard home state directory. Automatic saves of larger histories write only the changed terminals to `terminal-history.recent.json` beside it. The engine reads both files and combines them at least every five minutes, and on every explicit save or stop. Custom sockets keep sibling history files; set `RUWAC_STATE_FILE` to a file beneath an existing owned 0700 durable directory when persistence across runtime-directory removal is needed. Files must be owned regular 0600 files; corrupt/unsafe archives are preserved and rejected. Closing ended panes and checkpointing removes their history. Hidden primary-screen history while an alternate-screen application runs is not yet stored separately. Existing older daemons are preserved during installation and require a later owner-controlled restart to gain checkpoints.

## Native machine and RDP controls

The searchable machine sidebar shows grouped profiles with native protocol icons, names and endpoints. Use **New machine / endpoint…** to create a profile and **Edit → Set/replace credential** to enter its password through Secret Service. Passwords remain out of the profile file and command arguments. A connection still requires trusted server identity.

The RDP toolbar reuses the same authenticated connection and display handlers as the advanced controls. Reconnect/disconnect affects only that view; fit and zoom do not restart the connection. Dynamic resolution requests a negotiated remote display change, with local fit as a fallback when unsupported. Closing the GUI preserves daemon-owned terminal programs. A previously running older GUI remains active during installation; close/reopen its window to see a newly installed interface. Older daemons visibly reject unsupported previous-window navigation without losing subsequent input.

The GitHub workflow publishes source releases and compiled Fedora 44 x86_64 testing bundles and RPMs with checksums and artifact provenance. Local build.sh compiles the independent headless binary and optional GTK binary. These testing artifacts do not establish clean-system dependency resolution, complete external interoperability or production security qualification; see the current acceptance status.

### Native RDP automation

`ruwac rdp list --json` and `ruwac rdp query --id view_ID --json` read safe attached-view metadata. `ruwac rdp open --profile endpoint_ID --json`, `ruwac rdp reconnect --id view_ID --json` and `ruwac rdp disconnect --id view_ID --json` require the desktop permission “Allow automation to open/control RDP connections”. Open defaults to background operation; optional `--activate` also requires focus permission. Startup is asynchronous: query phase and decoded updates to establish readiness. Disconnect keeps the view; closing makes its ID stale. GUI operations reject idempotency keys.

Prefix these commands with `--host user@host` to use the existing verified SSH transport and installed remote RUWAC CLI. The remote desktop must already be running with its trusted GUI socket and matching permissions. Missing GUI endpoints do not start graphical or daemon processes. This does not enable remote input, credential retrieval, clipboard reads or event subscriptions.

The machine sidebar keeps saved endpoints, search/filter controls, paging and **New machine / endpoint…** visible. Expand **Machine tools** for network defaults, refresh and Undo; expand **Import from Remmina** for explicit file selection, preview and reviewed import/merge. Both panels start collapsed. The import area scrolls when expanded, and diagnostic text is selectable.

### Mixed terminal compatibility

Reproduce the two-to-five-layer GNU Screen/tmux/RUWAC matrix with `python3 ruwac/tests/integration/mixed_nesting.py --binary /path/to/ruwac --evidence /path/to/private-evidence`. The fixture creates only private sessions/sockets/configuration and records actual tool versions, leaf PID/start time, byte hashes and dimensions. GNU Screen and tmux are test-only tools; missing tools mean blocked compatibility qualification.

Both common Control-A and native tmux Control-B configurations are exercised. Escape a prefix at each intermediate layer to address a deeper layer. Normal Unicode/multiline paste and a single bracket pair are verified; tmux/RUWAC also contain control prefixes in paste. GNU Screen 5.0.1 interprets its own Control-A commands inside a pasted payload: do not assume arbitrary-control paste is safe through Screen. Explicit `pane.sendText` to a known leaf RUWAC daemon bypasses intermediate client key parsers. [GNU Screen’s command bindings](https://www.gnu.org/software/screen/manual/screen.html) describe its detach and literal-prefix controls.

Process metadata transport limits: `job.list` and `job list` return at most the requested 100 rows and a 64 KiB serialized metadata page. Follow `next_offset` until null to read the complete collection. The native Jobs… monitor performs this traversal automatically, verifies membership and unique stable IDs, and displays 50 rows per page. It retains the previous display when a collection changes mid-read and retries on the next poll. Full-capacity testing covers 128 actual panes with long Unicode metadata; larger correlation IDs, other response types and broader protocol fuzz/soak remain separate gates.

The pinned Fedora workflow checks formatting, Clippy, unit tests, real headless fixtures, and dependency, checksum, and graph boundaries on pull requests and main. A separate advisory job scans both lockfiles without advisory exceptions. Contribution labels use trusted base code. [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Code of conduct](CODE_OF_CONDUCT.md)


Native windows, the overlay sidebar and GNOME dual-credential storage are documented in [GNOME login and desktop windows](spec/RUWAC_GNOME_LOGIN.md). GNOME modes support the non-AVC Graphics Pipeline and verified same-endpoint RDSTLS handover. Real Fedora GDM rendering is tested; Linux user sign-in remains a separate explicit action.

RUWAC agent connections check and display the remote CLI version and executable path on every attachment. Enable “Check and update RUWAC on agent connection” in the machine properties to check verified published releases and update an existing per-user installation as well as installing a missing CLI. If an update check fails, the connection reports the failure and tries the installed CLI. Existing engines and sessions keep running; a newer CLI does not replace them. Per-user installations use `ruwac update --check` / `ruwac update --install`; `ruwac-rpm-update` belongs to system RPM installations.

Terminal-only installations also support opt-in automatic updates:

```sh
ruwac update -a on       # enable verified automatic installation
ruwac update -a status   # inspect the setting
ruwac update -a off      # disable it
```

Run this on each machine. System RPM installations require administrator
configuration; per-user installations use a user timer and retain their installed
CLI/desktop components. Updating files preserves live daemons and programs, so a
session can still be served by an older engine. It does not gain new engine
features until its sessions have ended and that engine is replaced.

Right-click **New term** or a terminal for **Add terminal machine…**; the Agents
menu offers **Add agent machine…**. Enter an SSH alias such as `devbox` and save or
connect. No RDP endpoint is required. OpenSSH supplies unspecified user, port and
keys; configure them later in Machines → Edit. Category choices include existing
group paths and allow a new path. **Copy machine…** is at the top of its editor.

On Fedora COPR installations, use **Updates** or run `ruwac update check` and
`ruwac update apply`. Per-user installations use `ruwac update --check` and
`ruwac update --install`. They can update from source or from explicitly selected
testing bundles. Testing bundle updates require `gh` to verify signed build
provenance. Both update paths preserve running sessions.
[Update setup and rollback](spec/RUWAC_UPDATES.md)

The native Files view supports SFTP and verified staged rsync copies of files and folders. See [SSH file transfers](spec/RUWAC_FILES.md) for authentication, replacement and cancellation behavior.

## Fedora testing RPMs

### COPR repository

For Fedora 43, 44, 45 and Rawhide on x86_64, enable the repository once and install
both the CLI and GUI:

```sh
sudo dnf copr enable zvegelj/apps
sudo dnf config-manager setopt \
  'copr:copr.fedorainfracloud.org:zvegelj:apps.metadata_expire=300'
sudo dnf install --refresh ruwac ruwac-desktop
```

If `zvegelj/apps` is already enabled, use it for RUWAC as well.
For an existing install from `zvegelj/ruwac`, follow the [repository migration steps](ruwac/packaging/fedora/README.md#moving-from-the-dedicated-ruwac-copr).

Install only `ruwac` for a headless machine. COPR lists one source package named
`ruwac`; it produces both binary packages. Later updates use normal DNF:

```sh
sudo dnf upgrade --refresh ruwac ruwac-desktop
```

The enable command permanently adds COPR on this host. The repository-specific
`metadata_expire=300` override persists across reboots and checks metadata after
five minutes; repeat these onboarding commands on each client. It is a cache
expiry, not a network timeout. `--refresh` forces an immediate check after a new
release. Ordinary system updates retain their existing unavailable-repository
policy; targeted RUWAC remote checks fail visibly when COPR cannot be queried. Reopen
the GUI to load its new executable. Package installation preserves running
terminal engines and their programs; the installed CLI, running GUI and running
engine can therefore have different versions. Use `ruwac engine status` to inspect
the engine without replacing it. An attached CLI frontend also keeps its old code:
detach with Ctrl+A then `d`, then run `ruwac -r SESSION` to load the updated
frontend while keeping its engine and programs alive.

For PNG paste into a local nested RUWAC terminal, update both frontends: reopen
the GUI and detach/reattach the nested CLI. The GUI hands its staged PNG to that
specific terminal, which checks its selected Codex/Claude pane before attaching
the image to the draft. A displayless agent does not need `DISPLAY` or X11 access,
and no Enter is sent. Typing, switching pane/view or losing GUI focus cancels an
unfinished handoff. An older nested CLI retains its native Ctrl+V behavior; it
cannot use this explicit local image handoff until reattached.

COPR packages use DNF for updates and do not ship
the upstream testing-update timer. These community packages are separate from
inclusion in the official Fedora repositories.

### Upstream testing RPM downloads

Tagged releases provide upstream Fedora 44 x86_64 testing RPMs: `ruwac` contains
only the daemon/CLI; `ruwac-desktop` adds GTK/RDP and depends on the matching core
package. Download both RPMs and their checksum/provenance assets from the same
release, then install the downloaded files with `sudo dnf install ./ruwac-*.rpm`.
Launch the system package explicitly with `/usr/bin/ruwac gui` if a prior per-user
installation is also present. RPM transactions do not restart sessions or alter
private profiles and credentials.

Build testing packages through `./build.sh --release --desktop --package rpm`.
Omit `--desktop` for the independent headless package. The controller-assigned
Cargo version is reused; `1.fc44` is the fixed RPM packaging revision. Build output
stays under the configured external build workspace. Repeated outputs are preserved.

These upstream RPMs are unsigned RPM packages with GitHub workflow provenance;
they are not Fedora repository or complete security qualification. Verify the
published hashes and attestation before installation. Updates to system RPMs use
DNF or the verified system updater. The RPM UI supports administrator-authorized
installation and explicit opt-in to a system update timer. It refuses per-user
installation or rollback that would shadow the system package.
Per-user source/testing-bundle updates remain available for separately installed
per-user builds. System updates remain disabled until an administrator enables them;
see [setup and opt-out](spec/RUWAC_UPDATES.md). Official Fedora repository inclusion remains a separate goal.

A fresh GTK workspace creates its own terminal session instead of borrowing an unrelated CLI session. Explicitly attaching the same session shares its PTY size: the smallest attached viewport governs it, and the status bar shows the shared size. Closing or detaching the smaller view allows it to expand. Remmina import discovers native, legacy and Flatpak profile directories, previews the selected metadata, and requires an explicit import; custom file selection remains available. [Remmina documents its profile locations](https://remmina.org/how-to-install-remmina/).

To retain the legacy Screen double-prefix previous-window action, set `RUWAC_SHORTCUTS='{"double_prefix":"previous"}'` when launching the client. Literal prefix forwarding remains available through the local prefix then a (Ctrl+A in CLI, Ctrl+Alt+A in GTK).


### Screen command aliases

`ruwac -ls` (`-list`) prints a readable session table; add `--json` for automation.
It includes sessions started after `su - USER` as well as those from a direct login.
`ruwac -S work` starts or shares the named session in one command. `-r work`
and `-x work` attach to it without creating a missing session. `-R work` attaches
or creates it; `-dmS work` creates it detached. Concurrent attachments retain their
own selected window and use the canonical shared PTY size.

The next isolated command-compatibility candidate is tracked in the
[complete Screen/tmux command review](spec/RUWAC_MULTIPLEXER_COMMANDS.md). It adds
explicit-target window/pane controls, literal text input and session-buffer
access. This is a bounded RUWAC command dialect with JSON replies, not a tmux
configuration interpreter. Candidate changes need qualification and release
before they are available in installed packages.

`ruwac -S work -X screen [NAME]`, `title NAME`, `windows`, `next`, `prev`,
`other`, and `select N` control an existing exact named session. Explicit `-X kill`
closes the current window's programs; `-X quit` closes all programs in that session.
These destructive automation commands do not prompt.

The CLI uses Ctrl+A as its local prefix; the GTK terminal uses Ctrl+Alt+A so
plain Ctrl+A reaches applications such as tmux and Readline. After the local
prefix, Space selects the next window; Backspace selects the
previous one; `w` opens the window chooser; `A` prompts for a title; Escape enters
copy mode; `k` asks before killing the window. Existing `c`, `n`, `p`, `d`, digits,
`s` or `S` splits horizontally; `|` splits vertically. Tab, `[`, `]`, `?`, and `:`
remain available. Double the local prefix to forward literal Ctrl+A to a nested
terminal. Follow the local prefix with `o` for the other window.
Command prompts accept `screen`, `title`, `windowlist`, `split -v`, and `focus`.
`only` maximizes the current pane without discarding the other persistent panes.
TUI `quit` requires confirmation; GTK window close preserves terminal sessions.
Screen configuration files, logging, multiuser ACLs, serial terminals and its full
command language are not implemented; unsupported commands report an error.

Workspace actions and RDP controls are collapsed behind centered disclosure arrows.
Hover previews the controls; click keeps them open. RDP status and resolution share
one compact row, with further display details in its tooltip. Remmina discovery is
read-only; selecting a profile previews metadata, then **Import selected profile**
imports it explicitly. Passwords are never imported.


The default single-row header keeps tabs beside collapsible actions. The **Controls** button opens the selected session's actions without changing its viewport. An
optional dock occupies a normal row. Appearance offers six palettes, terminal fonts,
size and line spacing. See [desktop controls and remote shortcuts](spec/RUWAC_DESKTOP_CHROME.md).


Use **Machines → Import from Remmina → Import all Remmina profiles…** to review
and import metadata from the discovered native, legacy and Flatpak locations.
Confirm **Import all** to save the batch. Existing profiles are retained, matching
duplicates are skipped, unreadable/unsupported files are counted, and changed files
or a changed library require a fresh review. **Include saved passwords from Remmina's keyring**
copies available service passwords, including missing passwords for matching existing
profiles. It never replaces an existing RUWAC password or copies a service password
into the separate GNOME user login. Missing, locked or legacy encrypted-file passwords
require **Edit → Set/replace credential**. Turn the checkbox off for metadata only.
Certificates and private key paths are excluded; source Remmina files are read-only. The 1000-profile limit is
checked before writing any of the batch.

Remmina's TLS-error bypass is not imported. On a self-signed RDP server, use
**Review certificate** and verify its identity before trusting it. Fedora Remote
Login needs the RDP service account and the separate GNOME desktop account;
configure both before enabling automatic sign-in.

Since v0.6.23, **Copy machine…** clears saved RDP endpoint fingerprints from
the copy and keeps configured CA file references. If an older copy reports
**Saved RDP certificate belongs to another endpoint; review trust again**, open
**Machines → Edit** for the copied endpoint and expand **Advanced connection
settings**. Clear the inherited fingerprint in **RDP CA file or approved
certificate fingerprint**. Choose **Save & Connect**, then verify the new
endpoint's certificate in **Review certificate** before approving it.

Terminal selection joins soft screen wraps and retains actual line breaks. It
also removes row padding after shell continuation backslashes. Current daemons supply wrap metadata directly. Compatible older daemons supply it
through a read-only history check that must match the displayed cells. Live engines
and their running programs are preserved.

### Machine groups

Click a group heading in Machines to collapse or expand its connections. RUWAC remembers collapsed groups across restarts. Search temporarily reveals matching connections; clearing the search restores your collapsed groups. Favorites stay first within each group.

The CLI bottom-row window labels accept mouse clicks. An interactive view leaves
a session when its last running shell exits; ended history remains inspectable.
New GTK windows and splits explicitly request the user's login shell, including
when attached to an older daemon. Existing shells keep their original startup mode.

Right-click an RDP **tab** for reconnect, disconnect and display modes. Remote
framebuffer right-click remains remote input. Tab icons show connection state;
disconnected configured views show a centered reconnect action. Reconnects retain
the previous decoded desktop size, with Dynamic mode initially using the current
viewport. External server behavior remains subject to interoperability testing.

**Main menu → About RUWAC / Support…** shows the installed version, Apache-2.0
license, source link and an offline QR code for the optional
[RUWAC support page](https://idz.si/bs/ruwac-donate.html). No payment credentials are
contained in the application. Updating installed files does not change a running
GUI; restarting it still reconnects RDP transports. Leave an active window open
until ready to reconnect. Terminal PTYs remain owned by the persistent daemon.

## Terminal sizes and older running daemons

Current engines support up to 512 rows and 1024 columns within a 262144-cell budget. Clients use the engine’s advertised bounds; simultaneous attachments still share the minimum dimensions. Updates preserve live older daemons, which retain their previous limits until you deliberately replace them after saving your work. A fresh private daemon can be used independently through --socket without stopping the existing one. Large terminal renders explicitly opt into bounded replies; ordinary control requests keep the existing 1 MiB limit.

The CLI window bar keeps the selected window visible. Click clipped labels or the ‹/› arrows to select visible or hidden windows. These clicks do not reach terminal applications.


RUWAC is authored by **Denis Zvegelj**. [Support development](https://idz.si/bs/ruwac-donate.html).

Machine shortcuts share one row: the machine button opens its saved protocol, with SSH and configured Codex/Claude actions alongside it. For an RDP-only bookmark, SSH/agent actions first open a separate SSH endpoint editor; the RDP service username and password are not reused. New SSH setup defaults to the current local username. Save an explicit username or selected identity-file path to override it. The private key stays on your computer; key passphrases belong in Secret Service. After saving a key, **Authorize SSH public key on machine** opens a confirmed `ssh-copy-id` operation in a terminal, preserving ordinary host-key verification and interactive authentication.

The header's agent menu lists saved hosts and configured agent actions. Terminal right-click offers recent saved SSH connections followed by saved bookmarks; use Shift+right-click when the foreground application handles mouse events. Use **+** to create a terminal tab. Window shortcuts for creating tabs or windows, fullscreen, and session controls stay with the focused program. Alt+M opens Machines.

Enable **Share one remote RUWAC session** in a machine's agent settings to put Codex, Claude and Kimi in separate named windows of one persistent session. Enter an existing session name (for example the previously created `codex` session) or a new shared name. Reopening an agent reuses its named window and process; a changed command applies only when creating that window. Separate sessions remain the default. Update the remote CLI first; shared windows require independent client focus from its engine. `ruwac attach --session session_ID --window window_ID` selects the initial window only for that client. An explicitly launched agent view exits when that agent ends, keeping other agents running.

Kimi is available as another machine and saved-host shortcut, with editable default `kimi --session`. **Automatically install missing Codex / Claude / Kimi on launch** is opt-in per machine. Only a new agent process runs this bootstrap; reattachment never installs or restarts its agent. It downloads the selected provider's official HTTPS installer completely into a temporary private directory, then runs it as the remote user with bounded download/install times. It does not use sudo, supply API keys, copy a login or start a conversation. Provider login remains in its own terminal flow. Existing tools, aliases and functions are detected before installation.

Installation references: [Codex](https://learn.chatgpt.com/docs/codex/cli), [Claude Code](https://code.claude.com/docs/en/setup), [Kimi Code CLI](https://moonshotai.github.io/kimi-code/en/guides/getting-started).

The desktop restores its last normal window size, maximized/fullscreen state and saved workspace tabs. Terminal processes stay in the independent daemon when a desktop window closes. Separate window identities keep their own geometry and workspace; remote RDP transports reconnect when a restored tab is opened. Window placement is managed by the desktop compositor.

Repeated `Terminal` names are independent persistent sessions created by GUI terminal tabs. Use `ruwac -r session_ID` (or `ruwac attach --session session_ID`) to select one exactly. `ruwac kill-session NAME_OR_SESSION_ID` closes every program in that selected session; ambiguous names are refused. Screen-style `ruwac -S session_ID -X quit` also closes that session. Closing a GUI window detaches and preserves its terminal processes.

Product purpose, requested capabilities, realized scope and recent code-review findings: [functionality audit](spec/RUWAC_FUNCTIONALITY_AUDIT.md).

After installation, `man ruwac` documents session commands, keyboard controls and updates. Machines: Alt+M; other Alt letters go to applications. Preferences → Tight line spacing reduces vertical spacing; existing saved appearance settings are preserved.

### Mouse selection across Linux RDP desktops

For selecting text on one Linux desktop and middle-clicking on the other, edit
the RDP machine and enable **Share mouse selections with this Linux desktop**
under Advanced. Enter its Linux SSH account, SSH port (0 keeps SSH configuration),
and the exact remote Wayland session, such as `wayland-0`. The SSH account must
be the account owning that desktop, with an existing trusted host key and key
authentication. The configured SSH identity, known-hosts file and jump route apply;
the RDP service password is never reused. Receiving remote selections needs Python3,
GTK4 PyGObject and Xwayland on that desktop (Fedora:
`python3-gobject gtk4 xorg-x11-server-Xwayland`). Native publication through the
GNOME companion does not require Xwayland.

This optional helper receives remote text into local PRIMARY separately from the
Ctrl+C clipboard. It follows the RDP tab’s receive clipboard policy and operates
while its canvas has focus. Inactive remote selections are ignored. The focused
native GUI publishes the selection, including on Wayland; a background Xwayland
client cannot reliably do this. Native PRIMARY delivery to GNOME Shell 50
applications is available through the optional [desktop companion](ruwac/desktop/primary-companion/README.md).
Install it on the receiving desktop with `ruwac-desktop -G install`, open
`ruwac-desktop -G preferences` to enable desktop publication permission, and
authorize each selection connection from the source RDP controls. If status
requires a new login, sign out and back in when convenient; setup never restarts
your desktop. Other desktops retain their available compatibility routes,
including the confirmed remote RUWAC terminal path below.

The standalone companion archive can be checked without installing it or opening
a desktop. Under a bounded test runner, run
`python3 ruwac/tests/integration/primary_companion_package.py --evidence /path/to/new/evidence`.
This checks exact archive inventory/bytes, the project license and schema
compilation with GNOME tools; desktop login, authorization, transport and physical
input require separate acceptance.
Ctrl+C/V continues to work in both directions.
CLIPBOARD, images and saved credentials are unchanged. It stops on tab disconnect
or GUI exit; no background clipboard service or clipboard-history file is installed.
The optional companion remains installed until explicitly removed. A missing
SSH key, unavailable Xwayland, mismatched desktop or missing dependency leaves
normal RDP/Ctrl+C usable and shows a selection-sharing error. Use **Retry selection
connection** after correcting the settings; RDP stays connected and the new native
helper needs fresh approval. Receiving selections supports Linux desktops with a working
Xwayland PRIMARY bridge; it does not add PRIMARY support to Windows.

Headless setup for an existing RDP endpoint is also available (no graphical
display or passwords required):

```sh
ruwac-desktop --receive-primary ENDPOINT_ID LINUX_SSH_USER wayland-0 0
ruwac-desktop --disable-primary ENDPOINT_ID
```

Reconnect the RDP tab after enabling it to load the saved options. If its saved
host, user, credential reference or certificate trust changed, reopen it from
Machines instead. Disabling or changing the saved route stops its existing
selection helper; running terminal processes remain independent.

### Terminal menus and selection paste into remote RUWAC

Terminal tabs have **Copy**, **Paste**, **Paste selection**, **Select text…** and
**Close tab** actions. RDP tabs retain their connection/display actions and
**Retry automatic sign-in**, available for a stopped attempt on a verified
connected GNOME greeter. Copying
retained text is also available after a terminal session ends; pasting into an
ended session is disabled. The terminal's own context menu includes these actions
above the saved hosts. Applications using mouse input keep their right-click;
use the tab menu or Shift+right-click for RUWAC's menu. **Select text…** opens
native scrollback, where ordinary mouse selection works without holding Shift.
SSH terminal output is selected in exactly the same way as local output.
In a GUI terminal, drag the selection toward the first or last visible text row
and hold there to scroll through history. The mouse wheel also scrolls while you hold the selection.

When running a nested `ruwac -r` or `ruwac -S` session, use **Ctrl+A, then [**
to open that session's history, then select with the mouse **without Shift**.
Hold the pointer at the top or bottom edge to extend the selection through
history; the wheel also scrolls while selecting. Shift+drag instead selects the
outer terminal's screen, which cannot provide the nested session's history.
Escape leaves the inner copy view. For a terminal opened directly in the GUI,
use **Ctrl+Alt+A, then [** or **Select text…** to open its history.

To middle-click a local RUWAC terminal selection into a remote RUWAC terminal,
configure the Linux selection-sharing route above and enable **Middle-click
pastes local terminal selections into remote RUWAC** on its RDP endpoint. In the
receiving GUI's Controls menu enable **Receive mouse selections from another
RUWAC desktop**. Both GUIs must support this feature, and the receiving RUWAC
window must already have focus on its desktop. With mouse-selection sharing enabled, disabling local selection paste causes a clear refusal for selections from outside that remote desktop. Native selections within the same desktop keep their normal mouse path. Select the source text, switch
to the RDP tab and middle-click the remote terminal. Programs handling the mouse
can use **Select text…** or Shift+drag for the source selection.

A selection belonging to the same RDP connection keeps its native middle-click
path within that desktop, including when cross-desktop selection paste is off.

The existing trusted SSH peer asks the foreground native GUI to publish PRIMARY,
confirms the complete selection through the compositor, and only then forwards
the original middle-button events. It neither types text nor changes Ctrl+C/V
CLIPBOARD. Pending clicks are cancelled on source, focus, endpoint, transport,
policy or display changes; refusal/timeout does not paste the old remote
selection. This return path accepts up to128 KiB of UTF-8 text and requires the
remote RUWAC window as its native publisher. For other foreground applications,
use their ordinary Ctrl+C/V clipboard. The opt-in receiver exposes a same-UID,
write-only `clipboard.primary.offer` GUI API; it adds no clipboard-read or remote
keyboard-input permission. Its checkbox disables reception immediately.

Explicit headless setup is also available:

```sh
ruwac-desktop --paste-primary ENDPOINT_ID
ruwac-desktop --enable-primary-receive
ruwac-desktop --disable-primary-receive
```

The first command applies to the sending RDP endpoint; the latter two apply to
the receiving Linux account. Reconnect the configured RDP tab after changing
its endpoint. Existing terminal children remain running during GUI upgrades.
The lighter blue CLI status bar appears in newly started/reattached clients;
older running clients keep their existing rendering until reattached.

New terminals advertise `xterm-256color` and true colour, and clear a launcher-inherited `NO_COLOR` setting. New GUI and CLI login shells also do this when reusing an older engine. Existing shells retain their environment: run `unset NO_COLOR` and restart the affected application to restore its colours. To deliberately disable colours for one application, run `env NO_COLOR=1 application` or configure that application directly.

Terminal status labels and window titles show the foreground command, refreshing quiet commands twice per second when the engine provides job metadata. Custom window names remain visible alongside the command; arguments are excluded. Exiting a shell removes its completed window when another live window remains. Exiting the last live window detaches the client and retains final history for explicit reattachment.

## Short command options

Every public long option on the CLI, desktop launcher and installed update tools
has a short spelling. Short options are scoped to their command; option values
remain literal. Existing Screen-style `-S`, `-r`, `-x`, `-ls` and `-wipe` commands
retain their meanings. Combined short-option bundles are not supported.

Examples: `ruwac update -i -p -H` installs the verified headless prebuilt update;
`ruwac -H HOST pane send-text -i PANE_ID -t TEXT -j` addresses an explicit SSH
endpoint; `ruwac gui -S SESSION_ID` opens a terminal tab. Use `ruwac -h`,
`ruwac gui -h` and `ruwac update -h` for their full short/long option pairs.

Ctrl+V attaches a PNG-only clipboard screenshot in a ready local Codex or
Claude Code pane or a saved SSH terminal. Other Ctrl+V input goes to the
focused terminal program or RDP application. In a native terminal tab,
Ctrl+Shift+V pastes from the clipboard or attaches an image. In an
RDP tab, Ctrl+Shift+V goes to the remote application too, so GNOME terminal
shortcuts work. Ctrl+Alt+Shift+V shares the clipboard and requests a remote paste. Ctrl+C copies a terminal selection or interrupts the program when
there is no selection. Preferences can disable selection-aware Ctrl+C.
Mouse selection publishes PRIMARY, with a separate option to copy to CLIPBOARD.

## Web Preview

New Web Preview opens an ephemeral native WebKitGTK browser in the normal mixed
workspace. It supports back/forward/reload, Ctrl+L, browser copy/paste, inspector,
and the existing tab/split/move actions.

Ctrl+click an HTTP or HTTPS link in the native terminal to open it in your
browser. Loopback links open in Web Preview. Ctrl+click also follows OSC 8
links emitted by terminal programs and opens absolute local file paths in the
default app. You can also right-click for link actions.

An SSH terminal's localhost link requires its original bound pane, process,
saved endpoint and verified SSH master. The preview forwards only that explicit
remote loopback port to a local loopback listener. It never substitutes the
workstation's server, re-resolves the SSH alias or creates a fallback connection.
Closing the preview cancels its own forward and preserves the terminal process.
Other processes on the same workstation can access a loopback listener; this is
not isolation from hostile local processes. Remote navigation stays on the
approved origin/port. Relative WebSocket/HMR URLs use that same forward; absolute
development-server URLs must use the approved origin. TLS verification stays on.

At most eight browser views may exist. Remote previews restore disconnected;
enter their original URL and explicitly choose a current verified SSH terminal
to reconnect. Workspace files contain endpoint identities, not browser URLs,
queries, fragments, cookies, tunnel ports or control sockets. Downloads and file
uploads are disabled in Preview; use the external-browser action when needed.
Headless RUWAC does not depend on WebKitGTK. Fedora desktop builds additionally
need `webkitgtk6.0-devel`; installed desktops require `webkitgtk6.0`.

Remote previews close active page networking when the source connection changes.
A changed host/account/trust binding requires a fresh Web Preview, so an old
ephemeral browser session is never reused for a different SSH identity. Reload
and history navigation stay blocked while a remote preview is disconnected.
