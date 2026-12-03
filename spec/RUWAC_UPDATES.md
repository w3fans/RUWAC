# Fedora installation and automatic updates

The shared `zvegelj/apps` COPR provides `ruwac` and `ruwac-desktop` for Fedora
43, 44, 45 and Rawhide on x86_64. See the [Fedora packaging guide](../ruwac/packaging/fedora/README.md)
to enable it, set its five-minute metadata expiry, or migrate from the older
dedicated COPR. One source package produces both binaries.

For an existing desktop installation, refresh the repository before upgrading.
On headless systems, omit `ruwac-desktop`.

```sh
sudo dnf upgrade --refresh ruwac ruwac-desktop
ruwac engine status
```

Use `ruwac update check` or **Updates → Check for Fedora package updates** to
see available versions for installed packages. A failed repository or package
query is reported as an error. Add `--json` for machine-readable output.
Use `ruwac update apply` or the desktop **Updates** menu to install the update.
On an authorized SSH endpoint, use `ruwac --host HOST update check` or
`ruwac --host HOST update apply`. Reopen the GUI to load its installed version.
Use `ruwac engine activate` to select the installed engine for new terminals.
Older terminal engines and their programs remain running while they own work.

### Verify the update without rebooting

Run `ruwac engine show` to see the installed RPM, the CLI executable you
invoked, the running desktop processes and each engine’s socket and PID. The
engine marked **new sessions** is the route for new work. **Preserved** engines
still own their existing sessions. A desktop marked **reopen to load the
update** is still running the previous executable. Use `ruwac engine gui` or
the desktop’s **Open updated engine** action to open the installed version
alongside the current workspace.

To retire an older engine after finishing its live work, close its attached
views and target the exact socket shown in `ruwac engine show`.

```sh
ruwac --socket ENGINE_SOCKET engine stop
```

Engines with safe stop refuse while they have live terminals or attached
clients. Where confirmed restart is supported, the restart dialog shows which
programs will end and requires explicit confirmation. See the [restart
contract](RUWAC_API_CONTRACT.md#optional-confirmed-engine-restart) for history
recovery and compatibility details.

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
This opt-in accepts upstream testing packages. The [dependency assessment](RUWAC_DEPENDENCY_SECURITY.md)
and [acceptance status](RUWAC_ACCEPTANCE_STATUS.md) describe their test coverage.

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
exact release commit. Consult the release evidence for dependency and package tests.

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
