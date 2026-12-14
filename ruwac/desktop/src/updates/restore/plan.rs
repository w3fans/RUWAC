//! Only a detached workspace's reviewed live terminals can be replaced.
//! Shell commands, launch data and credentials are never copied.
use crate::{
    worker::Rpc,
    workspace::{self, Layout, Tab, Workspace},
};
use serde_json::{Value, json};
use std::{
    collections::HashMap,
    io,
    path::{Path, PathBuf},
};

#[derive(Clone, Debug, PartialEq, Eq)]
pub(super) struct Session {
    pub id: String,
    pub name: String,
    panes: Vec<(String, u64)>,
}

pub(super) struct Plan {
    pub source: PathBuf,
    pub destination: PathBuf,
    pub version: String,
    pub sessions: Vec<Session>,
    workspace: Workspace,
    source_id: String,
    target_id: String,
}

fn version(v: &str) -> Option<[u32; 3]> {
    v.strip_prefix('v')
        .unwrap_or(v)
        .split('.')
        .map(str::parse)
        .collect::<Result<Vec<_>, _>>()
        .ok()?
        .try_into()
        .ok()
}

fn detached(rpc: &mut Rpc, path: &Path) -> io::Result<()> {
    if rpc.call("health", json!({}))?["clients"] != 0
        || !std::fs::symlink_metadata(path.with_extension("gui.sock"))
            .is_err_and(|e| e.kind() == io::ErrorKind::NotFound)
    {
        return Err(io::Error::other(
            "Close the older desktop and detach its clients first.",
        ));
    }
    Ok(())
}

fn session_panes(rpc: &mut Rpc, id: &str) -> io::Result<Vec<(String, u64)>> {
    let rows = rpc.call("pane.list", json!({"session":id}))?;
    let mut panes = Vec::new();
    for row in rows
        .as_array()
        .ok_or_else(|| io::Error::other("Missing pane information"))?
    {
        // Leave sessions with read-only history or a mix of live and dead panes intact.
        if row["ended"] != false || row["restored"] != false || !row["exit_code"].is_null() {
            return Ok(Vec::new());
        }
        let pane = row["id"]
            .as_str()
            .filter(|v| ruwac_protocol::valid_id(v, "pane"))
            .ok_or_else(|| io::Error::other("Invalid pane identity"))?;
        let pid = row["pid"]
            .as_u64()
            .filter(|p| *p > 0)
            .ok_or_else(|| io::Error::other("Missing process identity"))?;
        panes.push((pane.into(), pid));
    }
    Ok(panes)
}

fn snapshot(rpc: &mut Rpc, layout: &Workspace) -> io::Result<Vec<Session>> {
    let rows = rpc.call("session.list", json!({}))?;
    let rows = rows
        .as_array()
        .ok_or_else(|| io::Error::other("Missing session list"))?;
    let mut result = Vec::new();
    for id in &layout.sessions {
        let Some(row) = rows.iter().find(|r| r["id"] == *id) else {
            continue;
        };
        let panes = session_panes(rpc, id)?;
        if !panes.is_empty() {
            result.push(Session {
                id: id.clone(),
                name: row["name"]
                    .as_str()
                    .ok_or_else(|| io::Error::other("Missing session name"))?
                    .to_owned(),
                panes,
            });
        }
    }
    Ok(result)
}

fn check_route(socket: &Path, machine: &Value) -> io::Result<()> {
    if machine["route_for_new_sessions"] != json!(socket)
        || machine["route_engine"] != env!("CARGO_PKG_VERSION")
        || machine["invoking_cli"]["version"] != env!("CARGO_PKG_VERSION")
    {
        return Err(io::Error::other(
            "Open the updated desktop on the installed engine first.",
        ));
    }
    Ok(())
}

pub(super) fn discover(socket: PathBuf) -> Result<Vec<Plan>, String> {
    let machine = super::super::engine_inventory(&socket)?;
    check_route(&socket, &machine).map_err(|e| e.to_string())?;
    let target_id = Rpc::connect(&socket)
        .and_then(|r| r.daemon_identity())
        .map_err(|e| e.to_string())?;
    let mut plans = Vec::new();
    for e in machine["engines"]
        .as_array()
        .ok_or("Missing engine inventory")?
    {
        let Some(path) = e["socket"].as_str().map(PathBuf::from) else {
            continue;
        };
        let Some(v) = e["version"].as_str() else {
            continue;
        };
        if path == socket
            || path.parent() != socket.parent()
            || !version(v)
                .zip(version(env!("CARGO_PKG_VERSION")))
                .is_some_and(|(a, b)| a < b)
            || e["live_terminals"].as_u64().unwrap_or(0) == 0
            || e["attached_clients"] != 0
        {
            continue;
        }
        let Ok(layout) = workspace::load(&path) else {
            continue;
        };
        if layout.sessions.is_empty() || layout.tabs.is_empty() {
            continue;
        }
        let Ok(mut rpc) = Rpc::connect(&path) else {
            continue;
        };
        if detached(&mut rpc, &path).is_err() {
            continue;
        }
        let Ok(source_id) = rpc.daemon_identity() else {
            continue;
        };
        if source_id == target_id {
            continue;
        }
        let Ok(sessions) = snapshot(&mut rpc, &layout) else {
            continue;
        };
        if !sessions.is_empty() {
            plans.push(Plan {
                source: path,
                destination: socket.clone(),
                version: v.into(),
                sessions,
                workspace: layout,
                source_id,
                target_id: target_id.clone(),
            });
        }
    }
    Ok(plans)
}

// Rebuild terminal splits only. Never invoke remote profile restoration during a move.
fn remap(layout: &Layout, ids: &HashMap<String, String>) -> Option<Layout> {
    map_leaves(layout, &mut |leaf| match leaf {
        Layout::Terminal { session, .. } => Some(Layout::Terminal {
            session: ids.get(session)?.clone(),
            view_id: ruwac_protocol::id("view"),
        }),
        _ => None,
    })
}

fn map_leaves(layout: &Layout, map: &mut impl FnMut(&Layout) -> Option<Layout>) -> Option<Layout> {
    match layout {
        Layout::Split {
            vertical,
            ratio,
            first,
            second,
        } => match (map_leaves(first, map), map_leaves(second, map)) {
            (Some(a), Some(b)) => Some(Layout::Split {
                vertical: *vertical,
                ratio: *ratio,
                first: Box::new(a),
                second: Box::new(b),
            }),
            (a, b) => a.or(b),
        },
        leaf => map(leaf),
    }
}

// Remove only moved terminal leaves. Preserve unrelated views and their identities.
fn remove_moved(workspace: &mut Workspace, moved: &[Session]) {
    let keep = |id: &String| !moved.iter().any(|s| &s.id == id);
    workspace.sessions.retain(keep);
    workspace.selected = workspace.selected.take().filter(keep);
    let selected = workspace
        .selected_tab
        .and_then(|i| workspace.tabs.get(i))
        .map(|t| t.id.clone());
    workspace.tabs.retain_mut(|tab| {
        let mut focus_removed = false;
        let Some(layout) = map_leaves(&tab.layout, &mut |leaf| match leaf {
            Layout::Terminal { session, view_id } if !keep(session) => {
                focus_removed |= tab.focused_view.as_ref() == Some(view_id);
                None
            }
            _ => Some(leaf.clone()),
        }) else {
            return false;
        };
        if focus_removed {
            tab.focused_view = None;
        }
        tab.layout = layout;
        true
    });
    workspace.selected_tab = workspace
        .tabs
        .iter()
        .position(|t| Some(&t.id) == selected.as_ref());
}
impl Plan {
    pub fn pane_count(&self) -> usize {
        self.sessions.iter().map(|s| s.panes.len()).sum()
    }
    pub fn tabs(&self, new: &[String]) -> Vec<Tab> {
        let ids = self
            .sessions
            .iter()
            .zip(new)
            .map(|(old, new)| (old.id.clone(), new.clone()))
            .collect();
        self.workspace
            .tabs
            .iter()
            .filter_map(|tab| {
                Some(Tab {
                    id: ruwac_protocol::id("tab"),
                    title: tab.title.clone(),
                    focused_view: None,
                    layout: remap(&tab.layout, &ids)?,
                })
            })
            .collect()
    }
    fn checked(&self) -> io::Result<(Rpc, Rpc)> {
        let machine =
            super::super::engine_inventory(&self.destination).map_err(io::Error::other)?;
        check_route(&self.destination, &machine)?;
        let mut from = Rpc::connect(&self.source)?;
        let to = Rpc::connect(&self.destination)?;
        if from.daemon_identity()? != self.source_id
            || to.daemon_identity()? != self.target_id
            || from.call("version", json!({}))?["package"] != self.version
            || workspace::load(&self.source)?.sessions != self.workspace.sessions
            || snapshot(&mut from, &self.workspace)? != self.sessions
        {
            return Err(io::Error::other(
                "The workspace or engine changed. Review sessions again.",
            ));
        }
        detached(&mut from, &self.source)?;
        Ok((from, to))
    }

    pub fn prepare(&self) -> io::Result<Vec<Session>> {
        let (_, mut to) = self.checked()?;
        let count = to
            .call("session.list", json!({}))?
            .as_array()
            .ok_or_else(|| io::Error::other("Missing target sessions"))?
            .len();
        if count + self.sessions.len() > 64 {
            return Err(io::Error::other(
                "The updated engine has room for at most 64 sessions.",
            ));
        }
        let argv = crate::shell::default_terminal_argv().map_err(io::Error::other)?;
        let mut new = Vec::new();
        for old in &self.sessions {
            let v = to.call("session.create", json!({"name":old.name,"argv":argv}))?;
            let id = v["session"]
                .as_str()
                .filter(|s| ruwac_protocol::valid_id(s, "session"))
                .ok_or_else(|| io::Error::other("Session creation failed"))?;
            let panes = session_panes(&mut to, id)?;
            if panes.len() != 1 || v["pane"] != panes[0].0 || v["pid"] != panes[0].1 {
                return Err(io::Error::other("The replacement shell did not start."));
            }
            new.push(Session {
                id: id.into(),
                name: old.name.clone(),
                panes,
            });
        }
        Ok(new)
    }

    // Only called after all fresh tabs have been displayed AND saved successfully.
    pub fn finish(&self, new: &[Session]) -> io::Result<()> {
        let (mut from, mut to) = self.checked()?;
        let saved = workspace::load(&self.destination)?;
        if new.len() != self.sessions.len() || new.is_empty() {
            return Err(io::Error::other("Incomplete move"));
        }
        for s in new {
            if !saved.sessions.contains(&s.id) || session_panes(&mut to, &s.id)? != s.panes {
                return Err(io::Error::other(
                    "A new shell changed. The original sessions are intact.",
                ));
            }
        }
        for s in &self.sessions {
            detached(&mut from, &self.source)?;
            if session_panes(&mut from, &s.id)? != s.panes {
                return Err(io::Error::other("An original session changed."));
            }
            for (id, _) in &s.panes {
                from.call("pane.close", json!({"pane":id}))?;
            }
        }
        let remaining = from.call("session.list", json!({}))?;
        let rows = remaining
            .as_array()
            .ok_or_else(|| io::Error::other("Missing session list"))?;
        if self
            .sessions
            .iter()
            .any(|s| rows.iter().any(|r| r["id"] == s.id))
        {
            return Err(io::Error::other(
                "The older engine still has a moved session.",
            ));
        }
        detached(&mut from, &self.source)?;
        let mut old = workspace::load(&self.source)?;
        if old.sessions != self.workspace.sessions {
            return Err(io::Error::other(
                "The old layout changed and was left untouched.",
            ));
        }
        remove_moved(&mut old, &self.sessions);
        workspace::save(&old)?;
        if rows.is_empty() {
            from.call(
                "daemon.stopIfEmpty",
                json!({"expected_version":self.version}),
            )?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn old_layout_keeps_unrelated_views_and_clears_moved_focus() {
        let old = Session {
            id: ruwac_protocol::id("session"),
            name: "generated".into(),
            panes: vec![],
        };
        let view = ruwac_protocol::id("view");
        let other = ruwac_protocol::id("view");
        let mut layout = Workspace {
            schema: 3,
            sessions: vec![old.id.clone()],
            selected: Some(old.id.clone()),
            selected_tab: Some(0),
            tabs: vec![Tab {
                id: ruwac_protocol::id("tab"),
                title: "mixed".into(),
                focused_view: Some(view.clone()),
                layout: Layout::Split {
                    vertical: false,
                    ratio: 0.5,
                    first: Box::new(Layout::Terminal {
                        session: old.id.clone(),
                        view_id: view,
                    }),
                    second: Box::new(Layout::Web {
                        endpoint: None,
                        view_id: other.clone(),
                    }),
                },
            }],
            ..Default::default()
        };
        workspace::validate(&layout).unwrap();
        remove_moved(&mut layout, &[old]);
        workspace::validate(&layout).unwrap();
        assert!(layout.sessions.is_empty() && layout.selected.is_none());
        assert_eq!(layout.selected_tab, Some(0));
        assert_eq!(layout.tabs[0].layout.view_id(), Some(other.as_str()));
        assert!(layout.tabs[0].focused_view.is_none());
    }

    #[test]
    fn move_preserves_terminal_splits_without_copying_remote_launches() {
        let leaf = |s: &str| Layout::Terminal {
            session: s.into(),
            view_id: "old".into(),
        };
        let pair = |a, b| Layout::Split {
            vertical: true,
            ratio: 0.31,
            first: Box::new(a),
            second: Box::new(b),
        };
        let layout = pair(
            leaf("first"),
            pair(
                Layout::Web {
                    endpoint: Some("generated".into()),
                    view_id: ruwac_protocol::id("view"),
                },
                leaf("second"),
            ),
        );
        let ids = HashMap::from([
            ("first".into(), "new1".into()),
            ("second".into(), "new2".into()),
        ]);
        let Some(Layout::Split {
            vertical,
            ratio,
            first,
            second,
        }) = remap(&layout, &ids)
        else {
            panic!()
        };
        assert!(vertical && ratio == 0.31);
        assert!(matches!(&*first,Layout::Terminal{session,..} if session=="new1"));
        assert!(matches!(&*second,Layout::Terminal{session,..} if session=="new2"));
        assert_ne!(first.view_id(), second.view_id());
        assert!(remap(&leaf("unlisted"), &ids).is_none());
    }
}
