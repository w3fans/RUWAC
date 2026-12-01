# Verification entry points

Run commands from a public clone with Python 3.11 or later, Git, and the [build prerequisites](../CONTRIBUTING.md). Keep evidence and Cargo output outside the source.

```sh
python3 engineering/verify.py check --base upstream/main --candidate HEAD
python3 engineering/verify.py run fast --evidence /tmp/ruwac-fast-evidence
cargo build --locked --manifest-path ruwac/Cargo.toml
python3 engineering/verify.py run headless --binary ruwac/target/debug/ruwac --evidence /tmp/ruwac-pty-evidence
python3 engineering/protocol.py --binary ruwac/target/debug/ruwac
```

Evidence directories must be new for each run. PTY checks use a short temporary socket path and copy regular fixture output into the evidence directory under `fixtures/`. For independent review, export the verifier, its policy, and the architecture baseline from the approved base revision. Invoke that copy against the candidate. The checker binds all three files to the specified base commit. Set `--root` before the subcommand when the current directory differs.

[GitHub quality](../.github/workflows/quality.yml) runs the existing Rust, Fedora, SSH and privacy checks on disposable hosted workers. The fast suite exercises packaging, update, privacy and contract tooling. The full suite combines fast checks with the headless suite. The headless suite reuses real PTY integration fixtures and binds the binary checksum to the trace. Each run includes per-command outcomes, artifact identity and a capability summary. Protected tests, CI and release definitions require maintainer review.

Native, transport and packaging acceptance use the existing fixtures referenced by the capability inventory and the release controller. They can need generated peers, a disposable compositor, or the host appropriate to the behavior. The [clipboard/RDP matrix](../spec/RUWAC_CLIPBOARD_RDP_TEST_MATRIX.md) defines physical acceptance. The [Fedora package checks](../ruwac/packaging/fedora/README.md) cover installation tooling. Build and release qualification use their established asynchronous workflows and resource bounds. A CI run ID links to long-running job results. Use conventional CI or existing timers when scheduling deterministic checks.
