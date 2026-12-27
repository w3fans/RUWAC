//! Private canonical checkpoints. Restored panes own no process or input channel.
use super::*;
use ruwac_protocol::valid_id;
use ruwac_term::Archive;
use serde::{Deserialize, Serialize};
use std::{
    collections::HashMap,
    fs::{self, File, OpenOptions},
    io::{self, Read, Write},
    os::unix::{
        fs::{MetadataExt, OpenOptionsExt},
        io::AsRawFd,
    },
    path::{Path, PathBuf},
    sync::{Arc, Mutex, Weak},
    time::{Duration, Instant},
};
const MAX_FILE: u64 = 128 * 1024 * 1024;
/// Smaller checkpoints are always rewritten whole.
const MIN_BASE: u64 = 256 * 1024;
/// An outstanding companion file is folded into the checkpoint after this long.
const FULL_INTERVAL: Duration = Duration::from_secs(300);
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Checkpoint {
    schema: u8,
    revision: u64,
    sessions: Vec<Session>,
    windows: Vec<Window>,
    panes: Vec<SavedPane>,
}
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct SavedPane {
    id: String,
    window: String,
    #[serde(with = "shared_terminal")]
    terminal: Arc<Archive>,
    exit_code: Option<u32>,
}

/// Changes since the last whole checkpoint, stored beside it by automatic saves.
/// It names the exact checkpoint it extends. If that file was replaced, for
/// example by an older engine, the companion no longer applies and is ignored.
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Recent {
    format: u8,
    base_revision: u64,
    base_bytes: u64,
    schema: u8,
    revision: u64,
    sessions: Vec<Session>,
    windows: Vec<Window>,
    panes: Vec<RecentPane>,
}
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct RecentPane {
    id: String,
    window: String,
    /// Absent when the terminal is unchanged since the base checkpoint.
    terminal: Option<Archive>,
    exit_code: Option<u32>,
}
#[derive(Serialize)]
struct RecentRef<'a> {
    format: u8,
    base_revision: u64,
    base_bytes: u64,
    schema: u8,
    revision: u64,
    sessions: &'a [Session],
    windows: &'a [Window],
    panes: Vec<RecentPaneRef<'a>>,
}
#[derive(Serialize)]
struct RecentPaneRef<'a> {
    id: &'a str,
    window: &'a str,
    terminal: Option<&'a Archive>,
    exit_code: Option<u32>,
}

/// The whole checkpoint this process last wrote. Weak references identify
/// unchanged snapshots without keeping old terminal contents in memory.
struct Base {
    revision: u64,
    bytes: u64,
    at: Instant,
    extended: bool,
    panes: HashMap<String, (Weak<Archive>, usize)>,
}
fn text_bytes(archive: &Archive) -> usize {
    let primary = archive.primary.iter().flat_map(|p| &p.history);
    archive
        .history
        .iter()
        .chain(primary)
        .map(|r| r.0.len())
        .sum()
}
impl Base {
    fn unchanged(&self, pane: &SavedPane) -> bool {
        self.panes
            .get(&pane.id)
            .is_some_and(|(saved, _)| std::ptr::eq(saved.as_ptr(), Arc::as_ptr(&pane.terminal)))
    }
    /// Removed panes and cleared history must leave the disk with the next
    /// save, so they need a whole checkpoint. So does a change to every pane.
    fn extends_to(&self, checkpoint: &Checkpoint) -> bool {
        self.bytes >= MIN_BASE
            && self.at.elapsed() < FULL_INTERVAL
            && checkpoint.panes.iter().any(|p| self.unchanged(p))
            && self.panes.iter().all(|(id, (_, bytes))| {
                checkpoint
                    .panes
                    .iter()
                    .find(|p| p.id == *id)
                    .is_some_and(|p| self.unchanged(p) || text_bytes(&p.terminal) >= bytes / 2)
            })
    }
}

// Sharing is only an in-memory checkpoint implementation detail. Keep the
// existing canonical JSON/schema and its ordinary Archive deserializer.
mod shared_terminal {
    use super::*;
    pub fn serialize<S: serde::Serializer>(
        terminal: &Arc<Archive>,
        serializer: S,
    ) -> std::result::Result<S::Ok, S::Error> {
        terminal.as_ref().serialize(serializer)
    }
    pub fn deserialize<'de, D: serde::Deserializer<'de>>(
        deserializer: D,
    ) -> std::result::Result<Arc<Archive>, D::Error> {
        Archive::deserialize(deserializer).map(Arc::new)
    }
}

impl Pane {
    fn checkpoint_archive(&mut self) -> Arc<Archive> {
        // Feed (including mode resets) and resize advance this canonical epoch.
        // Selection replies change neither cells nor archived terminal modes.
        // At most one current snapshot is retained per pane; an in-flight writer
        // holds immutable references. Removing the pane releases its cache.
        let epoch = self.term.history_epoch;
        if self
            .checkpoint
            .as_ref()
            .is_none_or(|(saved, _)| *saved != epoch)
        {
            let previous = self
                .checkpoint
                .as_ref()
                .map(|(_, archive)| archive.as_ref());
            self.checkpoint = Some((
                epoch,
                Arc::new(self.term.checkpoint_archive_reusing(previous)),
            ));
        }
        Arc::clone(&self.checkpoint.as_ref().unwrap().1)
    }
}

pub struct Store {
    path: PathBuf,
    _lock: File,
    // Last written revision and its outcome. An unchanged revision reports the
    // same outcome again without rewriting the file.
    written: Mutex<Written>,
}
#[derive(Default)]
struct Written {
    last: Option<(u64, std::result::Result<(), String>)>,
    base: Option<Base>,
}
fn private_file(file: &File) -> io::Result<()> {
    let m = file.metadata()?;
    if !m.is_file()
        || m.uid() != unsafe { libc::geteuid() }
        || m.mode() & 0o777 != 0o600
        || m.nlink() != 1
    {
        return Err(io::Error::other(
            "checkpoint file must be owned, regular, singly linked and 0600",
        ));
    }
    Ok(())
}
impl Store {
    pub(super) fn restart_path(&self) -> io::Result<PathBuf> {
        std::path::absolute(&self.path)
    }

    /// Parent must already be a private directory. A separate lock prevents two
    /// different sockets from sharing an explicit checkpoint simultaneously.
    pub fn open(path: &Path) -> io::Result<Self> {
        let parent = path
            .parent()
            .filter(|p| !p.as_os_str().is_empty())
            .ok_or_else(|| io::Error::other("checkpoint needs private parent"))?;
        let m = fs::symlink_metadata(parent)?;
        if !m.is_dir() || m.uid() != unsafe { libc::geteuid() } || m.mode() & 0o777 != 0o700 {
            return Err(io::Error::other(
                "checkpoint parent must be owned, nonsymlink and 0700",
            ));
        }
        let lock = OpenOptions::new()
            .create(true)
            .truncate(false)
            .read(true)
            .write(true)
            .mode(0o600)
            .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC | libc::O_NONBLOCK)
            .open(path.with_extension("checkpoint.lock"))?;
        private_file(&lock)?;
        if unsafe { libc::flock(lock.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) } != 0 {
            return Err(io::Error::other(
                "checkpoint already owned by another daemon",
            ));
        }
        let store = Self {
            path: path.into(),
            _lock: lock,
            written: Mutex::default(),
        };
        // Even an empty or corrupt existing file is preserved and rejected.
        store.read_file(&store.path)?;
        store.read_file(&store.recent_path())?;
        Ok(store)
    }
    fn recent_path(&self) -> PathBuf {
        self.path.with_extension("recent.json")
    }
    fn read_file(&self, path: &Path) -> io::Result<Option<File>> {
        match OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC)
            .open(path)
        {
            Ok(f) => {
                private_file(&f)?;
                Ok(Some(f))
            }
            Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(None),
            Err(e) => Err(e),
        }
    }
    fn read<T: serde::de::DeserializeOwned>(&self, path: &Path) -> io::Result<Option<(T, u64)>> {
        let Some(file) = self.read_file(path)? else {
            return Ok(None);
        };
        if file.metadata()?.len() > MAX_FILE {
            return Err(io::Error::other("checkpoint exceeds 128 MiB"));
        }
        let mut bytes = Vec::new();
        file.take(MAX_FILE + 1).read_to_end(&mut bytes)?;
        if bytes.len() as u64 > MAX_FILE {
            return Err(io::Error::other("checkpoint exceeds 128 MiB"));
        }
        let value = serde_json::from_slice(&bytes)
            .map_err(|_| io::Error::other("checkpoint JSON/schema rejected; original preserved"))?;
        Ok(Some((value, bytes.len() as u64)))
    }
    fn load(&self) -> io::Result<Option<Checkpoint>> {
        let Some((base, base_bytes)) = self.read::<Checkpoint>(&self.path)? else {
            return Ok(None);
        };
        match self.read::<Recent>(&self.recent_path())? {
            Some((recent, _))
                if recent.base_revision == base.revision && recent.base_bytes == base_bytes =>
            {
                extend(base, recent).map(Some)
            }
            _ => Ok(Some(base)),
        }
    }
    /// Unchanged state still needs one whole save after a companion was written.
    fn needs_full_save(&self) -> bool {
        self.written.try_lock().is_ok_and(|written| {
            let base = written.base.as_ref();
            base.is_some_and(|b| b.extended && b.at.elapsed() >= FULL_INTERVAL)
        })
    }
    /// Invalid terminal data must neither reach the file nor stop the other
    /// terminals from being saved. Such a pane keeps its last saved history, or
    /// an empty terminal if it has none. The inner error reports it, so callers
    /// that need complete history, such as a normal stop, still refuse.
    fn retain_valid_panes(
        &self,
        checkpoint: &mut Checkpoint,
    ) -> std::result::Result<std::result::Result<(), String>, String> {
        let mut outcome = Ok(());
        let mut saved = None;
        for pane in &mut checkpoint.panes {
            let Err(error) = pane.terminal.validate() else {
                continue;
            };
            let error = format!("checkpoint validation failed for {}: {error}", pane.id);
            let (rows, cols) = (pane.terminal.rows, pane.terminal.cols);
            if !ruwac_protocol::TerminalLimits::CURRENT.valid(rows, cols) {
                return Err(error);
            }
            let previous = saved
                .get_or_insert_with(|| {
                    let checkpoint = self.load().ok().flatten();
                    checkpoint.map(|c| c.panes).unwrap_or_default()
                })
                .iter()
                .find(|p| p.id == pane.id && p.terminal.validate().is_ok());
            pane.terminal = match previous {
                Some(previous) => Arc::clone(&previous.terminal),
                None => Arc::new(Terminal::new(rows, cols).checkpoint_archive()),
            };
            pane.terminal.validate().map_err(|_| error.clone())?;
            if outcome.is_ok() {
                outcome = Err(format!("{error}; other terminals were saved"));
            }
        }
        Ok(outcome)
    }
    /// Automatic saves may write only the changes since the last whole
    /// checkpoint. Explicit saves and stops always write the whole file.
    fn save(&self, mut checkpoint: Checkpoint, kind: Save) -> std::result::Result<(), String> {
        let mut written = self
            .written
            .lock()
            .map_err(|_| "checkpoint writer failed")?;
        let extended = written.base.as_ref().is_some_and(|b| b.extended);
        let expired = extended
            && written
                .base
                .as_ref()
                .is_some_and(|b| b.at.elapsed() >= FULL_INTERVAL);
        if let Some((revision, outcome)) = &written.last
            && (*revision > checkpoint.revision
                || (*revision == checkpoint.revision
                    && match kind {
                        Save::Automatic => !expired,
                        Save::Explicit => !extended,
                        Save::Forced => false,
                    }))
        {
            return outcome.clone();
        }
        let outcome = self.retain_valid_panes(&mut checkpoint)?;
        let failed = |e: io::Error| format!("checkpoint write failed: {e}");
        if kind == Save::Automatic
            && let Some(base) = &mut written.base
            && base.extends_to(&checkpoint)
        {
            let recent = RecentRef {
                format: 1,
                base_revision: base.revision,
                base_bytes: base.bytes,
                schema: checkpoint.schema,
                revision: checkpoint.revision,
                sessions: &checkpoint.sessions,
                windows: &checkpoint.windows,
                panes: checkpoint
                    .panes
                    .iter()
                    .map(|p| RecentPaneRef {
                        id: &p.id,
                        window: &p.window,
                        terminal: (!base.unchanged(p)).then_some(p.terminal.as_ref()),
                        exit_code: p.exit_code,
                    })
                    .collect(),
            };
            // The changes only make sense beside the checkpoint they extend.
            let bytes = self.read_file(&self.path).map_err(failed)?;
            if bytes
                .and_then(|f| f.metadata().ok())
                .is_some_and(|m| m.len() == base.bytes)
            {
                self.write(&self.recent_path(), &recent).map_err(failed)?;
                base.extended = true;
                written.last = Some((checkpoint.revision, outcome.clone()));
                return outcome;
            }
        }
        // A failed or interrupted write leaves the previous pair readable. Once
        // the checkpoint is replaced, the old companion no longer matches it.
        let bytes = self.write(&self.path, &checkpoint).map_err(failed)?;
        written.base = Some(Base {
            revision: checkpoint.revision,
            bytes,
            at: Instant::now(),
            extended: false,
            panes: checkpoint
                .panes
                .iter()
                .map(|p| {
                    let saved = (Arc::downgrade(&p.terminal), text_bytes(&p.terminal));
                    (p.id.clone(), saved)
                })
                .collect(),
        });
        match fs::remove_file(self.recent_path()) {
            Err(e) if e.kind() != io::ErrorKind::NotFound => return Err(failed(e)),
            _ => {}
        }
        written.last = Some((checkpoint.revision, outcome.clone()));
        outcome
    }
    fn write<T: Serialize>(&self, path: &Path, value: &T) -> io::Result<u64> {
        let parent = path.parent().unwrap();
        let temp = parent.join(format!(".{}.tmp", id("checkpoint")));
        let result = (|| -> io::Result<u64> {
            // Refuse a replaced unsafe destination instead of following it.
            self.read_file(path)?;
            let file = OpenOptions::new()
                .create_new(true)
                .write(true)
                .mode(0o600)
                .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
                .open(&temp)?;
            let mut limited = std::io::BufWriter::with_capacity(
                64 * 1024,
                LimitedWriter {
                    file,
                    remaining: MAX_FILE,
                },
            );
            serde_json::to_writer(&mut limited, value)?;
            limited.flush()?;
            limited.get_ref().file.sync_all()?;
            self.read_file(path)?;
            fs::rename(&temp, path)?;
            File::open(parent)?.sync_all()?;
            Ok(MAX_FILE - limited.get_ref().remaining)
        })();
        if result.is_err() {
            let _ = fs::remove_file(&temp);
        }
        result
    }
}
#[derive(Clone, Copy, PartialEq, Eq)]
enum Save {
    Automatic,
    Explicit,
    Forced,
}
fn extend(base: Checkpoint, recent: Recent) -> io::Result<Checkpoint> {
    let rejected = || io::Error::other("recent checkpoint rejected; original preserved");
    if recent.format != 1 || recent.revision < base.revision {
        return Err(rejected());
    }
    let mut saved: HashMap<_, _> = base.panes.into_iter().map(|p| (p.id, p.terminal)).collect();
    let panes = recent
        .panes
        .into_iter()
        .map(|p| {
            let terminal = match p.terminal {
                Some(terminal) => Arc::new(terminal),
                None => saved.remove(&p.id).ok_or_else(rejected)?,
            };
            Ok(SavedPane {
                id: p.id,
                window: p.window,
                terminal,
                exit_code: p.exit_code,
            })
        })
        .collect::<io::Result<_>>()?;
    Ok(Checkpoint {
        schema: recent.schema,
        revision: recent.revision,
        sessions: recent.sessions,
        windows: recent.windows,
        panes,
    })
}
struct LimitedWriter {
    file: File,
    remaining: u64,
}
impl Write for LimitedWriter {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        if bytes.len() as u64 > self.remaining {
            return Err(io::Error::other("checkpoint exceeds 128 MiB"));
        }
        let n = self.file.write(bytes)?;
        self.remaining -= n as u64;
        Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        self.file.flush()
    }
}
impl State {
    fn saved(&mut self) -> Checkpoint {
        // Clipboard registers, requests, input, argv, client identities and
        // authentication are intentionally absent from this schema.
        let mut checkpoint = Checkpoint {
            schema: 5,
            revision: self.revision,
            sessions: self
                .sessions
                .values()
                .map(|s| Session {
                    id: s.id.clone(),
                    name: s.name.clone(),
                    windows: s.windows.clone(),
                    active: s.active.clone(),
                    rows: s.rows,
                    cols: s.cols,
                    size_policy: s.size_policy,
                    size_generation: 0,
                    size_owner: None,
                    buffer: String::new(),
                    previous: s.previous.clone(),
                })
                .collect(),
            windows: self
                .windows
                .values()
                .map(|w| Window {
                    id: w.id.clone(),
                    session: w.session.clone(),
                    name: w.name.clone(),
                    panes: w.panes.clone(),
                    active: w.active.clone(),
                    layout: w.layout.clone(),
                    zoom: w.zoom,
                })
                .collect(),
            panes: self
                .panes
                .values_mut()
                .map(|p| SavedPane {
                    id: p.id.clone(),
                    window: p.window.clone(),
                    terminal: p.checkpoint_archive(),
                    exit_code: p
                        .exit_code
                        .or_else(|| p.pty.as_ref().and_then(Pty::exit_code)),
                })
                .collect(),
        };
        let legacy = ruwac_protocol::TerminalLimits::LEGACY;
        if checkpoint
            .sessions
            .iter()
            .any(|s| !legacy.valid(s.rows, s.cols))
            || checkpoint.panes.iter().any(|p| {
                !legacy.valid(p.terminal.rows, p.terminal.cols)
                    || p.terminal
                        .primary
                        .as_ref()
                        .is_some_and(|g| !legacy.valid(g.rows, g.cols))
            })
        {
            checkpoint.schema = 6;
        }
        if checkpoint
            .sessions
            .iter()
            .any(|s| !s.size_policy.is_legacy())
        {
            checkpoint.schema = ruwac_protocol::TERMINAL_CHECKPOINT_SCHEMA_MAX;
        }
        checkpoint
    }
    pub(super) fn restore(&mut self) -> io::Result<()> {
        let Some(store) = &self.store else {
            return Ok(());
        };
        let Some(saved) = store.load()? else {
            return Ok(());
        };
        let invalid = || io::Error::other("checkpoint resource graph rejected; original preserved");
        if !(1..=ruwac_protocol::TERMINAL_CHECKPOINT_SCHEMA_MAX).contains(&saved.schema)
            || saved.sessions.len() > 64
            || saved.windows.len() > 128
            || saved.panes.len() > 128
        {
            return Err(invalid());
        }
        for s in saved.sessions {
            if saved.schema < 7 && !s.size_policy.is_legacy() {
                return Err(invalid());
            }
            if !valid_id(&s.id, "session")
                || checked_text(&s.name).is_err()
                || s.rows < 4
                || s.cols < 10
                || !ruwac_protocol::TerminalLimits::CURRENT.valid(s.rows, s.cols)
                || s.windows.is_empty()
                || s.windows.len() > 128
                || self.sessions.insert(s.id.clone(), s).is_some()
            {
                return Err(invalid());
            }
        }
        for w in saved.windows {
            if !valid_id(&w.id, "window")
                || checked_text(&w.name).is_err()
                || w.panes.is_empty()
                || w.panes.len() > 16
                || self.windows.insert(w.id.clone(), w).is_some()
            {
                return Err(invalid());
            }
        }
        for p in saved.panes {
            if !valid_id(&p.id, "pane") || self.panes.contains_key(&p.id) {
                return Err(invalid());
            }
            let archive = Arc::try_unwrap(p.terminal).unwrap_or_else(|a| a.as_ref().clone());
            let term = Terminal::restore(archive).map_err(|_| invalid())?;
            self.panes.insert(
                p.id.clone(),
                Pane {
                    id: p.id,
                    window: p.window,
                    pty: None,
                    exit_code: p.exit_code,
                    term,
                    checkpoint: None,
                    ended: true,
                    foreground: None,
                    job: None,
                },
            );
        }
        let mut windows = std::collections::HashSet::new();
        let mut panes = std::collections::HashSet::new();
        for s in self.sessions.values() {
            if !s.windows.contains(&s.active)
                || s.previous
                    .as_ref()
                    .is_some_and(|p| !s.windows.contains(p) || *p == s.active)
            {
                return Err(invalid());
            }
            for wid in &s.windows {
                let w = self.windows.get(wid).ok_or_else(invalid)?;
                if w.session != s.id || !windows.insert(wid) || !w.panes.contains(&w.active) {
                    return Err(invalid());
                }
                let mut leaves = Vec::new();
                validate_layout(&w.layout, 0, &mut leaves).map_err(|_| invalid())?;
                let set: std::collections::HashSet<_> = leaves.iter().collect();
                if set.len() != leaves.len()
                    || leaves.len() != w.panes.len()
                    || !w.panes.iter().all(|p| set.contains(p))
                {
                    return Err(invalid());
                }
                for pid in &w.panes {
                    let p = self.panes.get(pid).ok_or_else(invalid)?;
                    if p.window != w.id || !panes.insert(pid) {
                        return Err(invalid());
                    }
                }
            }
        }
        if windows.len() != self.windows.len() || panes.len() != self.panes.len() {
            return Err(invalid());
        }
        self.revision = saved.revision.checked_add(1).ok_or_else(invalid)?;
        self.checkpoint_revision = saved.revision;
        Ok(())
    }
    pub(super) fn schedule_checkpoint(&mut self) {
        if self.checkpoint_pending {
            return;
        }
        let Some(store) = self.store.clone() else {
            return;
        };
        if self.revision == self.checkpoint_revision && !store.needs_full_save() {
            return;
        }
        let saved = self.saved();
        let revision = saved.revision;
        let tx = self.tx.clone();
        self.checkpoint_pending = true;
        tokio::task::spawn_blocking(move || {
            let result = store.save(saved, Save::Automatic);
            let _ = tx.blocking_send(Message::Saved(revision, result));
        });
    }
    pub(super) async fn checkpoint(&mut self) -> std::result::Result<(), String> {
        self.write_checkpoint(Save::Explicit).await
    }
    pub(super) async fn force_checkpoint(&mut self) -> std::result::Result<(), String> {
        self.write_checkpoint(Save::Forced).await
    }

    async fn write_checkpoint(&mut self, kind: Save) -> std::result::Result<(), String> {
        let Some(store) = self.store.clone() else {
            return Ok(());
        };
        let saved = self.saved();
        let revision = saved.revision;
        let result = tokio::task::spawn_blocking(move || store.save(saved, kind))
            .await
            .map_err(|_| "checkpoint worker stopped".to_string())?;
        match result {
            Ok(()) => {
                self.checkpoint_revision = self.checkpoint_revision.max(revision);
                self.checkpoint_error = None;
                Ok(())
            }
            Err(e) => {
                self.checkpoint_error = Some(e.clone());
                Err(e)
            }
        }
    }
}
fn validate_layout(l: &Layout, depth: usize, out: &mut Vec<String>) -> std::result::Result<(), ()> {
    if depth > 15 || out.len() >= 16 {
        return Err(());
    }
    match l {
        Layout::Leaf(p) => {
            out.push(p.clone());
        }
        Layout::Split {
            id,
            ratio,
            first,
            second,
            ..
        } => {
            if !id
                .strip_prefix("split_")
                .is_some_and(|p| valid_id(p, "pane"))
                || !(100..=900).contains(ratio)
            {
                return Err(());
            }
            validate_layout(first, depth + 1, out)?;
            validate_layout(second, depth + 1, out)?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod checkpoint_snapshot_tests {
    use super::*;

    fn pane() -> Pane {
        Pane {
            id: id("pane"),
            window: id("window"),
            pty: None,
            exit_code: None,
            term: Terminal::new(4, 24),
            checkpoint: None,
            ended: false,
            foreground: None,
            job: None,
        }
    }

    #[test]
    fn unchanged_snapshots_share_without_changing_an_inflight_writer() {
        let mut p = pane();
        p.term.feed(b"before");
        let old = p.checkpoint_archive();
        let old_json = serde_json::to_value(old.as_ref()).unwrap();
        assert!(Arc::ptr_eq(&old, &p.checkpoint_archive()));
        p.term.feed(b"\r\nafter");
        let new = p.checkpoint_archive();
        assert!(!Arc::ptr_eq(&old, &new));
        assert_eq!(serde_json::to_value(old.as_ref()).unwrap(), old_json);
        assert_ne!(serde_json::to_value(new.as_ref()).unwrap(), old_json);
        let weak = Arc::downgrade(&new);
        drop(new);
        drop(p);
        assert!(weak.upgrade().is_none(), "no cache survives its pane");
    }

    #[test]
    fn snapshots_follow_output_modes_resize_and_independent_panes() {
        let mut p = pane();
        let mut other = pane();
        let quiet = other.checkpoint_archive();
        for bytes in [
            "Že\u{301}界\r\n".as_bytes(),
            b"\x1b[?1049h\x1b[1;38;2;1;2;3mALT",
            b"\x1b[?2004h\x1b[?1006h",
            b"\x1b[?1049lPRIMARY",
        ] {
            let prior = p.checkpoint_archive();
            p.term.feed(bytes);
            let snapshot = p.checkpoint_archive();
            assert!(!Arc::ptr_eq(&prior, &snapshot));
            assert_eq!(
                serde_json::to_value(snapshot.as_ref()).unwrap(),
                serde_json::to_value(p.term.checkpoint_archive()).unwrap()
            );
            assert!(Arc::ptr_eq(&quiet, &other.checkpoint_archive()));
        }
        for mutation in 0..2 {
            let prior = p.checkpoint_archive();
            if mutation == 0 {
                p.term.resize(6, 18);
            } else {
                p.term.reset_input_modes();
            }
            let snapshot = p.checkpoint_archive();
            assert!(!Arc::ptr_eq(&prior, &snapshot));
            assert_eq!(
                serde_json::to_value(snapshot.as_ref()).unwrap(),
                serde_json::to_value(p.term.checkpoint_archive()).unwrap()
            );
        }
    }

    #[test]
    fn shared_snapshots_keep_the_existing_plain_archive_wire_shape() {
        let mut p = pane();
        p.term.feed(b"\x1b[31mprimary\r\n\x1b[?1049halternate");
        let expected = serde_json::to_value(p.term.checkpoint_archive()).unwrap();
        let saved = SavedPane {
            id: p.id.clone(),
            window: p.window.clone(),
            terminal: p.checkpoint_archive(),
            exit_code: Some(0),
        };
        let encoded = serde_json::to_value(&saved).unwrap();
        assert_eq!(encoded["terminal"], expected);
        assert_eq!(encoded.as_object().unwrap().len(), 4);
        let decoded: SavedPane = serde_json::from_value(encoded).unwrap();
        decoded.terminal.validate().unwrap();
        let restored = Terminal::restore(decoded.terminal.as_ref().clone()).unwrap();
        assert_eq!(restored.capture(20), p.term.capture(20));
        assert_eq!(restored.capture_primary(20), p.term.capture_primary(20));
    }
}

#[cfg(test)]
mod pane_isolation_tests {
    use super::*;
    use std::os::unix::fs::DirBuilderExt;

    struct Fixture(PathBuf);
    impl Fixture {
        fn new() -> Self {
            let root = std::env::temp_dir().join(id("isolation"));
            fs::DirBuilder::new().mode(0o700).create(&root).unwrap();
            Self(root)
        }
        fn store(&self) -> Store {
            Store::open(&self.0.join("history.json")).unwrap()
        }
    }
    impl Drop for Fixture {
        fn drop(&mut self) {
            for name in [
                "history.json",
                "history.recent.json",
                "history.checkpoint.lock",
            ] {
                let _ = fs::remove_file(self.0.join(name));
            }
            let _ = fs::remove_dir(&self.0);
        }
    }

    fn archive(text: &str) -> Archive {
        let mut term = Terminal::new(4, 24);
        term.feed(text.as_bytes());
        term.checkpoint_archive()
    }
    fn invalid(text: &str) -> Archive {
        let mut archive = archive(text);
        archive.grid["cell_palette"][0][0] = json!("x".repeat(4097));
        assert!(archive.validate().is_err());
        archive
    }
    fn checkpoint(revision: u64, panes: Vec<(&str, Archive)>) -> Checkpoint {
        Checkpoint {
            schema: 5,
            revision,
            sessions: Vec::new(),
            windows: Vec::new(),
            panes: panes
                .into_iter()
                .map(|(id, terminal)| SavedPane {
                    id: id.into(),
                    window: "window".into(),
                    terminal: Arc::new(terminal),
                    exit_code: None,
                })
                .collect(),
        }
    }
    fn text(store: &Store, pane: &str) -> String {
        let saved = store.load().unwrap().unwrap();
        let pane = saved.panes.into_iter().find(|p| p.id == pane).unwrap();
        Terminal::restore(pane.terminal.as_ref().clone())
            .unwrap()
            .capture(4)
    }

    #[test]
    fn an_invalid_pane_keeps_its_saved_history_without_blocking_others() {
        let fixture = Fixture::new();
        let store = fixture.store();
        store
            .save(
                checkpoint(1, vec![("a", archive("a one")), ("b", archive("b one"))]),
                Save::Explicit,
            )
            .unwrap();
        let broken = || {
            checkpoint(
                2,
                vec![
                    ("a", archive("a two")),
                    ("b", invalid("b two")),
                    ("c", invalid("c two")),
                ],
            )
        };
        let error = store.save(broken(), Save::Explicit).unwrap_err();
        assert!(
            error.contains("checkpoint validation failed for b"),
            "{error}"
        );
        assert!(text(&store, "a").contains("a two"));
        assert!(text(&store, "b").contains("b one"));
        // A pane without earlier valid history is kept as an empty terminal.
        assert_eq!(text(&store, "c").trim(), "");

        // An idle engine must keep reporting the problem without rewriting.
        let written = fs::metadata(&store.path).unwrap().ino();
        assert_eq!(store.save(broken(), Save::Explicit).unwrap_err(), error);
        assert_eq!(fs::metadata(&store.path).unwrap().ino(), written);

        store
            .save(
                checkpoint(
                    3,
                    vec![("a", archive("a three")), ("b", archive("b three"))],
                ),
                Save::Explicit,
            )
            .unwrap();
        assert!(text(&store, "b").contains("b three"));
    }

    #[test]
    fn an_unrepresentable_pane_never_replaces_the_checkpoint() {
        let fixture = Fixture::new();
        let store = fixture.store();
        store
            .save(checkpoint(1, vec![("a", archive("kept"))]), Save::Explicit)
            .unwrap();
        let prior = fs::read(&store.path).unwrap();
        let mut oversized = archive("lost");
        (oversized.rows, oversized.cols) = (u16::MAX, u16::MAX);
        store
            .save(checkpoint(2, vec![("new", oversized)]), Save::Explicit)
            .unwrap_err();
        assert_eq!(fs::read(&store.path).unwrap(), prior);
    }

    fn large(text: &str) -> Arc<Archive> {
        let mut term = Terminal::new(4, 80);
        for line in 0..6000 {
            term.feed(format!("{text} {line} the quick brown fox jumps over it\r\n").as_bytes());
        }
        Arc::new(term.checkpoint_archive())
    }
    fn shared(revision: u64, panes: &[(&str, &Arc<Archive>)]) -> Checkpoint {
        let mut value = checkpoint(revision, Vec::new());
        value.panes = panes
            .iter()
            .map(|(id, terminal)| SavedPane {
                id: (*id).into(),
                window: "window".into(),
                terminal: Arc::clone(terminal),
                exit_code: None,
            })
            .collect();
        value
    }

    #[test]
    fn automatic_saves_write_only_changed_terminals_and_reload_completely() {
        let fixture = Fixture::new();
        let store = fixture.store();
        let (quiet, busy) = (large("quiet"), large("busy"));
        let recent = store.recent_path();
        store
            .save(shared(1, &[("q", &quiet), ("b", &busy)]), Save::Automatic)
            .unwrap();
        let whole = fs::read(&store.path).unwrap();
        assert!(!recent.exists());

        let next = large("next");
        let mut changed = shared(2, &[("q", &quiet), ("b", &next)]);
        changed.panes[0].exit_code = Some(7);
        store.save(changed, Save::Automatic).unwrap();
        assert_eq!(fs::read(&store.path).unwrap(), whole);
        assert!(fs::metadata(&recent).unwrap().len() < whole.len() as u64 * 2 / 3);
        let saved = store.load().unwrap().unwrap();
        assert_eq!((saved.revision, saved.panes[0].exit_code), (2, Some(7)));
        assert!(text(&store, "q").contains("quiet 5999"));
        assert!(text(&store, "b").contains("next 5999"));

        // An explicit save of the same revision leaves one complete file.
        store
            .save(shared(2, &[("q", &quiet), ("b", &next)]), Save::Explicit)
            .unwrap();
        assert!(!recent.exists());
        assert!(text(&store, "b").contains("next 5999"));

        // Every terminal changed: nothing to gain from a companion.
        store
            .save(shared(3, &[("q", &busy), ("b", &quiet)]), Save::Automatic)
            .unwrap();
        assert!(!recent.exists());
    }

    #[test]
    fn closed_or_cleared_terminals_leave_the_disk_with_the_next_save() {
        let fixture = Fixture::new();
        let store = fixture.store();
        let (quiet, busy) = (large("quiet"), large("busy"));
        let cleared = Arc::new(archive("cleared"));
        for (revision, panes) in [
            (2, vec![("q", &quiet)]),
            (4, vec![("q", &quiet), ("b", &cleared)]),
        ] {
            store
                .save(
                    shared(revision - 1, &[("q", &quiet), ("b", &busy)]),
                    Save::Explicit,
                )
                .unwrap();
            assert!(fs::read_to_string(&store.path).unwrap().contains("busy 9"));
            store
                .save(shared(revision, &panes), Save::Automatic)
                .unwrap();
            assert!(!fs::read_to_string(&store.path).unwrap().contains("busy 9"));
            assert!(!store.recent_path().exists());
        }
    }

    #[test]
    fn outstanding_changes_are_folded_in_even_when_idle() {
        let fixture = Fixture::new();
        let store = fixture.store();
        let (quiet, busy, next) = (large("quiet"), large("busy"), large("next"));
        let latest = || shared(2, &[("q", &quiet), ("b", &next)]);
        store
            .save(shared(1, &[("q", &quiet), ("b", &busy)]), Save::Automatic)
            .unwrap();
        store.save(latest(), Save::Automatic).unwrap();
        assert!(store.recent_path().exists() && !store.needs_full_save());
        let Some(past) = Instant::now().checked_sub(FULL_INTERVAL) else {
            return; // The machine started less than one interval ago.
        };
        store.written.lock().unwrap().base.as_mut().unwrap().at = past;
        assert!(store.needs_full_save());
        store.save(latest(), Save::Automatic).unwrap();
        assert!(!store.recent_path().exists() && !store.needs_full_save());
        assert!(text(&store, "b").contains("next 5999"));
    }

    #[test]
    fn a_companion_of_a_replaced_checkpoint_is_ignored_and_a_damaged_one_is_refused() {
        let fixture = Fixture::new();
        let store = fixture.store();
        let (quiet, busy, next) = (large("quiet"), large("busy"), large("next"));
        store
            .save(shared(1, &[("q", &quiet), ("b", &busy)]), Save::Automatic)
            .unwrap();
        store
            .save(shared(2, &[("q", &quiet), ("b", &next)]), Save::Automatic)
            .unwrap();
        // An older engine reads and replaces only the whole checkpoint.
        let older = serde_json::to_vec(&shared(3, &[("q", &quiet), ("b", &busy)])).unwrap();
        fs::write(&store.path, older).unwrap();
        assert_eq!(store.load().unwrap().unwrap().revision, 3);
        assert!(text(&store, "b").contains("busy 5999"));

        fs::write(store.recent_path(), b"{").unwrap();
        assert!(store.load().is_err());
        assert_eq!(fs::read(store.recent_path()).unwrap(), b"{");
    }
}
