# Fedora installation and automatic updates

COPR provides `ruwac` and `ruwac-desktop` for Fedora 43, 44, 45 and Rawhide on
x86_64. Enable `zvegelj/ruwac` once with `sudo dnf copr enable zvegelj/ruwac`, then
install the needed packages with DNF. One source package produces both binaries.
Use `sudo dnf upgrade --refresh ruwac ruwac-desktop` to check new releases without
waiting for cached repository metadata to expire. COPR packages use DNF and do
not include the upstream testing-update timer. Reopen the GUI after updating;
existing terminal engines and their programs remain running.

## Proposed contract for an explicitly confirmed engine restart

Package upgrades and opening new sessions continue to preserve running engines.
An operator can explicitly replace one busy engine from an independent terminal
or the desktop Updates menu. Any session outside the selected engine remains
available. This operation ends the selected engine’s live PTYs. Recovered
terminal history is read-only and agent commands stay under the operator’s
control.

1. Preview the selected machine, engine version, PID, socket, replacement
   version and whether the history store can be retained. List each affected
   session, window and pane with its known PTY child PID and identify the
   attached clients that will disconnect. The report covers processes owned
   by the engine and uses IDs and display names. It includes neither command
   arguments or environment values, nor provider credentials.
2. Require an explicit confirmation for that preview. The CLI asks from an
   independent TTY and the desktop presents the same impact and a Cancel action.
   An SSH controller shows the verified endpoint and requires the same consent.
   Closing the dialog, losing the connection before confirmation or declining
   confirmation leaves both running processes and history alone.
3. Before stopping anything, the selected daemon rechecks the confirmed engine
   identity and affected pane and client set in the same serialized operation.
   A newly attached client, changed pane, replaced listener, or expired preview
   invalidates the confirmation. A changed output viewport by itself does not.
   Stop only after the existing private checkpoint succeeds and the installed
   engine is known to support its format. Preserve the existing history limits
   and report truncation using the existing recovery metadata.
4. Start the installed engine on the selected socket and existing checkpoint
   route. Report the verified PID and version and the recovered ended sessions.
   If startup fails, leave the durable checkpoint intact and report how to
   retry the replacement without rerunning terminal commands. Keep saved
   workspaces, machine profiles and provider identities in their existing
   stores. Connectivity, same-user checks and catalog identity still apply.

An older engine lacking the guarded restart operation remains eligible for the
existing non-disruptive update, separate-engine start and explicit idle stop.
It cannot atomically guarantee a confirmed list of interruptions. Prompt the
operator to finish its work and detach before stopping it.

Acceptance uses disposable local and authenticated SSH fixtures. Check a
successful restart with styled history and two affected clients, preservation of
another live engine and its pane PIDs, cancellation, a changed pane or client
set, a replaced socket, an unsupported legacy engine, a failed checkpoint and
a failed replacement start. Check that the CLI and desktop report the same
affected identities and both require confirmation. Check that neither route
relaunches agents or overwrites provider metadata.

Published releases also include source, upstream Fedora 44 x86_64 testing RPMs
and checked per-user binary bundles. The following system timer instructions
apply to those upstream testing RPMs, rather than the COPR packages. Official
Fedora inclusion and full security qualification remain separate gates.

For system installation, download the matching core and desktop RPMs from the
same release and install them with DNF. Open /usr/bin/ruwac gui if a prior per-user
installation is also present. The RPM update dialog supports verified installation
and an explicit administrator opt-in to automatic upstream testing updates.
The application refuses per-user update operations that would silently shadow a
system RPM installation.

Enable system RPM updates in the desktop's Updates dialog, or as an administrator:

```sh
sudo /usr/bin/ruwac-rpm-update --enable-testing
/usr/bin/ruwac-rpm-update --status
```

The disabled-by-default system timer checks after activation and every six hours
with a randomized delay. It requires the exact release commit's quality/privacy
checks, all installed component assets, checksums, signed workflow provenance and
matching RPM headers before one DNF upgrade. It does not add the desktop to a
headless installation, restart sessions or modify user profiles/credentials.
The separate dependency advisory remains open; this explicit opt-in accepts upstream
testing packages, not complete security qualification or official Fedora inclusion.

Manual installation and opt-out also support the desktop authorization agent:

```sh
/usr/bin/ruwac update --install
/usr/bin/ruwac update --auto-install off
```

Without a desktop authorization agent use `sudo /usr/bin/ruwac-rpm-update --install`
or `--disable`. Disable the timer before removing the packages. DNF handles rollback;
disable automatic updates before deliberately downgrading. During downloads opt-out
prevents installation; an already started DNF transaction finishes before disable
returns. Failed timer-stop requests still persist opt-out, and the GUI refreshes the
saved state. Updater configuration and private transaction diagnostics are stored
separately from user profiles. The updater preserves DNF's signature policy and uses
[upgrade without dependency downgrades](https://dnf5.readthedocs.io/en/latest/commands/upgrade.8.html).

For unattended updates without local source compilation, install the release's
Fedora testing bundle using its included installer, then explicitly opt in:

```sh
sudo dnf install gh
"$HOME/.local/bin/ruwac" update --testing-bundles on
"$HOME/.local/bin/ruwac" update --auto-install on
```

Checked bundle delivery validates the release commit, quality/privacy jobs, archive
digest and immutable installation manifest. Before extraction or installation,
GitHub CLI verifies the asset's signed workflow attestation against the exact
repository, release workflow, source tag and commit, and hosted runner policy.
Missing, ambiguous, invalid or timed-out attestations hold installation. Verification
uses an isolated CLI configuration without the user's GitHub credentials.
Running sessions are preserved. The source-build option below remains available.

Install build prerequisites:

```sh
sudo dnf install -y git cargo rust gcc gcc-c++ pkgconf-pkg-config gtk4-devel libadwaita-devel openssl-devel libssh2-devel sqlite-devel python3 python3-pillow tesseract tesseract-langpack-eng
```

Fetch the latest published source and run its bootstrap installer:

```sh
set -e
RUWAC_INSTALL_SOURCE="$(mktemp -d)"
RUWAC_INSTALL_TAG="$(python3 -c 'import json,urllib.request; print(json.load(urllib.request.urlopen("https://api.github.com/repos/w3fans/RUWAC/releases/latest"))["tag_name"])')"
git clone --depth 1 --branch "$RUWAC_INSTALL_TAG" https://github.com/w3fans/RUWAC.git "$RUWAC_INSTALL_SOURCE"
python3 "$RUWAC_INSTALL_SOURCE/scripts/update-user.py" --bootstrap
"$HOME/.local/bin/ruwac-desktop"
```

Bootstrap installs the latest stable source release under the current user's
installation prefix. It verifies the release tag's commit before checkout, uses
locked dependencies, retains previous installations and refuses downgrades. It does
not require SSH access from a developer. The initial build can take several minutes.
`--headless` installs only the terminal engine and CLI.

Enable unattended installation in the desktop's Updates dialog, or run:

```sh
"$HOME/.local/bin/ruwac" update --auto-install on
"$HOME/.local/bin/ruwac" update --auto-install status
```

This explicit opt-in creates a per-user systemd timer. While the user manager is
running, it checks after activation and every six hours, with a randomized delay.
It compiles eligible updates in the private user cache and installs them atomically.
Unattended installation waits for successful source quality and privacy jobs on the
exact release commit. The separate dependency-security advisory remains unsuppressed;
source-testing delivery is distinct from qualified binary security/distribution.

Existing windows, RDP connections and daemon sessions keep running. The next
application restart uses the installed update. Closing the frontend preserves
persistent terminal sessions. Existing headless installations remain headless.

```sh
"$HOME/.local/bin/ruwac" update --auto-install off
"$HOME/.local/bin/ruwac" update --rollback
```

Opt-out prevents an in-progress automatic build from installing after the opt-out
has committed. Edited or unrelated unit files are preserved. If the user manager
cannot disable the timer, the saved opt-out still prevents automatic installation.
Manual installation and reversible rollback retain their existing lock and immutable
artifact checks. A successful rollback disables unattended installation before
switching versions, preventing the next timer expiry from undoing recovery. The
timer may remain scheduled, but disabled checks perform no network or installation;
re-enable installation explicitly after resolving the regression. Rollback works
without a running user service manager and preserves notification preferences.
Automatic update checks and automatic installation are independent
settings; disabling notifications does not implicitly revoke installation consent.

Implementation evidence: portable updater fault tests, real expiry of uniquely
named disposable user-manager units with real GitHub release/commit checks, and actual
GTK dialog callbacks on an isolated compositor. The scheduler fixture exercises an
up-to-date installation, not a fresh source-compilation cycle. Compiler and immutable
installation behavior have separate acceptance gates. Physical desktop input and
unavailable external machines are not claimed by these tests.

Timer semantics follow the upstream [systemd timer documentation](https://github.com/systemd/systemd/blob/main/man/systemd.timer.xml).
