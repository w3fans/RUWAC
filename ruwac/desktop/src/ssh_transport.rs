//! An implicit upload reuses the terminal's authenticated OpenSSH transport.
//! No alias/configuration lookup may create a replacement connection.
use std::{
    fs, io,
    os::fd::{AsRawFd, FromRawFd, OwnedFd},
    os::unix::fs::{DirBuilderExt, FileTypeExt, MetadataExt},
    path::{Path, PathBuf},
};

const MAX_CONTROLS: usize = 512;

fn private_dir(path: &Path) -> io::Result<()> {
    let metadata = fs::symlink_metadata(path)?;
    if !metadata.is_dir()
        || metadata.uid() != unsafe { libc::geteuid() }
        || metadata.mode() & 0o777 != 0o700
    {
        return Err(io::Error::other("Unsafe SSH transport directory"));
    }
    Ok(())
}

fn runtime() -> PathBuf {
    // A short kernel-managed path also works when the desktop's private
    // XDG_RUNTIME_DIR is too long for an OpenSSH Unix control socket.
    PathBuf::from(format!("/run/user/{}", unsafe { libc::geteuid() }))
}

fn folder() -> io::Result<PathBuf> {
    let root = runtime();
    private_dir(&root)?;
    let folder = root.join("ruwac-ssh");
    match fs::DirBuilder::new().mode(0o700).create(&folder) {
        Ok(()) => (),
        Err(e) if e.kind() == io::ErrorKind::AlreadyExists => (),
        Err(e) => return Err(e),
    }
    private_dir(&folder)?;
    Ok(folder)
}

pub fn valid(token: &str) -> bool {
    ruwac_protocol::valid_id(token, "transport")
}

fn path(token: &str) -> io::Result<PathBuf> {
    if !valid(token) {
        return Err(io::Error::other("Invalid SSH transport identity"));
    }
    let path = folder()?.join(token);
    if path.as_os_str().as_encoded_bytes().len() > 99 {
        return Err(io::Error::other("SSH transport path is too long"));
    }
    Ok(path)
}

/// Call before adding the optional SSH_ASKPASS environment wrapper. OpenSSH
/// command-line options come first so saved/user config cannot override them.
pub fn prepare(argv: &[String]) -> io::Result<Vec<String>> {
    if argv.first().map(String::as_str) != Some("ssh") {
        return Err(io::Error::other("Expected an SSH launch"));
    }
    let folder = folder()?;
    if fs::read_dir(&folder)?.take(MAX_CONTROLS).count() >= MAX_CONTROLS {
        return Err(io::Error::other("SSH transport capacity reached"));
    }
    let token = ruwac_protocol::id("transport");
    let path = path(&token)?;
    if fs::symlink_metadata(&path).is_ok() {
        return Err(io::Error::other("SSH transport identity already exists"));
    }
    let mut planned = vec![
        "ssh".into(),
        "-o".into(),
        "ControlMaster=yes".into(),
        "-o".into(),
        "ControlPersist=no".into(),
        "-o".into(),
        format!("ControlPath={}", path.display()),
    ];
    planned.extend_from_slice(&argv[1..]);
    Ok(planned)
}

/// Store only the generated identity, never resolved addresses or credentials.
pub fn identity(argv: &[String]) -> Option<String> {
    let parent = runtime().join("ruwac-ssh");
    argv.windows(2).find_map(|pair| {
        if pair[0] != "-o" {
            return None;
        }
        let path = Path::new(pair[1].strip_prefix("ControlPath=")?);
        if path.parent()? != parent {
            return None;
        }
        let token = path.file_name()?.to_str()?;
        valid(token).then(|| token.into())
    })
}

pub(super) fn quote(s: &str) -> String {
    format!("'{}'", s.replace('\'', "'\\''"))
}

/// The only permitted network operation is opening a channel on this socket.
/// Missing/closed masters fail through /bin/false; current user/system SSH
/// config is ignored, including aliases, ProxyJump and remote commands.
pub fn client(token: &str, pid: u32) -> io::Result<Vec<String>> {
    let path = path(token)?;
    let metadata = fs::symlink_metadata(&path)?;
    if !metadata.file_type().is_socket() || metadata.uid() != unsafe { libc::geteuid() } {
        return Err(io::Error::other("Original SSH transport is unavailable"));
    }
    verify_peer(&path, pid)?;
    Ok([
        "ssh",
        "-F",
        "/dev/null",
        "-S",
        path.to_str()
            .ok_or_else(|| io::Error::other("Invalid SSH socket path"))?,
        "-o",
        "ControlMaster=no",
        "-o",
        "ProxyCommand=/bin/false",
        "-o",
        "BatchMode=yes",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ClearAllForwardings=yes",
        "-T",
        "--",
        "ruwac-bound-transport",
    ]
    .into_iter()
    .map(String::from)
    .collect())
}

/// Nonblocking local connect avoids an unbounded wait on a full accept queue.
/// The kernel identifies the SSH process owning the listener, independently of
/// the pathname. Inspecting the peer never sends an SSH command or image data.
fn verify_peer(path: &Path, expected_pid: u32) -> io::Result<()> {
    if expected_pid == 0 {
        return Err(io::Error::other("Original SSH process is unavailable"));
    }
    let raw = unsafe {
        libc::socket(
            libc::AF_UNIX,
            libc::SOCK_STREAM | libc::SOCK_CLOEXEC | libc::SOCK_NONBLOCK,
            0,
        )
    };
    if raw < 0 {
        return Err(io::Error::last_os_error());
    }
    let fd = unsafe { OwnedFd::from_raw_fd(raw) };
    let mut address: libc::sockaddr_un = unsafe { std::mem::zeroed() };
    address.sun_family = libc::AF_UNIX as libc::sa_family_t;
    let bytes = path.as_os_str().as_encoded_bytes();
    if bytes.len() >= address.sun_path.len() {
        return Err(io::Error::other("SSH transport path is too long"));
    }
    for (dst, src) in address.sun_path.iter_mut().zip(bytes) {
        *dst = *src as libc::c_char;
    }
    let length =
        (std::mem::offset_of!(libc::sockaddr_un, sun_path) + bytes.len() + 1) as libc::socklen_t;
    if unsafe {
        libc::connect(
            fd.as_raw_fd(),
            (&address as *const libc::sockaddr_un).cast(),
            length,
        )
    } != 0
    {
        return Err(io::Error::last_os_error());
    }
    let mut peer: libc::ucred = unsafe { std::mem::zeroed() };
    let mut length = std::mem::size_of::<libc::ucred>() as libc::socklen_t;
    if unsafe {
        libc::getsockopt(
            fd.as_raw_fd(),
            libc::SOL_SOCKET,
            libc::SO_PEERCRED,
            (&mut peer as *mut libc::ucred).cast(),
            &mut length,
        )
    } != 0
    {
        return Err(io::Error::last_os_error());
    }
    if length as usize != std::mem::size_of::<libc::ucred>()
        || peer.uid != unsafe { libc::geteuid() }
        || u32::try_from(peer.pid).ok() != Some(expected_pid)
    {
        return Err(io::Error::other("Original SSH transport process changed"));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_generated_transport_identities_are_accepted() {
        assert!(valid(&ruwac_protocol::id("transport")));
        for token in ["", "../socket", "/tmp/socket", "transport_x", "pane_123"] {
            assert!(!valid(token));
        }
    }
    #[test]
    fn external_control_paths_are_not_catalog_identities() {
        assert_eq!(
            identity(&["ssh".into(), "-o".into(), "ControlPath=/tmp/socket".into()]),
            None
        );
    }
}

/// A forwarding request is scoped to the exact existing master. No alias or
/// config lookup and no new network connection is permitted, even on failure.
#[derive(Clone, Copy)]
enum ForwardKind {
    LocalTcp,
    RemoteAudio,
}

struct ForwardLease {
    token: String,
    pid: u32,
    kind: ForwardKind,
    specification: String,
    // Preserve exclusive ownership until Drop cancels this exact forward.
    _audio_reservation: Option<fs::File>,
    remote_audio: Option<std::process::Child>,
}
fn forwarding_argv(
    token: &str,
    pid: u32,
    operation: &str,
    kind: ForwardKind,
    specification: &str,
) -> io::Result<Vec<String>> {
    // Independently verifies the private socket's actual kernel peer PID.
    let _ = client(token, pid)?;
    Ok(vec![
        "ssh".into(),
        "-F".into(),
        "/dev/null".into(),
        "-S".into(),
        path(token)?.to_string_lossy().into(),
        "-o".into(),
        "ControlMaster=no".into(),
        "-o".into(),
        "ProxyCommand=/bin/false".into(),
        "-o".into(),
        "BatchMode=yes".into(),
        "-o".into(),
        "ForwardAgent=no".into(),
        "-o".into(),
        "ExitOnForwardFailure=yes".into(),
        "-O".into(),
        operation.into(),
        match kind {
            ForwardKind::LocalTcp => "-L",
            ForwardKind::RemoteAudio => "-R",
        }
        .into(),
        specification.into(),
        "--".into(),
        "ruwac-bound-transport".into(),
    ])
}
fn ssh_forward_command(argv: &[String]) -> io::Result<std::process::Command> {
    let (binary, arguments) = argv
        .split_first()
        .filter(|(binary, _)| binary.as_str() == "ssh")
        .ok_or_else(|| io::Error::other("Expected an OpenSSH forwarding command"))?;
    let mut command = std::process::Command::new(binary);
    command.args(arguments).stderr(std::process::Stdio::null());
    Ok(command)
}

fn bounded_forward(argv: Vec<String>) -> io::Result<()> {
    use std::{
        process::Stdio,
        time::{Duration, Instant},
    };
    let mut child = ssh_forward_command(&argv)?
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .spawn()?;
    let deadline = Instant::now() + Duration::from_secs(3);
    loop {
        if let Some(status) = child.try_wait()? {
            return if status.success() {
                Ok(())
            } else {
                Err(io::Error::other("Original SSH master refused the forward"))
            };
        }
        if Instant::now() >= deadline {
            let _ = child.kill();
            let _ = child.wait();
            return Err(io::Error::other("SSH forwarding request timed out"));
        }
        std::thread::sleep(Duration::from_millis(10));
    }
}
impl ForwardLease {
    fn open_at(
        token: &str,
        pid: u32,
        host: &str,
        remote_port: u16,
        local_host: std::net::Ipv4Addr,
    ) -> io::Result<(Self, u16)> {
        if !permitted_forward_address(local_host) {
            return Err(io::Error::other("Private loopback address required"));
        }
        if !matches!(host, "127.0.0.1" | "::1") || remote_port == 0 {
            return Err(io::Error::other(
                "Only an explicit remote loopback TCP port is permitted",
            ));
        }
        let remote_host = if host == "::1" { "[::1]" } else { host };
        for _ in 0..3 {
            let listener = std::net::TcpListener::bind((local_host, 0))?;
            let local_port = listener.local_addr()?.port();
            drop(listener);
            let specification = format!("{local_host}:{local_port}:{remote_host}:{remote_port}");
            let kind = ForwardKind::LocalTcp;
            let argv = forwarding_argv(token, pid, "forward", kind, &specification)?;
            let forward = Self {
                token: token.into(),
                pid,
                kind,
                specification,
                _audio_reservation: None,
                remote_audio: None,
            };
            if bounded_forward(argv).is_ok() {
                return Ok((forward, local_port));
            }
            drop(forward);
        }
        Err(io::Error::other(
            "Could not reserve a private loopback forward on the original SSH transport",
        ))
    }
    fn open_audio(token: &str, pid: u32, voice_id: &str, consent: &fs::File) -> io::Result<Self> {
        use std::{io::Write, process::Stdio};

        check_consent(consent)?;
        let (local, reservation) = reserve_audio_socket(voice_id)?;
        let generation = ruwac_protocol::id("audio");
        let specification = format!(
            "/tmp/ruwac-{voice_id}/pulse-{generation}:{}",
            local.display()
        );
        let kind = ForwardKind::RemoteAudio;

        let mut command = client(token, pid)?;
        let script = quote(include_str!("../../../scripts/remote-agent.py"));
        command.push(format!(
            "python3 -I -c {script} --hold-voice {voice_id} {generation}"
        ));
        let helper = ssh_forward_command(&command)?
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()?;
        let mut lease = Self {
            token: token.into(),
            pid,
            kind,
            specification,
            _audio_reservation: Some(reservation),
            remote_audio: Some(helper),
        };
        let helper = lease
            .remote_audio
            .as_mut()
            .expect("newly created audio channel");
        let output = helper.stdout.as_mut().expect("piped audio channel output");
        if pipe_line(output, 5, Some(consent))? != b"READY" {
            return Err(io::Error::other("Remote audio endpoint refused"));
        }
        let argv = forwarding_argv(token, pid, "forward", kind, &lease.specification)?;
        check_consent(consent)?;
        bounded_forward(argv)?;
        check_consent(consent)?;
        let stdin = helper.stdin.as_mut().expect("piped audio channel input");
        stdin.write_all(b"activate\n")?;
        if pipe_line(output, 5, Some(consent))? != b"ACTIVE" {
            return Err(io::Error::other("Remote audio endpoint did not activate"));
        }
        check_consent(consent)?;
        Ok(lease)
    }

    fn wait_for_audio_stop(&self, parent: &fs::File) -> io::Result<()> {
        let stdout = self
            .remote_audio
            .as_ref()
            .and_then(|child| child.stdout.as_ref())
            .ok_or_else(|| io::Error::other("Missing remote audio control channel"))?;
        let mut watchers = [polled(parent.as_raw_fd()), polled(stdout.as_raw_fd())];
        loop {
            let ready = unsafe { libc::poll(watchers.as_mut_ptr(), watchers.len() as _, -1) };
            if ready > 0 {
                return Ok(());
            }
            if ready < 0 {
                let error = io::Error::last_os_error();
                if error.kind() != io::ErrorKind::Interrupted {
                    return Err(error);
                }
            }
        }
    }
}
impl Drop for ForwardLease {
    fn drop(&mut self) {
        let (token, pid, specification) =
            (self.token.clone(), self.pid, self.specification.clone());
        // A dead master has already removed its forwards; never replace it.
        if let Ok(argv) = forwarding_argv(&token, pid, "cancel", self.kind, &specification) {
            let _ = bounded_forward(argv);
        }
        if let Some(mut helper) = self.remote_audio.take() {
            helper.stdin.take();
            let deadline = std::time::Instant::now() + std::time::Duration::from_secs(2);
            while matches!(helper.try_wait(), Ok(None)) && std::time::Instant::now() < deadline {
                std::thread::sleep(std::time::Duration::from_millis(10));
            }
            if matches!(helper.try_wait(), Ok(None)) {
                let _ = helper.kill();
            }
            let _ = helper.wait();
        }
    }
}

/// A small helper owns the mux forward and watches a parent-only pipe. Even
/// abrupt GUI termination closes that pipe and cancels the exact forward;
/// cancelling a preview never terminates its persistent SSH master/PTY.
pub struct LocalForward {
    pub local_host: std::net::Ipv4Addr,
    token: String,
    pid: u32,
    pub local_port: u16,
    worker: std::cell::RefCell<Option<std::process::Child>>,
    specification: String,
}
fn polled(fd: std::os::fd::RawFd) -> libc::pollfd {
    libc::pollfd {
        fd,
        events: libc::POLLIN,
        revents: 0,
    }
}

fn consent_revoked() -> io::Error {
    io::Error::other("Audio sharing consent was revoked")
}

fn check_consent(consent: &fs::File) -> io::Result<()> {
    let mut watch = polled(consent.as_raw_fd());
    loop {
        match unsafe { libc::poll(&mut watch, 1, 0) } {
            0 => return Ok(()),
            1 => return Err(consent_revoked()),
            _ => {
                let error = io::Error::last_os_error();
                if error.kind() != io::ErrorKind::Interrupted {
                    return Err(error);
                }
            }
        }
    }
}

fn pipe_line<R: std::io::Read + AsRawFd>(
    reader: &mut R,
    seconds: u64,
    consent: Option<&fs::File>,
) -> io::Result<Vec<u8>> {
    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(seconds);
    let mut bytes = Vec::new();
    loop {
        let remaining = deadline.saturating_duration_since(std::time::Instant::now());
        if remaining.is_zero() || bytes.len() >= 4096 {
            return Err(io::Error::other("Forwarding helper response limit"));
        }
        let mut watches = [
            polled(reader.as_raw_fd()),
            polled(consent.map_or(-1, AsRawFd::as_raw_fd)),
        ];
        let ready = unsafe {
            libc::poll(
                watches.as_mut_ptr(),
                watches.len() as _,
                remaining.as_millis().min(i32::MAX as u128) as i32,
            )
        };
        if ready < 0 {
            let e = io::Error::last_os_error();
            if e.kind() == io::ErrorKind::Interrupted {
                continue;
            }
            return Err(e);
        }
        if ready == 0 {
            return Err(io::Error::other("Forwarding helper timed out"));
        }
        // Consent wins when readiness and cancellation arrive together.
        if watches[1].revents != 0 {
            return Err(consent_revoked());
        }
        let mut byte = [0u8];
        if reader.read(&mut byte)? == 0 {
            return Err(io::Error::other("Forwarding helper stopped"));
        }
        if byte[0] == b'\n' {
            return Ok(bytes);
        }
        bytes.push(byte[0]);
    }
}
fn reap_forward_worker(mut worker: std::process::Child) {
    worker.stdin.take();
    std::thread::spawn(move || {
        let _ = worker.wait();
    });
}
// GLib's TLS resumption cache is process-global and keyed by hostname, not
// port. Give each HTTPS preview a fresh numeric loopback identity, so a
// certificate accepted in one view cannot authorize another view or SSH host.
fn permitted_forward_address(ip: std::net::Ipv4Addr) -> bool {
    ip == std::net::Ipv4Addr::LOCALHOST
        || (ip.octets()[0] == 127 && (64..128).contains(&ip.octets()[1]))
}
fn valid_voice_id(voice_id: &str) -> bool {
    ruwac_protocol::valid_id(voice_id, "voice")
}

fn reserve_audio_socket(voice_id: &str) -> io::Result<(PathBuf, fs::File)> {
    if !valid_voice_id(voice_id) {
        return Err(io::Error::other("Invalid voice endpoint identity"));
    }
    let root = runtime();
    private_dir(&root)?;
    let folder = root.join("ruwac-voice");
    private_dir(&folder)?;
    let endpoint = folder.join(voice_id);
    private_dir(&endpoint)?;
    let socket = endpoint.join("pulse");
    let metadata = fs::symlink_metadata(&socket)?;
    if !metadata.file_type().is_socket() || metadata.uid() != unsafe { libc::geteuid() } {
        return Err(io::Error::other("Private audio socket is unavailable"));
    }
    // Resolve a directory and verify that the opened inode is still the
    // directly named, owner-only endpoint before taking its read-only lock.
    let reservation = fs::File::open(endpoint.join("."))?;
    let opened = reservation.metadata()?;
    let named = fs::symlink_metadata(&endpoint)?;
    if !named.is_dir()
        || named.uid() != unsafe { libc::geteuid() }
        || named.mode() & 0o777 != 0o700
        || (opened.dev(), opened.ino()) != (named.dev(), named.ino())
    {
        return Err(io::Error::other("Audio endpoint directory changed"));
    }
    if unsafe { libc::flock(reservation.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) } != 0 {
        return Err(io::Error::other(
            "Audio endpoint reservation is unavailable",
        ));
    }
    Ok((socket, reservation))
}

fn audio_request(q: &serde_json::Value) -> io::Result<&str> {
    if q.as_object().is_none_or(|fields| {
        fields.len() != 3 || !fields.contains_key("token") || !fields.contains_key("pid")
    }) {
        return Err(io::Error::other("Invalid audio forwarding request"));
    }
    q["voice_id"]
        .as_str()
        .filter(|value| valid_voice_id(value))
        .ok_or_else(|| io::Error::other("Invalid voice endpoint identity"))
}

fn request_local_address(q: &serde_json::Value) -> io::Result<std::net::Ipv4Addr> {
    if q.as_object().is_none_or(|q| {
        !matches!(q.len(), 4 | 5)
            || q.keys()
                .any(|k| !["token", "pid", "host", "port", "local_host"].contains(&k.as_str()))
    }) {
        return Err(io::Error::other("Invalid forwarding request"));
    }
    match q.get("local_host") {
        None => Ok(std::net::Ipv4Addr::LOCALHOST),
        Some(v) => v
            .as_str()
            .and_then(|s| s.parse().ok())
            .filter(|ip| permitted_forward_address(*ip))
            .ok_or_else(|| io::Error::other("Private loopback address required")),
    }
}
fn next_tls_address() -> io::Result<std::net::Ipv4Addr> {
    static NEXT: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(1);
    let value = NEXT
        .fetch_update(
            std::sync::atomic::Ordering::Relaxed,
            std::sync::atomic::Ordering::Relaxed,
            |n| (n < 0x3fffff).then_some(n + 1),
        )
        .map_err(|_| io::Error::other("HTTPS preview address limit reached; reopen the GUI"))?;
    Ok(std::net::Ipv4Addr::new(
        127,
        64 + (value >> 16) as u8,
        (value >> 8) as u8,
        value as u8,
    ))
}
impl LocalForward {
    /// Keep the existing plain-loopback API used by forwarding clients.
    pub fn open(token: &str, pid: u32, host: &str, port: u16) -> io::Result<Self> {
        Self::open_for_preview(token, pid, host, port, false)
    }
    pub fn open_for_preview(
        token: &str,
        pid: u32,
        host: &str,
        port: u16,
        isolated_tls: bool,
    ) -> io::Result<Self> {
        let local_host = if isolated_tls {
            next_tls_address()?
        } else {
            std::net::Ipv4Addr::LOCALHOST
        };
        use std::io::Write;
        let _ = client(token, pid)?;
        if !matches!(host, "127.0.0.1" | "::1") || port == 0 {
            return Err(io::Error::other("Explicit remote loopback port required"));
        }
        let mut worker = std::process::Command::new(std::env::current_exe()?)
            .env("RUWAC_WEB_FORWARD_WORKER", "1")
            .stdin(std::process::Stdio::piped())
            .stdout(std::process::Stdio::piped())
            .stderr(std::process::Stdio::null())
            .spawn()?;
        let response = (|| -> io::Result<u16> {
            let packet = serde_json::json!({"token":token,"pid":pid,"host":host,"port":port,"local_host":local_host.to_string()})
                .to_string()
                + "\n";
            worker
                .stdin
                .as_mut()
                .ok_or_else(|| io::Error::other("Forwarding pipe unavailable"))?
                .write_all(packet.as_bytes())?;
            let stdout = worker
                .stdout
                .as_mut()
                .ok_or_else(|| io::Error::other("Forwarding result unavailable"))?;
            let bytes = pipe_line(stdout, 30, None)?;
            let response: serde_json::Value = serde_json::from_slice(&bytes)?;
            if response["ok"] != true {
                return Err(io::Error::other("Original SSH master refused forwarding"));
            }
            if response["local_host"].as_str() != Some(local_host.to_string().as_str()) {
                return Err(io::Error::other("Forwarding address mismatch"));
            }
            response["port"]
                .as_u64()
                .and_then(|p| u16::try_from(p).ok())
                .filter(|p| *p > 0)
                .ok_or_else(|| io::Error::other("Invalid forwarding port"))
        })();
        match response {
            Ok(local_port) => Ok(Self {
                local_host,
                token: token.into(),
                pid,
                local_port,
                worker: std::cell::RefCell::new(Some(worker)),
                specification: format!(
                    "{local_host}:{local_port}:{}:{port}",
                    if host == "::1" { "[::1]" } else { host }
                ),
            }),
            Err(e) => {
                reap_forward_worker(worker);
                Err(e)
            }
        }
    }
    pub fn valid(&self) -> bool {
        client(&self.token, self.pid).is_ok()
            && self
                .worker
                .borrow_mut()
                .as_mut()
                .is_some_and(|w| matches!(w.try_wait(), Ok(None)))
    }
}
impl Drop for LocalForward {
    fn drop(&mut self) {
        if let Some(mut worker) = self.worker.get_mut().take() {
            let stopped = !matches!(worker.try_wait(), Ok(None));
            reap_forward_worker(worker);
            if stopped {
                let (token, pid, specification) =
                    (self.token.clone(), self.pid, self.specification.clone());
                std::thread::spawn(move || {
                    if let Ok(argv) = forwarding_argv(
                        &token,
                        pid,
                        "cancel",
                        ForwardKind::LocalTcp,
                        &specification,
                    ) {
                        let _ = bounded_forward(argv);
                    }
                });
            }
        }
    }
}
/// Runs before GTK/askpass startup, only in the explicitly spawned helper.
pub fn run_forward_worker_if_requested() -> Option<i32> {
    if std::env::var_os("RUWAC_WEB_FORWARD_WORKER").as_deref() != Some(std::ffi::OsStr::new("1")) {
        return None;
    }
    let result = (|| -> io::Result<()> {
        use std::io::{Read, Write};
        // Poll the same unbuffered descriptor we read. StdinLock can read ahead,
        // leaving bytes in its buffer while poll waits on an empty pipe.
        let fd = unsafe { libc::fcntl(libc::STDIN_FILENO, libc::F_DUPFD_CLOEXEC, 3) };
        if fd < 0 {
            return Err(io::Error::last_os_error());
        }
        let mut input = unsafe { fs::File::from_raw_fd(fd) };
        let packet = pipe_line(&mut input, 3, None)?;
        let q: serde_json::Value = serde_json::from_slice(&packet)?;
        let token = q["token"]
            .as_str()
            .ok_or_else(|| io::Error::other("Transport identity required"))?;
        let pid = q["pid"]
            .as_u64()
            .and_then(|p| u32::try_from(p).ok())
            .ok_or_else(|| io::Error::other("SSH process required"))?;
        let (lease, response) = if q.get("voice_id").is_some() {
            let lease = ForwardLease::open_audio(token, pid, audio_request(&q)?, &input)?;
            (lease, serde_json::json!({"ok": true}))
        } else {
            let local_host = request_local_address(&q)?;
            let host = q["host"]
                .as_str()
                .ok_or_else(|| io::Error::other("Loopback host required"))?;
            let port = q["port"]
                .as_u64()
                .and_then(|p| u16::try_from(p).ok())
                .ok_or_else(|| io::Error::other("Remote port required"))?;
            let (lease, port) = ForwardLease::open_at(token, pid, host, port, local_host)?;
            (
                lease,
                serde_json::json!({"ok": true, "port": port, "local_host": local_host.to_string()}),
            )
        };
        let response = response.to_string() + "\n";
        io::stdout().write_all(response.as_bytes())?;
        io::stdout().flush()?;
        if matches!(lease.kind, ForwardKind::RemoteAudio) {
            lease.wait_for_audio_stop(&input)?;
        } else {
            let mut cancel = [0];
            let _ = input.read(&mut cancel);
        }
        drop(lease);
        Ok(())
    })();
    Some(if result.is_ok() { 0 } else { 1 })
}

#[cfg(test)]
mod tls_address_tests {
    use super::*;
    #[test]
    fn revoked_consent_takes_priority_over_endpoint_ready() {
        use std::{io::Write, os::fd::OwnedFd, os::unix::net::UnixStream};

        let (consent_reader, consent_writer) = UnixStream::pair().unwrap();
        let consent = fs::File::from(OwnedFd::from(consent_reader));
        let (mut output, mut peer) = UnixStream::pair().unwrap();
        check_consent(&consent).unwrap();
        peer.write_all(b"READY\n").unwrap();
        drop(consent_writer);
        assert!(check_consent(&consent).is_err());
        assert_eq!(
            pipe_line(&mut output, 1, Some(&consent))
                .unwrap_err()
                .to_string(),
            consent_revoked().to_string(),
        );
        assert_eq!(pipe_line(&mut output, 1, None).unwrap(), b"READY");
    }

    #[test]
    fn legacy_forward_request_stays_local_and_new_requests_cannot_widen_binding() {
        let mut q =
            serde_json::json!({"token":"generated", "pid":1,"host":"127.0.0.1","port":8080});
        assert_eq!(
            request_local_address(&q).unwrap(),
            std::net::Ipv4Addr::LOCALHOST
        );
        q["local_host"] = "127.64.0.1".into();
        assert_eq!(request_local_address(&q).unwrap().to_string(), "127.64.0.1");
        for invalid in ["0.0.0.0", "192.0.2.2", "::1", "localhost", "127.64.0.1:22"] {
            q["local_host"] = invalid.into();
            assert!(request_local_address(&q).is_err());
        }
        q.as_object_mut().unwrap().remove("local_host");
        q["unexpected"] = true.into();
        assert!(request_local_address(&q).is_err());
    }
    #[test]
    fn audio_request_only_accepts_a_generated_voice_identity() {
        let voice = ruwac_protocol::id("voice");
        let mut request = serde_json::json!({"token":"generated", "pid":1, "voice_id":voice});
        assert_eq!(audio_request(&request).unwrap(), voice);
        for endpoint in ["/tmp/pulse", "voice_../pulse", "127.0.0.1:99"] {
            request["voice_id"] = endpoint.into();
            assert!(audio_request(&request).is_err());
        }
        request["voice_id"] = voice.into();
        request["remote_path"] = "/tmp/pulse".into();
        assert!(audio_request(&request).is_err());
    }

    #[test]
    fn tls_preview_addresses_are_distinct_and_always_loopback() {
        let a = next_tls_address().unwrap();
        let b = next_tls_address().unwrap();
        assert_ne!(a, b);
        assert!(a.is_loopback() && b.is_loopback());
        assert!(permitted_forward_address(a) && permitted_forward_address(b));
        assert!(!permitted_forward_address("0.0.0.0".parse().unwrap()));
        assert!(!permitted_forward_address("192.0.2.2".parse().unwrap()));
        assert!(!permitted_forward_address("127.128.0.1".parse().unwrap()));
        assert!(permitted_forward_address("127.0.0.1".parse().unwrap()));
    }
}
