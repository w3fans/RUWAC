# RUWAC protected feature register

## RW-001 Persistent terminals

Detaching, attaching and reconnecting preserve live panes. Checkpoint recovery restores ended history without reviving processes.

- **Platforms** — Linux engine, Fedora desktop
- **Source components** — ruwac/crates/ruwac-core/src/lib.rs, ruwac/crates/ruwac-pty/src/lib.rs
- **Current verification** — pty, recovery, history
- **Required testcases** — C03_MULTI_FOCUS_SPLIT, C06_LIFECYCLE, DAEMON-SIGKILL-RECOVERY, CHECKPOINT-IDLE, DURABLE-PATH-AND-AUTOSAVE, DURABLE-CLOSE, CHECKPOINT-WRITE-ERROR, ORDINARY-XDG-STATE-RECOVERY, CHECKPOINT-BOUNDARIES
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/spike.py, ruwac/tests/integration/engine_lifecycle.py, ruwac/tests/integration/recovery.py, ruwac/tests/integration/checkpoint_consistency.py
- **Historical evidence** — v0.6.13 acceptance records portable update and live-session checks. v0.6.14 terminal-pty passed, and the Fedora installation preserved the old live engine.
- **Failure and cancellation** — Lost clients release attachments. Checkpoint restore exposes ended history and never restarts a child.
- **Qualification** — fixture
- **Known limitations** — External endurance pending.
- **Approved decisions** — Pending reconciliation

## RW-002 Independent workspace focus and sizing

Tabs and pane IDs retain independent focus, sizing and stable connection ownership.

- **Platforms** — Linux engine, Fedora desktop
- **Source components** — ruwac/desktop/src/view.rs, ruwac/desktop/src/worker.rs
- **Current verification** — focus
- **Required testcases** — FOCUS-PANE-INPUT-AND-PROJECTIONS, FOCUS-WINDOW-CYCLE-PREVIOUS, FOCUS-IMPLICIT-SPLIT-TARGET, FOCUS-ZOOM-AND-MINIMUM-PTY-SIZING, FOCUS-CLOSED-TARGET-REPAIR, FOCUS-IDEMPOTENCY-SCOPES, FOCUS-SHARED-CREATION-IDEMPOTENCY, FOCUS-FOREIGN-SESSION-REFUSED, FOCUS-REATTACH-CANONICAL-SEED, FOCUS-TWO-REAL-TUI-PREFIX-AND-INPUT
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/client_focus.py, ruwac/tests/integration/client_size_controller.py, ruwac/tests/integration/tab_stability.py
- **Historical evidence** — v0.6.14 multi-tab-focus and terminal-desktop-ergonomics passed in isolated fixtures.
- **Failure and cancellation** — Reject stale target selection and explicit sizing requests without moving a live process.
- **Qualification** — fixture
- **Known limitations** — Native hardware acceptance is separate.
- **Approved decisions** — Pending reconciliation

## RW-003 Screen-compatible multiplexer navigation

Screen-style commands target explicit windows and preserve detach and exact input semantics.

- **Platforms** — Linux engine, Fedora desktop
- **Source components** — ruwac/crates/ruwac-tui/src/lib.rs
- **Current verification** — screen, pty
- **Required testcases** — SCREEN-EXACT-SESSION-RESOLUTION, SCREEN-ATOMIC-LITERAL-INPUT, SCREEN-BUFFER-PASTE-AND-STUFF, SCREEN-PANE-AND-WINDOW-NAVIGATION, SCREEN-SPLIT-PRESERVES-ORIGINAL-PROCESS
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/multiplexer_commands.py, ruwac/tests/integration/mixed_nesting.py, ruwac/tests/integration/spike.py
- **Historical evidence** — v0.6.14 passed the terminal-pty and legacy-cli-comparison release gates. Specific nested-prefix behavior uses the Screen fixture named above.
- **Failure and cancellation** — Handle prefix commands in the selected client, with literal nested prefix delivery according to configuration.
- **Qualification** — fixture
- **Known limitations** — Partial Screen compatibility.
- **Approved decisions** — Pending reconciliation

## RW-004 Application input and paste framing

Keyboard and paste deliver literal input and respect application input modes.

- **Platforms** — Linux engine, Fedora desktop
- **Source components** — ruwac/desktop/src/view.rs, ruwac/crates/ruwac-tui/src/lib.rs
- **Current verification** — paste, pty
- **Required testcases** — PASTE-NO-INPUT-BEFORE-COMMIT, PASTE-BRACKETED-1MIB-UTF8-ONCE, PASTE-PENDING-CLIENT-LIMIT, PASTE-REJECTED-OR-EXPIRED-DELIVERS-NOTHING
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/atomic_paste.py, ruwac/tests/integration/native_control_keys.py
- **Historical evidence** — v0.6.14 terminal-clipboard and terminal-desktop-ergonomics passed, including generated native Control-key and explicit paste evidence.
- **Failure and cancellation** — Retain default terminal input, configured shortcuts and bracketed paste. Tests for scoped image exceptions are separate contracts.
- **Qualification** — fixture
- **Known limitations** — Physical IME and touchpad pending.
- **Approved decisions** — Pending reconciliation

## RW-005 Clipboard selection and transfer ownership

Clipboard text, selection and image attachment use bounded, explicitly authorized transfers. A nested middle-click waits for the current desktop PRIMARY when the outer RUWAC terminal acknowledges the request, even when the owner responds slowly. Released selections preserve the exact text in desktop PRIMARY. Ordinary typing can clear the highlight without replacing either desktop selection. Copy-on-select and the existing explicit copy bindings publish to CLIPBOARD according to the owner settings. A middle-click pastes the current PRIMARY between independent desktop applications and local, direct SSH and nested RUWAC terminals, including across two SSH endpoints. A nested application can publish a desktop OSC 52 CLIPBOARD offer through the existing user-consent route. An unsolicited write preserves the independent desktop owner.

- **Platforms** — Linux engine, Fedora desktop
- **Source components** — ruwac/desktop/src/clipboard.rs, ruwac/desktop/src/terminal_primary.rs
- **Current verification** — paste, native-paste, native-nested-clipboard
- **Required testcases** — NATIVE-NESTED-PRIMARY-DELAYED, NATIVE-PRIMARY-CROSS-SSH, NATIVE-PRIMARY-LOCAL-TO-SSH, NATIVE-PRIMARY-SSH-TO-NESTED, NATIVE-PRIMARY-SSH-TO-LOCAL, NATIVE-PRIMARY-LOCAL-TO-LOCAL, NATIVE-LOCAL-SHELL-PRIMARY-SELECTION, NATIVE-DIRECT-SSH-SHELL-PRIMARY-SELECTION, NATIVE-PRIMARY-COPY-PREFERENCES, NATIVE-PRIMARY-DESKTOP-BIDIRECTIONAL, NATIVE-PRIMARY-CLIPBOARD-AFTER-HIGHLIGHT-CLEARS, NATIVE-PRIMARY-NESTED-TO-NESTED, NATIVE-APP-SELECTION-EXPLICIT-COPY, NATIVE-APP-SELECTION-INTERRUPT-RESTORED, NATIVE-APP-SELECTION-PENDING-CTRL-C, NATIVE-APP-SELECTION-PENDING-CTRL-SHIFT-C, NATIVE-APP-SELECTION-FAILED-REPLY-KEEPS-CLIPBOARD, NATIVE-APP-SELECTION-NEW-OWNER-CANCELS-REPLY, NATIVE-OSC52-NESTED-UNSOLICITED-REFUSED, NATIVE-OSC52-NESTED-USER-CLICK-PUBLISHES
- **Related feature contracts** — RW-016, RW-017, RW-018, RW-019
- **Evidence and contracts** — ruwac/tests/integration/terminal_clipboard.py, ruwac/tests/integration/terminal_desktop_clipboard.py, ruwac/tests/integration/native_nested_clipboard.py, ruwac/tests/integration/primary_wayland.py, ruwac/tests/integration/native_program_selection.py
- **Historical evidence** — v0.6.12 published reconciliation records nested selection, PRIMARY and image staging. v0.6.14 terminal-clipboard, primary-bridge and png-attachment gates passed.
- **Failure and cancellation** — Revoke clipboard reads on owner or focus changes. Keep PRIMARY and explicit desktop clipboard paste as distinct actions. An acknowledged PRIMARY request that times out sends no bytes. A delayed application copy preserves the foreground process. Reject a late result after focus and PRIMARY ownership move to another client, and restore Ctrl+C to the foreground after selection expiry.
- **Qualification** — partial
- **Known limitations** — The paste check covers headless behavior. Native PNG and explicit paste have dedicated child contracts. Older outer terminals retain the legacy Screen buffer fallback. Additional PRIMARY and RDP interoperability cases still need individually named gates. The named cross-SSH case verifies a nested unmodified drag, an independent desktop PRIMARY read, and a native middle-click into a different strictly authenticated direct SSH endpoint. Local and direct SSH shell cases also verify unmodified selection of ordinary ls output. Native middle-click also moves exact PRIMARY between an independent desktop entry and RUWAC in both directions. Named native transfers also cover local to local, local to direct SSH, direct SSH to local, direct SSH to RUWAC nested on a different authenticated endpoint, and between two nested RUWAC sessions backed by independent authenticated endpoints and engines. Those checks require byte-exact desktop PRIMARY and PTY delivery, unchanged source output, and zero input to inactive receivers. Additional remote combinations and external-host observations remain separate. Physical three-finger tap remains owner acceptance. Mouse-reporting application selection and delayed copy use a generated PTY producer and native compositor events. The named OSC 52 cases cover a generated application in local nested RUWAC with a native user click and an independent Wayland reader.
- **Approved decisions** — [Owner desktop checklist](https://github.com/w3fans/RUWAC/issues/66), D01, D02, D03.

## RW-006 Mouse reporting, selection and scrollback

Mouse, scrollback and selection preserve application reporting and long-history text. In nested RUWAC, dragging over Codex, Claude Code or Kimi output selects the text and offers it to PRIMARY. Plain clicks and wheel input still reach the mouse-reporting agent. Ordinary shell output is selectable with an unmodified left-button drag in a local terminal, direct SSH or nested remote RUWAC. Shift+drag may override an agent actively handling mouse input. Selection extends while scrolling earlier wrapped or multiline Unicode output and finishes when released at the edge. Double-click selects a word.

- **Platforms** — Linux engine, Fedora desktop
- **Source components** — ruwac/desktop/src/view.rs, ruwac/desktop/src/terminal_history.rs
- **Current verification** — mouse, styles, native-paste, local-image-hover
- **Required testcases** — NATIVE-DOUBLE-CLICK-WORD-SELECTION, NATIVE-WHEEL-DRAG-UNICODE-PRIMARY, NATIVE-NONBREAKING-SPACE-HISTORY-PRIMARY, NATIVE-KIMI-NODE-MOUSE-SELECTION, LOCAL-IMAGE-HOVER-PRESERVES-OFFER, LOCAL-IMAGE-SHIFT-HOVER-PRESERVES-OFFER, LOCAL-IMAGE-DRAG-CANCELS-OFFER, LOCAL-IMAGE-WHEEL-CANCELS-OFFER
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/nested_mouse.py, ruwac/tests/integration/terminal_styles_apps.py, ruwac/tests/integration/screen_copy.py, ruwac/tests/integration/native_word_selection.py, ruwac/tests/integration/native_nested_clipboard.py, ruwac/tests/integration/native_program_selection.py, ruwac/tests/integration/native_wrapped_link_copy.py, ruwac/tests/integration/selection_history.py, ruwac/tests/integration/local_image_hover_handoff.py
- **Historical evidence** — Signed v0.6.13 desktop retained both colors across 38 scrollback rows and reached 67 visual rows by outside-edge drag on isolated Mutter. See the acceptance status record.
- **Failure and cancellation** — Preserve application mouse events, selection modifiers, scrollback bounds and release after a drag exits the viewport.
- **Qualification** — fixture
- **Known limitations** — Physical edge drag and touchpad pending. Existing native word selection, nested drag and history fixtures cover generated input. The native wheel case verifies wrapped multiline Unicode and an independent Wayland PRIMARY read after release at the edge. A native generated Kimi process title fixture verifies selection while retaining application clicks and wheel input. Actual agent selection in all provider and SSH combinations remains open.
- **Approved decisions** — [Owner desktop checklist](https://github.com/w3fans/RUWAC/issues/66), D01, D04, D05, D06.

## RW-007 Verified SSH and saved endpoints

Saved SSH and jump routing preserve original endpoint identity and host-key verification.

- **Platforms** — Fedora desktop
- **Source components** — ruwac/desktop/src/ssh_transport.rs, ruwac/desktop/src/launches.rs
- **Current verification** — Pending reconciliation
- **Required testcases** — SSH-JUMP-SFTP-UPLOAD-DOWNLOAD, SSH-JUMP-INDEPENDENT-HOST-TRUST, SSH-JUMP-INDEPENDENT-AUTHENTICATION, SSH-JUMP-RESUME-ROUTE-GUARD, SSH-JUMP-CANCEL-PRESERVES-DESTINATION, SSH-JUMP-RSYNC-RECURSIVE, SSH-JUMP-TERMINAL-ARGV, SSH-JUMP-OWNED-PROCESS-CLEANUP
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/ssh_access.py, ruwac/tests/integration/ssh_jump.py, ruwac/tests/integration/ssh_recovery_identity.py
- **Historical evidence** — v0.6.14 passed ssh-key-access, ssh-gateway and original-endpoint-recovery with generated authenticated transports.
- **Failure and cancellation** — Refuse an unknown or changed connection identity outside the existing trust-confirmation route.
- **Qualification** — separate-gate
- **Known limitations** — Existing isolated SSH CI and authorized external acceptance.
- **Approved decisions** — Pending reconciliation

## RW-008 File transfer and recovery

SFTP and rsync act on the saved endpoint and preserve interrupted transfer recovery.

- **Platforms** — Fedora desktop
- **Source components** — ruwac/desktop/src/files.rs, ruwac/desktop/src/ssh_transport.rs
- **Current verification** — Pending reconciliation
- **Required testcases** — SFTP-RESUME-UPLOAD-OVERWRITE, SFTP-RESUME-DOWNLOAD-OVERWRITE, SFTP-RESUME-TAMPER-DISCARD, SFTP-RESUME-SOURCE-DESTINATION-GUARDS, SFTP-RESUME-SYMLINK-PROFILE-GUARDS, SFTP-RESUME-ORIGINAL-HOST-IDENTITY, SFTP-REAL-TRANSPORT-LOSS-RESUME, SFTP-REAL-CONCURRENT-JOB-LOCK, SFTP-JOURNAL-QUOTA-128, SFTP-REAL-ENCRYPTED-KEY-SECRET-SERVICE, SFTP-NATIVE-PENDING-RESUME, SFTP-NATIVE-KEY-PASSPHRASE-EDITOR
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/sftp.py, ruwac/tests/integration/sftp_resume.py, ruwac/tests/integration/ssh_access.py
- **Historical evidence** — v0.6.12 public acceptance records interrupted SFTP and rsync transfer checks. v0.6.14 passed sftp-rsync-recovery.
- **Failure and cancellation** — Retain overwrite confirmation, cancellation and recovery bound to the original endpoint.
- **Qualification** — separate-gate
- **Known limitations** — Existing file transport fixtures. Multi-host scale is pending.
- **Approved decisions** — Pending reconciliation

## RW-009 RDP connection and clipboard generations

RDP clipboard and resolution preserve validated connection identity through reconnect.

- **Platforms** — Fedora desktop
- **Source components** — ruwac/desktop/src/rdp.rs, ruwac/desktop/src/cliprdr.rs
- **Current verification** — Pending reconciliation
- **Required testcases** — TRUST-FOREGROUND-AUTO-PROMPT-BACKGROUND-DEFERRED, TRUST-DEFAULT-REJECT-CANCEL, TRUST-ONCE-AUTHENTICATED, TRUST-ONCE-NOT-CHECKPOINTED, TRUST-SAVE-FRESH-METADATA, TRUST-SAVED-RESTART, TRUST-CHANGED-REQUIRES-CONFIRMATION, TRUST-CHANGED-EXPLICIT-REPLACEMENT, TRUST-STALE-ENDPOINT-REFUSED
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/rdp_acceptance.py, ruwac/tests/integration/rdp_clipboard.py, ruwac/tests/integration/rdp_trust.py
- **Historical evidence** — v0.6.13 public acceptance reports 66 byte-exact clipboard transfers over authenticated loopback RDP. v0.6.14 passed rdp-cliprdr-loopback and rdp-clipboard-ordering.
- **Failure and cancellation** — Revoke transfers on a changed connection. Retain applicable Windows and GNOME destination acceptance scopes.
- **Qualification** — separate-gate
- **Known limitations** — Loopback/native fixtures separately. Physical Windows and GNOME handover remain distinct.
- **Approved decisions** — Pending reconciliation

## RW-010 SSH Web Preview

Remote Web Preview routes through the verified SSH endpoint to a loopback service.

- **Platforms** — Fedora desktop
- **Source components** — ruwac/desktop/src/web_route.rs, ruwac/desktop/src/ssh_transport.rs
- **Current verification** — web-preview
- **Required testcases** — WEB-PREVIEW-USES-ORIGINAL-SSH-MACHINE, WEB-PREVIEW-REFUSES-OTHER-ORIGINS, WEB-PREVIEW-REVOKED-WITH-CONNECTION, WEB-PREVIEW-CLOSE-KEEPS-TERMINALS, WEB-PREVIEW-RESTORES-DISCONNECTED
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/web_preview.py, ruwac/tests/integration/web_ssh_preview.py, ruwac/tests/integration/web_remote_tls.py
- **Historical evidence** — v0.6.12 public acceptance records 16 Web Preview checks. v0.6.14 passed web-preview.
- **Failure and cancellation** — Restrict preview to the authenticated loopback route and revoke it when the owning connection changes.
- **Qualification** — fixture
- **Known limitations** — Two generated SSH identities on one host with a test-only port translation. No separate machine or physical input. Runs on a desktop host before release, because hosted containers refuse the browser sandbox.
- **Approved decisions** — Pending reconciliation

## RW-011 Agent launch and identity

Agent launch and reconnect resolve the intended session and workspace without implicit re-targeting.

- **Platforms** — Linux engine, Fedora desktop
- **Source components** — ruwac/desktop/src/agent_launch.rs, ruwac/desktop/src/sessions.rs
- **Current verification** — agent
- **Required testcases** — LOOKUP-REUSES-SESSION-IN-ANOTHER-ENGINE, LOOKUP-NEW-SESSION-STAYS-IN-PANE-ENGINE, LOOKUP-AMBIGUOUS-NAME-REFUSED, LOOKUP-SESSION-ID-SELECTS-ITS-ENGINE, LOOKUP-LISTS-ENGINES-AND-DUPLICATES, LOOKUP-WIPE-REMOVES-ONLY-DEAD-SESSIONS, LOOKUP-WIPE-NAME-FINDS-OTHER-ENGINE
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/agent_session.py, ruwac/tests/integration/engine_session_lookup.py, ruwac/tests/integration/native_observed_agent.py, ruwac/tests/integration/native_observed_preserved_agent.py, ruwac/tests/integration/test_agent_bootstrap.py
- **Historical evidence** — v0.6.14 passed agent-launch. Exact process discovery and saved identity remained in the source checks. Signed-in provider acceptance remains separate.
- **Failure and cancellation** — Select the original agent, pane and engine. Where an identity is unavailable, preserve the current session.
- **Qualification** — partial
- **Known limitations** — Real authenticated remote and native workspace separately.
- **Approved decisions** — Pending reconciliation

## RW-012 Fedora installation and engine lifecycle

Fedora RPMs remain matched, with verified update and rollback paths and uninterrupted existing sessions.

- **Platforms** — Fedora 45
- **Source components** — ruwac/desktop/src/updates.rs, ruwac/crates/ruwac-cli/src/main.rs
- **Current verification** — updates, release
- **Required testcases** — UPDATE-ONLY-RUWAC-PACKAGES, UPDATE-FAILURE-KEEPS-INSTALLED-VERSION, UPDATE-NEVER-TOUCHES-RUNNING-ENGINES, UPDATE-DEFERS-TO-SYSTEM-UPDATE, UPDATE-KEEPS-DESKTOP-MATCHED
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/test_package_update.py, ruwac/tests/integration/test_rpm_updates.py, ruwac/tests/integration/test_acceptance_gate.py, ruwac/tests/integration/rpm_packages.py
- **Historical evidence** — v0.6.14 passed package-installation-rollback and signed RPM publication on Fedora 43, 44, 45 and Rawhide x86_64. The Fedora 45 update preserved the older live engine.
- **Failure and cancellation** — Retain read-only checks and preview restart impacts. Keep existing engines alive through normal package updates.
- **Qualification** — partial
- **Known limitations** — Managed RPM install and rollback remain release gates.
- **Approved decisions** — Pending reconciliation

## RW-013 Portable Linux CLI distribution

Published portable CLI has tested package identity, installability and explicit OS scope.

- **Platforms** — Debian 12/13 CLI, Ubuntu 22.04/24.04 CLI
- **Source components** — ruwac/crates/ruwac-cli/src/main.rs
- **Current verification** — portable
- **Required testcases** — PORTABLE-PACKAGES-REPRODUCIBLE, PORTABLE-UNSAFE-CONTENT-REFUSED, PORTABLE-PUBLISHED-FILES-PRESERVED, PORTABLE-IDENTITY-VERIFIED
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/test_portable_cli.py, ruwac/tests/integration/portable_cli.py
- **Historical evidence** — The v0.6.13 public record verifies portable packages on Debian 12 and 13 and Ubuntu 22.04 and 24.04 userspaces, including a session-preserving upgrade.
- **Failure and cancellation** — Refuse unverified updates and retain the prior installation if preparation fails.
- **Qualification** — partial
- **Known limitations** — Pinned userspace tests run on tags. Actual Proxmox is pending.
- **Approved decisions** — Pending reconciliation

## RW-014 Versioned RUWAC protocol

Published protocol requests are correlated, bounded and compatible with declared client capabilities.

- **Platforms** — Linux engine, macOS client interoperability
- **Source components** — ruwac/crates/ruwac-protocol/src/lib.rs
- **Current verification** — protocol-live, pty
- **Required testcases** — health-unicode-id, unknown-version, unknown-method, schema-v0
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — engineering/fixtures/protocol-v0.json, architecture/02-PROTOCOL-V0.md, ruwac/tests/integration/spike.py, ruwac/tests/integration/render_cells.py
- **Historical evidence** — v0.6.14 exact-source checks passed deterministic protocol vectors on the compiled engine.
- **Failure and cancellation** — Reject invalid, oversized or incompatible messages with a protocol error.
- **Qualification** — fixture
- **Known limitations** — Portable bytes fixtures cover protocol only. Native macOS acceptance belongs to its maintainer.
- **Approved decisions** — Pending reconciliation

## RW-015 Bounded idle resources and latency

Startup, memory, idle work and typing stay within measured release tolerances.

- **Platforms** — Linux engine, Fedora desktop
- **Source components** — ruwac/desktop/src/worker.rs, ruwac/crates/ruwac-core/src/lib.rs
- **Current verification** — idle
- **Required testcases** — IDLE-HISTORY-SAVED-ONCE, IDLE-ENGINE-STOPS-WRITING, IDLE-ENGINE-CPU-BOUNDED, IDLE-ENGINE-MEMORY-BOUNDED
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/idle_resources.py, ruwac/tests/benchmarks/startup.py, ruwac/tests/benchmarks/typing_latency.py, spec/RUWAC_TYPING_LATENCY_2026-11-04.md
- **Historical evidence** — v0.6.13 public acceptance records one hour over OpenSSH with twenty windows, 484 verified inputs and 120 forced drops. v0.6.14 passed the gated idle-resources workload.
- **Failure and cancellation** — Require matched workloads and environments before interpreting changes in performance.
- **Qualification** — partial
- **Known limitations** — The idle engine is bounded on every change. Startup and typing latency remain host-specific comparative release checks.
- **Approved decisions** — Pending reconciliation

## RW-016 Local agent screenshot attachment

In a ready local Codex or Claude Code pane, Ctrl+V with a PNG-only desktop clipboard attaches that exact PNG in the selected draft through the guarded local or nested RUWAC route. Delivery never submits the draft. The Controls PNG action uses the same guarded attachment route in a direct or nested local Codex or Claude Code pane. An eligible Kimi Code draft with an image-capable model uses its native clipboard image attachment. Both Ctrl+V and the explicit Controls action keep the draft unsubmitted.

- **Platforms** — Fedora Linux GTK, GNOME Wayland
- **Source components** — ruwac/desktop/src/image_attach.rs, ruwac/crates/ruwac-tui/src/local_image.rs
- **Current verification** — native-paste, local-image-hover
- **Required testcases** — LOCAL-PNG-CODEX-DIRECT, LOCAL-PNG-CLAUDE-DIRECT, LOCAL-PNG-CODEX-NESTED, LOCAL-PNG-CLAUDE-NESTED, LOCAL-PNG-FOREGROUND-REPLACEMENT, CONTROLS-PNG-CODEX-DIRECT, CONTROLS-PNG-CLAUDE-DIRECT, CONTROLS-PNG-CODEX-NESTED, CONTROLS-PNG-CLAUDE-NESTED, LOCAL-IMAGE-HOVER-PRESERVES-OFFER, LOCAL-IMAGE-SHIFT-HOVER-PRESERVES-OFFER, LOCAL-IMAGE-DRAG-CANCELS-OFFER, LOCAL-IMAGE-WHEEL-CANCELS-OFFER, LOCAL-PNG-KIMI-DIRECT, LOCAL-PNG-KIMI-NESTED, CONTROLS-PNG-KIMI-DIRECT, CONTROLS-PNG-KIMI-NESTED
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/local_image_native.py, ruwac/tests/integration/desktop_local_image_key.py, ruwac/tests/fixtures/delayed_png_offer.c, ruwac/tests/integration/run_native_clipboard.py, ruwac/tests/integration/native_local_ctrl_v.py, ruwac/tests/integration/local_image_hover_handoff.py, ruwac/tests/fixtures/kimi_clipboard_receiver.py
- **Historical evidence** — v0.4.84 source predates the v0.4.85 removal in 53be3a0209c830f8ada6ec1e76cebcd9fd2b8b98. Signed Fedora v0.6.13 fails the native Ctrl+V assertion. Signed Fedora v0.6.14 passes direct and nested generated receiver coverage for Codex and Claude. Signed Fedora v0.6.17 attached the exact PNG to actual Codex 0.177.1 and Claude Code 2.1.334 drafts in headless local PTYs with an isolated native desktop clipboard, without submitting.
- **Failure and cancellation** — Reject malformed PNGs and changed focus, ownership or destination. Preserve the active process and avoid sending Enter.
- **Qualification** — partial-native
- **Known limitations** — Generated agents exercise transport and draft input. Signed-in provider and physical input require separate evidence. Official Kimi Code 2.10.0 consumed the exact image through native Ctrl+V in direct and nested local test sessions using an isolated image-capable model. Direct and nested generated Kimi receivers consume the exact desktop PNG through the shortcut and Controls. Genuine Kimi 2.10.0 also exercised explicit Controls in direct and nested sessions with PNG-only and mixed PNG/text offers. Signed-in provider and external desktop testing remain separate.
- **Approved decisions** — Owner Ctrl+V restoration directive, 2026-12-11. Accepted shortcuts restored through PR #56. [Owner desktop checklist](https://github.com/w3fans/RUWAC/issues/66), D07, D08, D12.

## RW-017 Saved SSH screenshot delivery

In a saved SSH terminal with a PNG-only clipboard, Ctrl+V delivers the exact PNG through the original authenticated connection to the selected pane. The remote path route inserts one correctly quoted path into that pane. The managed Kimi route supplies the same bytes to the provider clipboard reader and checks that the image appears in the draft. The Controls PNG action uses the exact selected remote target and can select PNG from a mixed-format clipboard. Direct and supported nested SSH workflows attach the screenshot to the selected Codex, Claude Code or image-capable Kimi draft. Report attachment confirmation only when the agent consumes the screenshot.

- **Platforms** — Fedora Linux GTK, GNOME Wayland
- **Source components** — ruwac/desktop/src/remote_paste.rs, ruwac/desktop/src/remote_paste_upload.rs, ruwac/desktop/src/launches.rs
- **Current verification** — native-paste
- **Required testcases** — SSH-PNG-ORIGINAL-PANE, SSH-PNG-UNICODE-SPACE-PATH, SSH-PNG-FOCUS-CHANGE, SSH-PNG-TAB-SWITCH, SSH-PNG-PANE-CLOSURE, SSH-PNG-TRANSPORT-LOSS, SSH-PNG-OFFER-REPLACEMENT, CONTROLS-PNG-SAVED-SSH, NATIVE-KIMI-CTRL-V-ORIGINAL-SSH, NATIVE-KIMI-CONTROLS-SSH, NATIVE-KIMI-CTRL-V-SSH-TAB-CANCELLATION
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/ssh_image_paste.py, ruwac/tests/integration/run_native_clipboard.py, ruwac/tests/integration/kimi_image_attachment.py
- **Historical evidence** — v0.4.84 source predates the v0.4.85 removal. The signed Fedora v0.6.13 desktop passes native Ctrl+Shift+V and fails the required Ctrl+V upload, forwarding the literal control byte. Signed Fedora v0.6.14 passes both over authenticated OpenSSH with the exact PNG digest and quoted Unicode and space-containing path. Signed Fedora v0.6.17 delivered the exact PNG into actual Codex and Claude Code drafts from native Ctrl+V and the Controls action over saved direct and nested authenticated SSH, with generated offline credentials and no submission. Signed Fedora v0.6.20 passed explicit Controls attachment to official Kimi Code 2.10.0. The exact merge candidate for PR #81 also verified native Ctrl+V, tab-switch cancellation and headless attachment with the official CLI, authenticated OpenSSH and an isolated image-capable model. Signed Fedora v0.6.20 uploaded the PNG from native Ctrl+V without producing a Kimi draft attachment. The installed signed Fedora v0.6.21 package pair passed the official Kimi native Ctrl+V, tab-switch cancellation and Controls cases.
- **Failure and cancellation** — Cancel on focus, pane, endpoint, transport or clipboard changes. Send zero bytes to a decoy pane and never send Enter.
- **Qualification** — partial-native
- **Known limitations** — Saved SSH connections require their original protected transport. Automatic Kimi attachment requires a supported managed SSH view and an image-capable model. The required native suite uses generated receivers to verify exact PNG bytes, draft delivery, pane binding and cancellation. The official Kimi qualification uses an isolated model. Signed-in providers and external hosts require separate qualification.
- **Approved decisions** — Owner Ctrl+V restoration directive, 2026-12-11. Accepted shortcuts restored through PR #56. [Owner desktop checklist](https://github.com/w3fans/RUWAC/issues/66), D07, D08, D12.

## RW-018 Ordinary terminal Control keys

An ordinary terminal application receives literal Ctrl-letter keys in its focused pane. Ctrl+V remains literal unless an eligible guarded image paste or explicit configured shortcut applies. Authenticated direct SSH and nested RUWAC deliver Ctrl+S, Ctrl+X, Ctrl+X then Ctrl+S, Ctrl+X then Enter, and Ctrl+X then Ctrl+E to the exact foreground PTY.

- **Platforms** — Fedora Linux GTK, GNOME Wayland
- **Source components** — ruwac/desktop/src/view.rs
- **Current verification** — native-paste
- **Required testcases** — LOCAL-TEXT-CTRL-V-KIMI-NESTED, LOCAL-TEXT-CTRL-V-KIMI-DIRECT, LOCAL-TEXT-CTRL-V-CODEX-DIRECT, LOCAL-TEXT-CTRL-V-CODEX-NESTED, LOCAL-TEXT-CTRL-V-CLAUDE-DIRECT, LOCAL-TEXT-CTRL-V-CLAUDE-NESTED, NATIVE-ORDINARY-CTRL-LETTERS, NATIVE-ORDINARY-CTRL-V-PNG, NATIVE-ORDINARY-CTRL-X-CTRL-S, NATIVE-DIRECT-SSH-CONTROL-KEYS, NATIVE-NESTED-SSH-CONTROL-KEYS
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/native_control_keys.py, ruwac/tests/integration/run_native_clipboard.py, ruwac/tests/integration/native_local_ctrl_v.py
- **Historical evidence** — v0.6.13 includes earlier native Control-key coverage. Signed Fedora v0.6.14 passes native Control keys and literal Ctrl+V in an ordinary PTY with a PNG-only clipboard.
- **Failure and cancellation** — An ineligible image target receives the original input. Never apply the image route based solely on model-like terminal text.
- **Qualification** — partial-native
- **Known limitations** — Compositor-generated input qualifies native routing, with physical keyboard layouts tracked separately. The direct and nested OpenSSH fixtures verify the exact bytes for each Control key and sequence in the selected foreground PTY. Signed-in provider shortcuts and physical layouts remain separate.
- **Approved decisions** — Owner Ctrl+V restoration directive, 2026-12-11. Accepted shortcuts restored through PR #56. [Owner desktop checklist](https://github.com/w3fans/RUWAC/issues/66), D08, D09.

## RW-019 Explicit desktop clipboard paste

Ctrl+Shift+V, or the owner-configured binding, invokes desktop paste in a focused native terminal. Existing plain text and supported PNG offers follow their respective routes with correct terminal paste framing.

- **Platforms** — Fedora Linux GTK, GNOME Wayland
- **Source components** — ruwac/desktop/src/view.rs, ruwac/desktop/src/clipboard.rs
- **Current verification** — native-paste
- **Required testcases** — NATIVE-EXPLICIT-TEXT-PASTE, NATIVE-EXPLICIT-PNG-PASTE, NATIVE-CONFIGURED-PASTE, NATIVE-MALFORMED-PNG, SSH-EXPLICIT-TEXT-PASTE
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/terminal_desktop_clipboard.py, ruwac/tests/integration/desktop_local_image_key.py, ruwac/tests/integration/ssh_image_paste.py, ruwac/tests/integration/run_native_clipboard.py, ruwac/tests/integration/native_local_ctrl_v.py
- **Historical evidence** — Signed Fedora v0.6.14 passes explicit native Ctrl+Shift+V for text and PNG, configured paste and malformed PNG rejection.
- **Failure and cancellation** — Cancel a stale transfer and reject malformed images without inserting partial data.
- **Qualification** — partial-native
- **Known limitations** — PRIMARY and RDP clipboard acceptance retain their existing separate contracts.
- **Approved decisions** — Owner Ctrl+V restoration directive, 2026-12-11. Accepted shortcuts restored through PR #56. [Owner desktop checklist](https://github.com/w3fans/RUWAC/issues/66), D08.

## RW-020 Terminal Controls clipboard staging and acknowledgment

In the gear menu, Stage clipboard PNG stores a validated desktop PNG privately, displays its dimensions and byte count, and offers Copy file path. Clear message visibly acknowledges delivery warnings in the selected terminal tab without clearing terminal history.

- **Platforms** — Fedora Linux GTK, GNOME Wayland
- **Source components** — ruwac/desktop/src/main.rs, ruwac/desktop/src/chrome.rs, ruwac/desktop/src/staging.rs
- **Current verification** — native-paste
- **Required testcases** — CONTROLS-STAGE-PNG, CONTROLS-CLEAR-MESSAGE
- **Related feature contracts** — RW-005, RW-016, RW-017
- **Evidence and contracts** — ruwac/tests/integration/native_local_ctrl_v.py, ruwac/tests/integration/native_rust.py
- **Historical evidence** — Clear message and Stage clipboard PNG existed in the Controls menu before v0.6.16. The restored Controls attachment path is also compared against the signed v0.6.16 build.
- **Failure and cancellation** — Display a message when no eligible terminal is selected or PNG staging fails. Acknowledgment preserves terminal history.
- **Qualification** — partial-native
- **Known limitations** — The native fixtures use independent generated clipboard owners and compositor events. Physical touchpad input requires its own qualification.
- **Approved decisions** — [Owner desktop checklist](https://github.com/w3fans/RUWAC/issues/66), D10, D11.

## RW-021 Machines search preserves saved endpoints

Alt+M opens Machines search from the workspace. A clean Machine properties editor closes and hands input to search. An editor with unsaved edits keeps its draft and asks the user to save or cancel before searching.

- **Platforms** — Fedora Linux GTK, GNOME Wayland
- **Source components** — ruwac/desktop/src/profiles.rs, ruwac/desktop/src/sidebar_shell.rs, ruwac/desktop/src/shortcuts.rs
- **Current verification** — native-machine-search
- **Required testcases** — ALT-M-SEARCH-PRESERVES-SAVED-HOST, ALT-M-FROM-CLEAN-EDITOR-SEARCHES-WITHOUT-RETARGETING, ALT-M-FROM-DIRTY-EDITOR-PROTECTS-HOST-AND-KEEPS-DRAFT
- **Related feature contracts** — Pending reconciliation
- **Evidence and contracts** — ruwac/tests/integration/native_machine_filters.py
- **Historical evidence** — PR #75 reproduced the address overwrite on signed v0.6.17 and restored isolated native search. Signed v0.6.19 passes the workspace, clean editor and unsaved editor cases.
- **Failure and cancellation** — An attempted search from a dirty editor does not change the stored endpoint or the draft. It consumes the attempted query until the user deliberately resumes editing or leaves the editor.
- **Qualification** — partial-native
- **Known limitations** — The native runner injects keyboard input through Mutter. The test uses generated saved endpoints and performs no network connection.
- **Approved decisions** — Owner s5 incident and accepted Alt+M fix in [PR #75](https://github.com/w3fans/RUWAC/pull/75).

## RW-022 RDP certificate trust when copying machines

Copy machine gives the new machine and its endpoints independent identities. It drops the saved endpoint certificate approvals from the copies and retains configured CA file references. The source machine and its saved approvals are preserved.

- **Platforms** — Fedora Linux GTK, GNOME Wayland
- **Source components** — ruwac/desktop/src/profiles.rs, ruwac/desktop/src/rdp_trust.rs
- **Current verification** — native-paste
- **Required testcases** — NATIVE-RDP-MACHINE-COPY-CLEARS-ENDPOINT-PINS, NATIVE-RDP-MACHINE-COPY-PRESERVES-CA-AND-SOURCE
- **Related feature contracts** — RW-009
- **Evidence and contracts** — ruwac/tests/integration/native_rdp_copy_trust.py, spec/RUWAC_API_CONTRACT.md
- **Historical evidence** — The v0.6.21 native GTK editor copied the selected and linked endpoint certificate pins. PR #87 preserves CA files and the original profiles while clearing copied pins.
- **Failure and cancellation** — A copied endpoint must establish trust for its own host and port. Canceling certificate review aborts that attempt. Existing trust validation stays in force.
- **Qualification** — partial-native
- **Known limitations** — The native editor check exercises persisted generated profiles. The existing loopback RDP tests separately verify actual TLS and certificate review.
- **Approved decisions** — Owner-reported copied GNOME certificate behavior and RUWAC PR #87.
