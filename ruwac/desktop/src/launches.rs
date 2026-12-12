//! Explicit launch context survives frontend replacement; names never authorize it.
use crate::{
    launch_context::{Catalog, Entry, Recipe},
    profiles::{ImageProfileReader, Profile},
    worker::Rpc,
};
use gtk::glib;
use serde_json::{Value, json};
use std::{
    cell::{Cell, RefCell},
    collections::HashMap,
    io,
    path::{Path, PathBuf},
    rc::Rc,
    sync::atomic::{AtomicUsize, Ordering},
    time::Duration,
};

type Reopen = Rc<dyn Fn(&str, &str, &str, &[String])>;
type Status = Rc<dyn Fn(&str, &str)>;
#[derive(Clone)]
struct Configuration {
    catalog: Option<Catalog>,
    root: std::path::PathBuf,
    daemon: String,
    reader: ImageProfileReader,
    status: Status,
}
thread_local! {
 static LAUNCHES:RefCell<HashMap<String,(String,Vec<String>)>>=RefCell::new(HashMap::new());
 static ENTRIES:RefCell<HashMap<String,Entry>>=RefCell::new(HashMap::new());
 static CONFIGURATION:RefCell<Option<Configuration>>=const{RefCell::new(None)};
 static READS:Cell<usize>=const{Cell::new(0)};
 static REOPEN:RefCell<Option<Reopen>>=const{RefCell::new(None)};
}
static WORKERS: AtomicUsize = AtomicUsize::new(0);
struct Permit;
impl Permit {
    fn acquire() -> Option<Self> {
        WORKERS
            .fetch_update(Ordering::AcqRel, Ordering::Acquire, |n| {
                (n < 8).then_some(n + 1)
            })
            .ok()
            .map(|_| Self)
    }
}
impl Drop for Permit {
    fn drop(&mut self) {
        WORKERS.fetch_sub(1, Ordering::AcqRel);
    }
}
fn status(session: &str, message: &str) {
    CONFIGURATION.with(|c| {
        if let Some(c) = c.borrow().as_ref() {
            (c.status)(session, message);
        }
    });
}
/// No remote connections or programs are opened while restoring metadata.
pub fn configure(
    root: &Path,
    daemon: String,
    reader: ImageProfileReader,
    status: Status,
) -> Result<(), String> {
    let catalog = Catalog::new(root, &daemon).ok();
    let available = catalog.is_some();
    CONFIGURATION.with(|c| {
        *c.borrow_mut() = Some(Configuration {
            catalog,
            root: root.into(),
            daemon,
            reader,
            status,
        })
    });
    refresh();
    if available {
        Ok(())
    } else {
        Err("Saved launch catalog unavailable; new sessions still work".into())
    }
}
/// Also called on opening Agents, so other frontend windows' launches appear.
pub fn refresh() {
    let Some(configuration) = CONFIGURATION.with(|c| c.borrow().clone()) else {
        return;
    };
    let daemon = configuration.daemon.clone();
    let Some(catalog) = configuration.catalog else {
        return;
    };
    let Some(permit) = Permit::acquire() else {
        return;
    };
    READS.with(|r| r.set(r.get() + 1));
    let (tx, rx) = std::sync::mpsc::sync_channel(1);
    std::thread::spawn(move || {
        let _permit = permit;
        let _ = tx.send(catalog.list());
    });
    glib::timeout_add_local(Duration::from_millis(20), move || match rx.try_recv() {
        Ok(Ok(entries)) => {
            READS.with(|r| r.set(r.get() - 1));
            if !CONFIGURATION.with(|c| c.borrow().as_ref().is_some_and(|c| c.daemon == daemon)) {
                return glib::ControlFlow::Break;
            }
            ENTRIES.with(|s| {
                let mut s = s.borrow_mut();
                for entry in entries {
                    s.entry(entry.pane.clone()).or_insert(entry);
                }
            });
            glib::ControlFlow::Break
        }
        Ok(Err(_)) | Err(std::sync::mpsc::TryRecvError::Disconnected) => {
            READS.with(|r| r.set(r.get() - 1));
            status(
                "",
                "Saved launch catalog could not be read; no endpoint was inferred",
            );
            glib::ControlFlow::Break
        }
        Err(_) => glib::ControlFlow::Continue,
    });
}
pub fn loading() -> bool {
    READS.with(|r| r.get() > 0)
}
/// Volatile compatibility for setup actions, never agent classification.
pub fn remember(session: &str, name: &str, argv: &[String]) {
    LAUNCHES.with(|l| {
        l.borrow_mut()
            .insert(session.into(), (name.into(), argv.to_vec()));
    });
}
fn persist(entry: Entry) {
    let Some(configuration) = CONFIGURATION.with(|c| c.borrow().clone()) else {
        return;
    };
    let Some(catalog) = configuration.catalog else {
        status(
            &entry.session,
            "Launch metadata unavailable; this connection remains usable for this frontend lifetime",
        );
        return;
    };
    let Some(permit) = Permit::acquire() else {
        status(
            &entry.session,
            "Launch metadata busy; this connection remains usable but is not saved yet",
        );
        return;
    };
    let session = entry.session.clone();
    let (tx, rx) = std::sync::mpsc::sync_channel(1);
    std::thread::spawn(move || {
        let _permit = permit;
        let _ = tx.send(catalog.write(&entry));
    });
    glib::timeout_add_local(Duration::from_millis(20), move || match rx.try_recv() {
        Ok(Ok(())) => glib::ControlFlow::Break,
        Ok(Err(_)) | Err(std::sync::mpsc::TryRecvError::Disconnected) => {
            status(
                &session,
                "Launch metadata could not be saved; this connection still works",
            );
            glib::ControlFlow::Break
        }
        Err(_) => glib::ControlFlow::Continue,
    });
}
pub fn remember_remote(
    reply: &Value,
    profile: &Profile,
    recipe: Recipe,
    name: &str,
    argv: &[String],
) {
    if let Some(session) = reply["session"].as_str() {
        remember(session, name, argv);
    }
    let Some(mut configuration) = CONFIGURATION.with(|c| c.borrow().clone()) else {
        return;
    };
    let Some(identity) = reply["_launch_daemon"].as_str() else {
        status(
            reply["session"].as_str().unwrap_or(""),
            "Daemon identity unavailable; launch endpoint was not inferred",
        );
        return;
    };
    if identity != configuration.daemon {
        ENTRIES.with(|e| e.borrow_mut().clear());
        LAUNCHES.with(|e| e.borrow_mut().clear());
        let _ = configure(
            &configuration.root,
            identity.into(),
            configuration.reader.clone(),
            configuration.status.clone(),
        );
        let Some(updated) = CONFIGURATION.with(|c| c.borrow().clone()) else {
            return;
        };
        configuration = updated;
    }
    let result = (|| {
        let session = reply["session"].as_str()?;
        let pane = reply["pane"].as_str()?;
        let pid = u32::try_from(reply["pid"].as_u64()?).ok()?;
        Entry::new(
            configuration.daemon,
            session,
            pane,
            reply["window"].as_str()?,
            pid,
            profile,
            recipe,
        )
        .ok()
    })();
    let Some(mut entry) = result else {
        status(
            reply["session"].as_str().unwrap_or(""),
            "Launch identity unavailable; no persistent endpoint association was inferred",
        );
        return;
    };
    entry.transport = crate::ssh_transport::identity(argv);
    remember(&entry.session, name, argv);
    ENTRIES.with(|e| {
        e.borrow_mut().insert(entry.pane.clone(), entry.clone());
    });
    persist(entry);
}
fn entry(session: &str, pane: &str) -> Option<Entry> {
    ENTRIES.with(|e| {
        e.borrow()
            .get(pane)
            .filter(|e| e.session == session)
            .cloned()
    })
}
fn profile(entry: &Entry) -> Option<Profile> {
    CONFIGURATION.with(|c| {
        c.borrow()
            .as_ref()
            .and_then(|c| (c.reader)(&entry.endpoint).ok())
            .filter(|p| entry.matches(p))
    })
}
/// Only the originally created pane/PID may use this SSH route, never a newly
/// split local shell in the same persistent session.
pub fn image_profile(session: &str, pane: &str, pid: u32) -> Option<Profile> {
    let e = entry(session, pane)?;
    if e.pid != pid {
        return None;
    }
    profile(&e)
}
/// A restored identity retains the original transport, independent of current
/// OpenSSH alias/jump configuration. Missing old metadata never invents one.
pub fn image_transport(session: &str, pane: &str, pid: u32) -> Option<String> {
    let e = entry(session, pane)?;
    if e.pid != pid || profile(&e).is_none() {
        return None;
    }
    e.transport
}
pub struct KimiImageEndpoint {
    pub profile: String,
    pub socket: String,
    pub binary: String,
}

/// Keep attachment tied to the saved endpoint of this live Kimi tab.
pub fn kimi_image_endpoint(session: &str, pane: &str, pid: u32) -> Option<KimiImageEndpoint> {
    let entry = entry(session, pane)?;
    let Recipe::Agent {
        provider,
        backend,
        socket,
        binary,
        ..
    } = &entry.recipe
    else {
        return None;
    };
    if entry.pid != pid || provider != "kimi" || !matches!(backend.as_str(), "" | "ruwac") {
        return None;
    }
    Some(KimiImageEndpoint {
        profile: profile(&entry)?.id,
        socket: socket.clone(),
        binary: binary.clone(),
    })
}
/// Voice routing is an identity from the launch catalog. Capture consent
/// belongs only to a live view and is never part of a saved recipe.
pub fn voice_route(session: &str, pane: &str) -> Option<(u32, String)> {
    ENTRIES.with(|entries| {
        let entries = entries.borrow();
        let entry = entries.get(pane).filter(|entry| entry.session == session)?;
        entry.transport.as_ref()?;
        let voice = entry.recipe.voice()?;
        Some((entry.pid, voice.into()))
    })
}

pub fn is_remote(session: &str, pane: &str) -> bool {
    if entry(session, pane).is_some() {
        return true;
    }
    if ENTRIES.with(|e| e.borrow().values().any(|e| e.session == session)) {
        return false;
    }
    LAUNCHES.with(|l| l.borrow().contains_key(session))
}
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct AgentTarget {
    pub session: String,
    pub window: String,
    pub pane: String,
    pub pid: u32,
    pub provider: String,
    pub machine: String,
    pub configured_session: Option<String>,
}

fn agent_target(entry: &Entry, machine: String) -> Option<AgentTarget> {
    let Recipe::Agent {
        provider,
        backend,
        session,
        ..
    } = &entry.recipe
    else {
        return None;
    };
    Some(AgentTarget {
        session: entry.session.clone(),
        window: entry.window.clone(),
        pane: entry.pane.clone(),
        pid: entry.pid,
        provider: provider.clone(),
        machine,
        configured_session: (backend != "direct" && !session.is_empty()).then(|| session.clone()),
    })
}

pub fn agent_targets() -> Vec<AgentTarget> {
    ENTRIES.with(|entries| {
        let mut targets: Vec<_> = entries
            .borrow()
            .values()
            .filter(|entry| entry.recipe.provider().is_some())
            .filter_map(|entry| agent_target(entry, profile(entry)?.name))
            .collect();
        targets.sort_by(|a, b| {
            (&a.session, &a.window, &a.pane).cmp(&(&b.session, &b.window, &b.pane))
        });
        targets
    })
}

pub fn agent_target_current(target: &AgentTarget) -> bool {
    entry(&target.session, &target.pane)
        .and_then(|entry| agent_target(&entry, profile(&entry)?.name))
        .as_ref()
        == Some(target)
}

pub struct PreservedAgent {
    pub socket: PathBuf,
    pub version: String,
    pub daemon: String,
    pub entry: Option<Entry>,
    pub job: Value,
}

impl PreservedAgent {
    pub fn target(&self) -> Option<AgentTarget> {
        let entry = self.entry.as_ref()?;
        agent_target(entry, profile(entry)?.name)
    }
}

fn saved_agent_running(entry: &Entry, job: &Value) -> bool {
    job["id"] == entry.pane
        && job["window"] == entry.window
        && job["session"] == entry.session
        && job["pid"].as_u64() == Some(u64::from(entry.pid))
        && job["phase"] == "running"
}

pub fn preserved_agents(own: &Path) -> Result<(Vec<PreservedAgent>, bool), String> {
    let _permit = Permit::acquire().ok_or("Saved launch catalog is busy")?;
    let root = crate::workspace::shared_directory().map_err(|error| error.to_string())?;
    let inventory = crate::updates::engine_inventory(own)?;
    let engines = inventory["engines"]
        .as_array()
        .ok_or("Engine inventory unavailable")?;
    let mut agents = Vec::new();
    let mut incomplete = false;
    for engine in engines {
        if engine["live_terminals"].as_u64() == Some(0) {
            continue;
        }
        let Some(socket) = engine["socket"].as_str().map(PathBuf::from) else {
            continue;
        };
        if socket == own || socket.parent() != own.parent() {
            continue;
        }
        let result = (|| -> io::Result<_> {
            let mut rpc = Rpc::connect(&socket)?;
            let daemon = rpc.daemon_identity()?;
            let entries = match Catalog::existing(&root, &daemon) {
                Ok(catalog) => catalog.list()?,
                Err(error) if error.kind() == io::ErrorKind::NotFound => Vec::new(),
                Err(error) => return Err(error),
            };
            let saved = entries
                .iter()
                .filter(|entry| entry.recipe.provider().is_some())
                .map(|entry| (entry.pane.as_str(), entry))
                .collect::<HashMap<_, _>>();
            let jobs = crate::jobs::fetch_with(|method, params| rpc.call(method, params))?;
            Ok(jobs
                .into_iter()
                .filter_map(|job| {
                    let entry = saved.get(job["id"].as_str()?).copied();
                    match entry {
                        Some(entry) if saved_agent_running(entry, &job) => (),
                        None if crate::sessions::ObservedAgent::from_job(&job).is_some() => (),
                        _ => return None,
                    }
                    Some(PreservedAgent {
                        socket: socket.clone(),
                        version: engine["version"].as_str().unwrap_or("unknown").into(),
                        daemon: daemon.clone(),
                        entry: entry.cloned(),
                        job,
                    })
                })
                .collect::<Vec<_>>())
        })();
        match result {
            Ok(entries) => agents.extend(entries),
            Err(_) => incomplete = true,
        }
    }
    agents.sort_by(|a, b| {
        fn order(agent: &PreservedAgent) -> (&Path, Option<&str>, Option<&str>, Option<&str>) {
            (
                &agent.socket,
                agent.job["session"].as_str(),
                agent.job["window"].as_str(),
                agent.job["id"].as_str(),
            )
        }
        order(a).cmp(&order(b))
    });
    Ok((agents, incomplete))
}

pub fn saved_agent_for_window(
    rpc: &mut Rpc,
    pane: &str,
    expected_daemon: &str,
) -> io::Result<Entry> {
    if rpc.daemon_identity()? != expected_daemon {
        return Err(io::Error::other("The selected engine changed"));
    }
    let root = crate::workspace::shared_directory()?;
    let entry = Catalog::existing(&root, expected_daemon)?.read(pane)?;
    let job = rpc.call("job.query", json!({"pane":pane}))?;
    if entry.recipe.provider().is_none() || !saved_agent_running(&entry, &job) {
        return Err(io::Error::other(
            "The saved agent terminal is no longer available",
        ));
    }
    Ok(entry)
}

pub fn set_reopen(reopen: Reopen) {
    REOPEN.with(|r| *r.borrow_mut() = Some(reopen));
}
pub fn reopen(session: &str, pane: &str) -> bool {
    let planned = if let Some(e) = entry(session, pane) {
        let Some(p) = profile(&e) else {
            status(
                session,
                "Saved SSH endpoint changed or was removed; open the current bookmark explicitly",
            );
            return true;
        };
        let argv = match e.recipe.argv(&p) {
            Ok(a) => a,
            Err(_) => {
                status(
                    session,
                    "Saved SSH launch is unavailable; inspect its machine settings",
                );
                return true;
            }
        };
        Some((
            format!(
                "{}{}",
                p.name,
                e.recipe
                    .provider()
                    .map(|p| format!(" · {p}"))
                    .unwrap_or_default()
            ),
            argv,
        ))
    } else {
        if ENTRIES.with(|e| e.borrow().values().any(|e| e.session == session)) {
            return false;
        }
        LAUNCHES.with(|l| l.borrow().get(session).cloned())
    };
    let Some((name, argv)) = planned else {
        return false;
    };
    let Some(reopen) = REOPEN.with(|r| r.borrow().clone()) else {
        return false;
    };
    reopen(session, pane, &name, &argv);
    true
}
pub fn recreated(old: &str, pane: &str, reply: &Value, name: &str, argv: &[String]) {
    if let Some(e) = entry(old, pane) {
        if let Some(p) = profile(&e) {
            remember_remote(reply, &p, e.recipe, name, argv);
        }
    } else if let Some(id) = reply["session"].as_str() {
        remember(id, name, argv);
    }
}
/// Fixture metadata is IDs and kinds only; never commands or endpoint details.
pub fn inspect() -> Value {
    ENTRIES.with(|e|serde_json::json!({"entries":e.borrow().values().map(|e|serde_json::json!({"session":e.session,"pane":e.pane,"provider":e.recipe.provider()})).collect::<Vec<_>>()}))
}

#[cfg(test)]
mod agent_menu_tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn keeps_two_saved_agent_panes_in_one_session_and_revalidates_the_target() {
        let profile: Profile = serde_json::from_value(json!({
            "id": ruwac_protocol::id("endpoint"),
            "machine_id": ruwac_protocol::id("machine"),
            "name": "Generated host",
            "group": "",
            "protocol": "SSH",
            "server": "127.0.0.1:22222",
            "username": "generated-user",
            "secret_reference": "generated-reference",
            "favorite": false,
            "last_used": 0,
            "tags": []
        }))
        .unwrap();
        let daemon = "a".repeat(64);
        let session = ruwac_protocol::id("session");
        let window = ruwac_protocol::id("window");
        let mut panes = [ruwac_protocol::id("pane"), ruwac_protocol::id("pane")];
        panes.sort();
        let make_entry = |index: usize, provider, pid| {
            Entry::new(
                daemon.clone(),
                &session,
                &panes[index],
                &window,
                pid,
                &profile,
                Recipe::agent(&profile, provider, "ruwac", "/run/ruwac.sock").unwrap(),
            )
            .unwrap()
        };
        let codex = make_entry(0, 0, 41);
        let claude = make_entry(1, 1, 42);
        let job = json!({"id":codex.pane,"session":codex.session,"window":codex.window,
                         "pid":codex.pid,"phase":"running"});
        assert!(saved_agent_running(&codex, &job));
        assert!(!saved_agent_running(&claude, &job));
        for (field, replacement) in [
            ("pid", json!(42)),
            ("phase", json!("ended")),
            ("window", json!(ruwac_protocol::id("window"))),
            ("session", json!(ruwac_protocol::id("session"))),
        ] {
            let mut unrelated = job.clone();
            unrelated[field] = replacement;
            assert!(!saved_agent_running(&codex, &unrelated));
        }
        let mut configured = codex.clone();
        if let Recipe::Agent { session, .. } = &mut configured.recipe {
            *session = "remote-work".into();
        }
        assert_eq!(
            agent_target(&configured, profile.name.clone())
                .unwrap()
                .configured_session
                .as_deref(),
            Some("remote-work")
        );
        if let Recipe::Agent { backend, .. } = &mut configured.recipe {
            *backend = "direct".into();
        }
        assert_eq!(
            agent_target(&configured, profile.name.clone())
                .unwrap()
                .configured_session,
            None
        );
        let resolver = profile.clone();
        CONFIGURATION.with(|config| {
            *config.borrow_mut() = Some(Configuration {
                catalog: None,
                root: Default::default(),
                daemon,
                reader: Rc::new(move |_| Ok(resolver.clone())),
                status: Rc::new(|_, _| {}),
            });
        });
        ENTRIES.with(|entries| {
            let mut entries = entries.borrow_mut();
            entries.insert(claude.pane.clone(), claude);
            entries.insert(codex.pane.clone(), codex);
        });
        let targets = agent_targets();
        assert_eq!(targets.len(), 2);
        assert_eq!(targets[0].pane, panes[0]);
        assert_eq!(targets[0].provider, "codex");
        assert_eq!(targets[1].pane, panes[1]);
        assert_eq!(targets[1].provider, "claude");
        assert!(targets.iter().all(agent_target_current));
        ENTRIES.with(|entries| entries.borrow_mut().get_mut(&panes[1]).unwrap().pid = 43);
        assert!(agent_target_current(&targets[0]));
        assert!(!agent_target_current(&targets[1]));
        ENTRIES.with(|entries| entries.borrow_mut().clear());
        CONFIGURATION.with(|config| *config.borrow_mut() = None);
    }
}
