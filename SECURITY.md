# Security policy

RUWAC publishes development patch releases for the current maintained baseline. Stable milestones have additional acceptance criteria. A production support window and response-time policy have yet to be established.

## Report a vulnerability

Use the repository's [Security page](https://github.com/w3fans/RUWAC/security) and **Report a vulnerability** when private reporting is available. If the button is unavailable, open an issue requesting a private security contact without including vulnerability details, secrets or personal data. The maintainer account is [w3fans](https://github.com/w3fans). Private reporting availability is a repository setting, separate from this policy. See [GitHub's reporting instructions](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately).

A private report should identify the affected release/commit, component, prerequisites, impact and a minimal reproduction using generated data. Include sanitized evidence and proposed mitigations when available. Do not include passwords, private keys, live clipboard contents, endpoint credentials or raw operational logs.

Test only systems and accounts you are authorized to use. Preserve active terminals and connections. Use isolated credentials, sockets and profiles; reproduce destructive behavior against disposable data.

## Maintainer handling

Maintainers assess reports privately, reproduce against isolated fixtures, prepare reviewed fixes and coordinate disclosure with the reporter. Security-sensitive patches still require testing and the standard release authority. A public advisory or release notice should explain affected versions, impact, mitigation and the verified fixed reference. A source tag alone does not prove qualified binary/package distribution.

## Current boundaries

The control protocol uses private Unix sockets and same-UID peer checks. Processes acting as the same user share that trust boundary. RDP and SSH require explicit endpoint trust. Profiles store references to Secret Service for credentials. Fedora COPR delivery is covered by the release checks. External interoperability, adversarial protocol and clipboard soak, and physical acceptance remain open. See the [acceptance status](spec/RUWAC_ACCEPTANCE_STATUS.md).

## Known dependency findings

The Linux v0.6.0 desktop switched to stable RSA 0.10.0 through compatible
Picky and SSPI dependency changes. RustSec lists that RSA version as patched
for RUSTSEC-2023-0071. The unsuppressed v0.6.4 advisory job passed.
[RustSec advisory](https://rustsec.org/advisories/RUSTSEC-2023-0071.html) · [v0.6.4 advisory check](https://github.com/w3fans/RUWAC/actions/runs/47133639885/job/144349741259)

### Earlier release findings

The v0.4.92 desktop lockfile resolves `curve25519-dalek` to 5.1.0, the upstream fix for RUSTSEC-2026-0620. The connector uses updated SSPI and Picky dependencies. The same CredSSP request-sizing API is exercised by the pinned RDP test peer. [Upstream advisory and fix](https://github.com/dalek-cryptography/curve25519-dalek/issues/934)

The v0.4.89 desktop lockfile included `rsa 0.10.0-rc.18` through IronRDP's `picky` and `sspi` dependencies. Its audit reported RUSTSEC-2023-0071. That desktop used password-based RDP sign-in, and whole-binary reachability was unverified. [Dependency assessment](spec/RUWAC_DEPENDENCY_SECURITY.md)

The v0.4.89 desktop scan also reports maintenance warnings for `pin-utils` and `rustls-pemfile`. The unsuppressed headless scan was clean on the same advisory snapshot. [Release advisory results](https://github.com/w3fans/RUWAC/actions/runs/46253988066/job/141318356665)


Public infrastructure privacy is separate from secret scanning. Publication checks
scan every candidate file and outgoing commit snapshot/message; deployment-specific
policy is supplied through an owner-only file outside Git. CI runs the public rules
and checksum-pinned Gitleaks against the current source. Scanner regression examples
are generated at runtime, never copied from owner infrastructure. Raw matches and
operational receipts must not be uploaded as CI artifacts or placed in issue reports.
Historical disclosures require a separate, privately reviewed cleanup decision;
cleaning the current tree does not remove old tags, clones or release descriptions.
