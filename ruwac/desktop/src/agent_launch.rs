//! Explicit agent launch in a persistent remote RUWAC session.
use crate::{profiles, sessions, ssh_transport::quote, worker::Rpc};
use gtk::prelude::*;
use serde_json::json;
use std::{cell::RefCell, path::PathBuf, rc::Rc, time::Duration};

fn agent_command(agent: u32) -> Result<(&'static str, &'static str), String> {
    match agent {
        0 => Ok(("codex", "codex resume --all")),
        1 => Ok(("claude", "claude --resume")),
        5 => Ok(("kimi", "kimi --session")),
        _ => Err("Choose Codex, Claude or Kimi".into()),
    }
}
/// Remote RUWAC installation with its dependencies: python3 and GitHub CLI
/// (which verifies the signed prebuilt package) come from the system's signed
/// repositories via sudo/dnf, which may ask for the password in the terminal;
/// then the verified prebuilt per-user install runs unchanged.
/// The Fedora COPR project that publishes source-built `ruwac` packages.
pub const COPR_PROJECT: &str = "zvegelj/apps";

/// Fedora machines get RUWAC from COPR through DNF: install it when missing
/// (replacing a per-user copy or GitHub testing RPM), otherwise upgrade it only
/// when DNF reports a newer build, so routine launches need no password. Other
/// systems, or a Fedora release COPR does not build for, keep the verified
/// per-user installation.
fn copr_function() -> String {
    format!(
        r#"copr_ruwac() {{
        command -v dnf >/dev/null 2>&1 && grep -qx 'ID=fedora' /etc/os-release || return 1
        repo=copr:copr.fedorainfracloud.org:{owner}:{name}
        configured=$(dnf -q repolist --enabled) || {{ echo 'RUWAC: Fedora repository query failed.' >&2; return 2; }}
        enabled=$(printf '%s\n' "$configured" | awk '{{print $1}}')
        first_party=$(printf '%s\n' "$enabled" | awk '$1 == "fedora" || $1 == "updates" || $1 == "rawhide" {{print $1}}')
        [ -n "$first_party" ] || {{ echo 'RUWAC: no supported Fedora dependency repository is enabled.' >&2; return 2; }}
        repos="--repo=$repo --setopt=$repo.skip_if_unavailable=0"
        for id in $first_party; do repos="$repos --repo=$id"; done
        shared_enabled=0
        if printf '%s\n' "$enabled" | grep -qxF "$repo"; then
            shared_enabled=1
        else
            echo 'Enabling Fedora COPR {copr} for RUWAC (sudo may ask for your password)'
            {{ dnf copr --help >/dev/null 2>&1 || sudo dnf -y install dnf5-plugins; }} || return 2
            sudo dnf -y copr enable {copr} || return 2
            sudo dnf config-manager setopt "$repo.metadata_expire=300" || return 2
        fi
        if grep -qsF '"kind":"distribution"' /usr/share/ruwac/rpm-installation.json; then
            # A machine set up with fleet-setup updates itself in the background;
            # never block an agent launch on the network or a sudo prompt.
            # A legacy timer still queries the dedicated repo during migration.
            if [ "$shared_enabled" = 1 ] &&
               ! printf '%s\n' "$enabled" | grep -qxF 'copr:copr.fedorainfracloud.org:zvegelj:ruwac' &&
               systemctl is-enabled --quiet ruwac-package-update.timer 2>/dev/null; then
                echo 'RUWAC: automatic package updates are enabled on this machine.'
                return 0
            fi
            packages=ruwac; rpm -q ruwac-desktop >/dev/null 2>&1 && packages='ruwac ruwac-desktop'
            state_dir=/usr/lib/sysimage/libdnf5
            set -- dnf
            if {{ [ -d "$state_dir" ] && [ ! -x "$state_dir" ]; }} ||
               {{ [ -e "$state_dir/packages.toml" ] && [ ! -r "$state_dir/packages.toml" ]; }}; then
                echo 'RUWAC: checking updates with sudo because DNF package state is protected.'
                set -- sudo dnf
            fi
            "$@" -q --refresh check-upgrade "--repo=$repo" "--setopt=$repo.skip_if_unavailable=0" $packages
            status=$?
            case $status in
                0) echo 'RUWAC: COPR package is current.'; return 0 ;;
                100) ;;
                *) echo "RUWAC: COPR upgrade query failed (DNF exit $status); no package was changed." >&2; return 2 ;;
            esac
            echo 'Updating RUWAC from Fedora COPR {copr} (sudo may ask for your password)'
            sudo dnf -y --refresh upgrade $repos $packages || return 2
            return 0
        fi
        echo 'Installing RUWAC from Fedora COPR {copr} (sudo may ask for your password)'
        packages=ruwac; rpm -q ruwac-desktop >/dev/null 2>&1 && packages='ruwac ruwac-desktop'
        if rpm -q ruwac >/dev/null 2>&1; then
            sudo dnf -y --refresh upgrade $repos $packages &&
            {{ grep -qsF '"kind":"distribution"' /usr/share/ruwac/rpm-installation.json ||
               sudo dnf -y reinstall $repos $packages; }} || return 2
        else sudo dnf -y --refresh install $repos ruwac || return 2; fi
        grep -qsF '"kind":"distribution"' /usr/share/ruwac/rpm-installation.json || {{ echo 'RUWAC: distribution installation marker missing; refusing a parallel per-user install.' >&2; return 2; }}
        /usr/bin/ruwac update >/dev/null 2>&1
        return 0
    }}"#,
        copr = COPR_PROJECT,
        owner = COPR_PROJECT.split('/').next().unwrap_or_default(),
        name = COPR_PROJECT.split('/').nth(1).unwrap_or_default()
    )
}
fn install_ruwac_command(binary: &str) -> String {
    let copr = copr_function();
    let deps = "missing=''; command -v python3 >/dev/null 2>&1 || missing=\"$missing python3\"; \
                command -v gh >/dev/null 2>&1 || missing=\"$missing gh\"; \
                if [ -n \"$missing\" ]; then \
                  if command -v dnf >/dev/null 2>&1; then \
                    echo \"Installing RUWAC dependencies:$missing (sudo may ask for your password)\"; \
                    sudo dnf install -y $missing || { echo 'Dependency installation failed; RUWAC was not installed.'; exit 1; }; \
                  else echo \"Install$missing with your package manager, then retry.\"; exit 1; fi; \
                fi";
    format!(
        "{copr}; copr_ruwac; status=$?; [ $status = 0 ] && exit 0; [ $status = 1 ] || exit $status; {deps}; python3 -c {} --remote-cli {} --bootstrap --headless --prebuilt",
        quote(include_str!("../../../scripts/update-user.py")),
        quote(binary)
    )
}

fn update_then_launch(update: &str, launch: &str) -> String {
    // An unavailable release service must not prevent attaching with the
    // installed CLI. Run installation in a subshell: dependency failures may
    // exit it. The launcher still validates/requires the selected executable.
    format!(
        "( {update} ) || echo 'RUWAC update check/install failed; trying the installed CLI. Review the update diagnostic above.'; {launch}"
    )
}

fn ssh_command(profile: &profiles::Profile, command: String) -> Result<Vec<String>, String> {
    let mut argv = profiles::ssh_argv(profile)?;
    let position = argv
        .iter()
        .position(|s| s == "--")
        .ok_or("Invalid SSH command")?;
    argv.splice(
        position..position,
        [
            "-tt".into(),
            "-o".into(),
            "ForwardAgent=no".into(),
            "-o".into(),
            "ClearAllForwardings=yes".into(),
        ],
    );
    argv.push(command);
    Ok(argv)
}
pub(crate) fn argv(
    profile: &profiles::Profile,
    agent: u32,
    binary: &str,
    socket: &str,
) -> Result<Vec<String>, String> {
    launch_argv(profile, agent, binary, socket, None)
}

pub(crate) fn launch_argv(
    profile: &profiles::Profile,
    agent: u32,
    binary: &str,
    socket: &str,
    voice_id: Option<&str>,
) -> Result<Vec<String>, String> {
    if voice_id.is_some()
        && (!matches!(agent, 0 | 1)
            || !matches!(profile.preferences.agent_backend.as_str(), "" | "ruwac"))
    {
        return Err("Audio sharing requires Codex or Claude Code with the RUWAC backend".into());
    }
    if profile.protocol != "SSH"
        || (!profile.preferences.gateway.is_empty()
            && profile.preferences.ssh_jump_alias.is_empty())
    {
        return Err("Choose an SSH endpoint with a direct route or an explicit jump alias for the Linux account".into());
    }
    if binary.is_empty()
        || [binary, socket]
            .iter()
            .any(|v| v.len() > 512 || v.chars().any(char::is_control))
    {
        return Err("Invalid remote RUWAC executable or socket".into());
    }
    if agent == 4 {
        // One explicitly chosen key: the confirmation names exactly what is
        // installed (ssh-copy-id would otherwise add every agent identity).
        let key = &profile.preferences.identity_file;
        if key.is_empty() || key.starts_with('-') || key.chars().any(char::is_control) {
            return Err(
                "Choose and save an SSH identity file before authorizing its public key".into(),
            );
        }
        let base = profiles::ssh_argv(profile)?;
        let mut command = vec![
            "ssh-copy-id".into(),
            "-o".into(),
            "ForwardAgent=no".into(),
            "-o".into(),
            "ClearAllForwardings=yes".into(),
        ];
        let mut i = 1;
        while i < base.len() {
            if base[i] == "--" {
                command.push("--".into());
                command.extend_from_slice(&base[i + 1..]);
                break;
            }
            let option = &base[i];
            let value = &base[i + 1];
            match option.as_str() {
                "-i" => command.extend([
                    "-i".into(),
                    if key.ends_with(".pub") {
                        key.clone()
                    } else {
                        format!("{key}.pub")
                    },
                ]),
                "-l" => command.extend(["-o".into(), format!("User={value}")]),
                _ => command.extend([option.clone(), value.clone()]),
            }
            i += 2;
        }
        return Ok(command);
    }
    if agent == 2 {
        return ssh_command(profile, install_ruwac_command(binary));
    }
    let (name, default) = agent_command(agent)?;
    let configured = if agent == 0 {
        &profile.preferences.codex_command
    } else if agent == 1 {
        &profile.preferences.claude_command
    } else {
        &profile.preferences.kimi_command
    };
    let command = if configured.is_empty() {
        default
    } else {
        configured.as_str()
    };
    if command.len() > 1024 || command.chars().any(char::is_control) {
        return Err(
            "Invalid agent command; keep credentials in the remote agent's own login store".into(),
        );
    }
    // Older hosts and custom commands retain the original launch. Probe only
    // inside the dedicated voice session, after its private settings exist.
    let adapted;
    let command = if voice_id.is_some() && agent == 0 && command == default && binary == "ruwac" {
        adapted = format!(
            "if ruwac codex-voice --check >/dev/null 2>&1; then ruwac codex-voice; else {default}; fi"
        );
        adapted.as_str()
    } else {
        command
    };
    let installed;
    let command = if profile.preferences.agent_install_missing {
        installed = format!(
            "python3 -c {} {} {}",
            quote(include_str!("../../../scripts/agent-bootstrap.py")),
            quote(name),
            quote(command)
        );
        installed.as_str()
    } else {
        command
    };
    match profile.preferences.agent_backend.as_str() {
        "" | "ruwac" => (),
        "tmux" => {
            return ssh_command(
                profile,
                format!(
                    "exec tmux new-session -A -s {} bash -lic {}",
                    quote(name),
                    quote(command)
                ),
            );
        }
        "screen" => {
            return ssh_command(
                profile,
                format!(
                    "exec screen -xRR -S {} bash -lic {}",
                    quote(name),
                    quote(command)
                ),
            );
        }
        "direct" => return ssh_command(profile, format!("exec bash -lic {}", quote(command))),
        _ => return Err("Unknown remote session backend".into()),
    }
    let mut script = format!(
        "python3 -c {} {} {} {} {} {} {}",
        quote(include_str!("../../../scripts/remote-agent.py")),
        quote(binary),
        quote(socket),
        quote(name),
        quote(command),
        quote(if voice_id.is_some() {
            ""
        } else {
            &profile.preferences.agent_session
        }),
        quote(env!("CARGO_PKG_VERSION"))
    );
    if let Some(voice_id) = voice_id {
        script.push(' ');
        script.push_str(&quote(voice_id));
    }
    // Always check verified releases when automatic installation is enabled.
    // Existence alone does not establish that the installed CLI is current.
    let script = if profile.preferences.ruwac_install_missing {
        update_then_launch(&install_ruwac_command(binary), &script)
    } else {
        script
    };
    ssh_command(profile, format!("bash -lc {}", quote(&script)))
}

/// Called only by explicit machine actions. No remote probe or agent starts on list refresh.
pub fn launch(
    parent: &impl IsA<gtk::Window>,
    profile: profiles::Profile,
    kind: u32,
    tabs: &adw::TabView,
    views: &Rc<RefCell<Vec<Rc<crate::view::View>>>>,
    socket: &PathBuf,
    broker: &crate::clipboard::Broker,
) {
    if kind == 2 || kind == 4 {
        let d = gtk::Dialog::builder()
            .title(if kind == 4 {
                "Authorize SSH public key"
            } else {
                "Install remote RUWAC CLI"
            })
            .transient_for(parent)
            .modal(true)
            .build();
        let text = if kind == 4 {
            format!(
                "Install your selected public key for {} at {} using SSH authentication. Verify the host key when prompted. The private key stays on this computer. This grants access for that key to the remote account.",
                profile.username, profile.server
            )
        } else {
            format!(
                "Install/update RUWAC for {} at {} using its saved SSH account and a verified prebuilt package. Python 3 and GitHub CLI dependencies may require sudo. Running sessions are preserved. No agent installation or login is performed.",
                profile.name, profile.server
            )
        };
        let info = gtk::Label::new(Some(&text));
        info.set_wrap(true);
        info.set_max_width_chars(64);
        d.content_area().append(&info);
        d.add_button("Cancel", gtk::ResponseType::Cancel);
        d.add_button(
            if kind == 4 {
                "Authorize public key"
            } else {
                "Install"
            },
            gtk::ResponseType::Accept,
        );
        let (t, v, s, b) = (tabs.clone(), views.clone(), socket.clone(), broker.clone());
        d.connect_response(move |d, r| {
            if r == gtk::ResponseType::Accept {
                open_terminal(profile.clone(), kind, &t, &v, &s, &b);
            }
            d.close();
        });
        d.present();
    } else {
        open_terminal(profile, kind, tabs, views, socket, broker);
    }
}
fn open_terminal(
    profile: profiles::Profile,
    kind: u32,
    tabs: &adw::TabView,
    views: &Rc<RefCell<Vec<Rc<crate::view::View>>>>,
    socket: &PathBuf,
    broker: &crate::clipboard::Broker,
) {
    let title = format!(
        "{} · {}",
        profile.name,
        if kind == 0 {
            "Codex"
        } else if kind == 1 {
            "Claude"
        } else if kind == 5 {
            "Kimi"
        } else if kind == 4 {
            "SSH authorization"
        } else {
            "RUWAC setup"
        }
    );
    let planned = argv(&profile, kind, "ruwac", "").map(|a| profiles::session_argv(&profile, a));
    let launch_argv = planned.clone().unwrap_or_default();
    let (tx, rx) = std::sync::mpsc::sync_channel(1);
    let sock = socket.clone();
    let name = title.clone();
    std::thread::spawn(move || {
        let result = (|| -> Result<serde_json::Value, String> {
            let argv = planned?;
            let mut rpc = Rpc::connect(&sock).map_err(|_| "Local daemon unavailable")?;
            rpc.call("session.create", json!({"name":name,"argv":argv}))
                .map_err(|_| "Unable to create SSH session".into())
        })();
        let _ = tx.send(result);
    });
    let (t, v, s, b) = (tabs.clone(), views.clone(), socket.clone(), broker.clone());
    let target = profile.clone();
    gtk::glib::timeout_add_local(Duration::from_millis(20), move || match rx.try_recv() {
        Ok(Ok(r)) => {
            if let Some(id) = r["session"].as_str() {
                if let Ok(recipe) = crate::launch_context::Recipe::agent(&target, kind, "ruwac", "")
                {
                    crate::launches::remember_remote(&r, &target, recipe, &title, &launch_argv);
                } else {
                    crate::launches::remember(id, &title, &launch_argv);
                }
                sessions::append(&t, &v, &s, &b, id, &title);
            }
            gtk::glib::ControlFlow::Break
        }
        Ok(Err(error)) => {
            let d = gtk::Window::builder()
                .title("Remote terminal unavailable")
                .default_width(420)
                .child(&gtk::Label::new(Some(&error)))
                .build();
            d.present();
            gtk::glib::ControlFlow::Break
        }
        Err(std::sync::mpsc::TryRecvError::Empty) => gtk::glib::ControlFlow::Continue,
        Err(_) => gtk::glib::ControlFlow::Break,
    });
}

pub fn button(
    parent: &impl IsA<gtk::Window>,
    inventory: profiles::InventoryReader,
    reader: profiles::ImageProfileReader,
    tabs: adw::TabView,
    views: Rc<RefCell<Vec<Rc<crate::view::View>>>>,
    local_socket: PathBuf,
    broker: crate::clipboard::Broker,
) -> gtk::Button {
    let button = gtk::Button::with_label("Open remote agent…");
    let parent = parent.as_ref().downgrade();
    button.connect_clicked(move |_| {
        let Some(parent) = parent.upgrade() else { return; };
        let dialog = gtk::Dialog::builder().title("Open remote agent").transient_for(&parent).modal(true).default_width(480).build();
        dialog.add_button("Cancel", gtk::ResponseType::Cancel);
        let open = dialog.add_button("Open", gtk::ResponseType::Accept);
        let body = gtk::Box::builder().orientation(gtk::Orientation::Vertical).spacing(8).margin_start(16).margin_end(16).margin_top(16).margin_bottom(16).build();
        let rows = inventory().unwrap_or_default().into_iter().filter(|r| r["protocol"] == "SSH" && r["configuration_valid"] == true).collect::<Vec<_>>();
        let names = rows.iter().map(|r| format!("{} / {} · {}",r["group"].as_str().unwrap_or(""),r["name"].as_str().unwrap_or(""),r["server"].as_str().unwrap_or(""))).collect::<Vec<_>>();
        let endpoint = gtk::DropDown::from_strings(&names.iter().map(String::as_str).collect::<Vec<_>>());
        endpoint.set_widget_name("agent-launch-profile");
        let agent = gtk::DropDown::from_strings(&["Codex (cx)", "Claude Code (cc)", "Kimi"]);
        agent.set_widget_name("agent-launch-agent");
        let backend=gtk::DropDown::from_strings(&["RUWAC","GNU Screen","tmux","Direct"]);backend.set_widget_name("agent-launch-backend");
        let command=gtk::Entry::builder().text("codex resume --all").build();command.set_widget_name("agent-launch-command");let cmd=command.clone();agent.connect_selected_notify(move|a|cmd.set_text(match a.selected(){0=>"codex resume --all",1=>"claude --resume",_=>"kimi --session"}));
        body.append(&gtk::Label::new(Some("Remote session backend")));body.append(&backend);body.append(&gtk::Label::new(Some("Command (no passwords)")));body.append(&command);
        let binary = gtk::Entry::builder().text("ruwac").build();
        binary.set_widget_name("agent-launch-binary");
        let socket = gtk::Entry::builder().placeholder_text("Leave empty for the remote user's default").build();
        socket.set_widget_name("agent-launch-socket");
        for (label, widget) in [("SSH machine / Linux account",endpoint.upcast_ref::<gtk::Widget>()),("Agent",agent.upcast_ref()),("Remote RUWAC executable",binary.upcast_ref()),("Remote daemon socket",socket.upcast_ref())] {
            let l=gtk::Label::new(Some(label));l.set_xalign(0.0);body.append(&l);body.append(widget);
        }
        let status=gtk::Label::new(Some(if rows.is_empty(){"Add an SSH endpoint first. RDP service credentials are separate from the Linux SSH account."}else{"Starts or reuses the remote RUWAC daemon and opens a persistent agent session. Requires RUWAC, Python 3 and the agent on the remote host. SSH uses your key or prompts in the terminal; no password is embedded in the command."}));status.set_wrap(true);body.append(&status);
        let voice = gtk::CheckButton::with_label("Enable audio controls in a separate agent session");
        voice.set_widget_name("agent-launch-voice");
        let toggle = voice.clone();
        let other_backend = backend.downgrade();
        agent.connect_selected_notify(move |agent| {
            toggle.set_sensitive(agent.selected() < 2 && other_backend.upgrade().is_some_and(|backend| backend.selected() == 0));
        });
        let toggle = voice.clone();
        let other_agent = agent.downgrade();
        backend.connect_selected_notify(move |backend| {
            toggle.set_sensitive(backend.selected() == 0 && other_agent.upgrade().is_some_and(|agent| agent.selected() < 2));
        });
        body.append(&voice);
        open.set_sensitive(!rows.is_empty());dialog.content_area().append(&body);
        let (tabs,views,local_socket,broker,reader)=(tabs.clone(),views.clone(),local_socket.clone(),broker.clone(),reader.clone());
        dialog.connect_response(move |d,response| {
            if response!=gtk::ResponseType::Accept { d.close();return; }
            let kind = [0, 1, 5][agent.selected() as usize];
            let voice_id = (voice.is_sensitive() && voice.is_active())
                .then(|| ruwac_protocol::id("voice"));
            let plan = (|| -> Result<_, String> {
                let id = rows.get(endpoint.selected() as usize).and_then(|row| row["id"].as_str())
                    .ok_or("Choose an SSH endpoint")?;
                let mut profile = reader(id)?;
                profile.preferences.agent_backend =
                    ["ruwac", "screen", "tmux", "direct"][backend.selected() as usize].into();
                match kind {
                    0 => profile.preferences.codex_command = command.text().into(),
                    1 => profile.preferences.claude_command = command.text().into(),
                    _ => profile.preferences.kimi_command = command.text().into(),
                }
                let mut recipe = crate::launch_context::Recipe::agent(&profile, kind, &binary.text(), &socket.text())
                    .map_err(|error| error.to_string())?;
                if let Some(id) = &voice_id {
                    recipe = recipe.with_voice(id.clone()).map_err(|error| error.to_string())?;
                }
                let argv = recipe.argv(&profile)?;
                if voice_id.is_some() && crate::ssh_transport::identity(&argv).is_none() {
                    return Err("Audio sharing requires an authenticated SSH control connection".into());
                }
                Ok((profile, argv, recipe))
            })();
            let (profile,argv,recipe)=match plan {Ok(a)=>a,Err(e)=>{status.set_text(&e);return;}};
            open.set_sensitive(false);status.set_text("Opening remote agent terminal…");
            let (tx,rx)=std::sync::mpsc::sync_channel(1);let socket=local_socket.clone();
            let launch_argv=argv.clone();
            std::thread::spawn(move || {let result=(||{let mut rpc=Rpc::connect(&socket)?;rpc.call("session.create",json!({"name":"Remote agent","argv":argv}))})();let _=tx.send(result);});
            let (tabs,views,socket,broker,dialog,status,open)=(tabs.clone(),views.clone(),local_socket.clone(),broker.clone(),d.downgrade(),status.clone(),open.clone());
            gtk::glib::timeout_add_local(Duration::from_millis(20),move ||match rx.try_recv(){
                Ok(Ok(reply)) => {
                    if let Some(id) = reply["session"].as_str() {
                        let title = match (voice_id.as_ref(), kind) {
                            (Some(_), 0) => "Codex · Audio",
                            (Some(_), 1) => "Claude Code · Audio",
                            _ => "Remote agent",
                        };
                        crate::launches::remember_remote(&reply, &profile, recipe.clone(), title, &launch_argv);
                        sessions::append(&tabs, &views, &socket, &broker, id, title);

                    }
                    if let Some(dialog) = dialog.upgrade() { dialog.close(); }
                    gtk::glib::ControlFlow::Break
                },
                Ok(Err(_))|Err(std::sync::mpsc::TryRecvError::Disconnected)=>{status.set_text("Could not create the local SSH terminal");open.set_sensitive(true);gtk::glib::ControlFlow::Break},
                Err(std::sync::mpsc::TryRecvError::Empty)=>gtk::glib::ControlFlow::Continue,
            });
        });
        dialog.present();
    });
    button
}

pub fn fixture(q: &serde_json::Value) -> serde_json::Value {
    let mut visible = false;
    let mut profiles = 0;
    for w in gtk::Window::list_toplevels() {
        if let Some(d) = w.downcast_ref::<gtk::Dialog>() {
            if d.title().as_deref() != Some("Open remote agent") {
                continue;
            }
            visible = d.is_visible();
            let mut child = d.content_area().first_child().and_then(|w| w.first_child());
            while let Some(w) = child {
                child = w.next_sibling();
                if w.widget_name() == "agent-launch-voice"
                    && q["operation"] == "set-audio"
                    && let (Some(toggle), Some(active)) =
                        (w.downcast_ref::<gtk::CheckButton>(), q["active"].as_bool())
                    && toggle.is_sensitive()
                {
                    toggle.set_active(active);
                }
                if w.widget_name() == "agent-launch-profile" {
                    profiles = w
                        .downcast_ref::<gtk::DropDown>()
                        .and_then(|d| d.model())
                        .map(|m| m.n_items())
                        .unwrap_or(0);
                }
            }
            match q["operation"].as_str() {
                Some("open") => d.response(gtk::ResponseType::Accept),
                Some("cancel") => d.response(gtk::ResponseType::Cancel),
                _ => {}
            }
        }
    }
    json!({"dialog_visible":visible,"SSH_profiles":profiles,"agents":["Codex (cx)","Claude Code (cc)","Kimi"],"starts_agent_on_cancel":false})
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{fs, os::unix::fs::PermissionsExt, process::Command};
    #[test]
    fn public_key_authorization_uses_saved_target_without_password_arguments() {
        let profile: profiles::Profile = serde_json::from_value(json!({"id":"endpoint_demo","machine_id":"machine_demo","name":"Demo","group":"Test","protocol":"SSH","server":"127.0.0.1:2222","username":"generated-user","secret_reference":"GENERATED-SECRET-REFERENCE","favorite":false,"last_used":0,"tags":[],"preferences":{"identity_file":"/tmp/generated key'file","known_hosts":"/tmp/generated hosts"}})).unwrap();
        let args = argv(&profile, 4, "ruwac", "").unwrap();
        assert_eq!(args[0], "ssh-copy-id");
        assert!(
            args.windows(2)
                .any(|pair| pair == ["-i", "/tmp/generated key'file.pub"])
        );
        assert!(args.windows(2).any(|pair| pair == ["-p", "2222"]));
        assert!(
            args.windows(2)
                .any(|pair| pair == ["-o", "User=generated-user"])
        );
        assert!(
            args.windows(2)
                .any(|pair| pair == ["-o", "StrictHostKeyChecking=ask"])
        );
        assert_eq!(&args[args.len() - 2..], &["--", "127.0.0.1"]);
        assert!(!args.join(" ").contains("GENERATED-SECRET-REFERENCE"));
        let mut missing = profile.clone();
        missing.preferences.identity_file.clear();
        assert!(argv(&missing, 4, "ruwac", "").is_err());
    }

    #[test]
    fn only_dedicated_default_codex_launches_probe_for_native_audio() {
        let mut profile: profiles::Profile = serde_json::from_value(json!({"id":"endpoint_demo","machine_id":"machine_demo","name":"Demo","group":"Test","protocol":"SSH","server":"127.0.0.1:2222","username":"generated-user","secret_reference":"GENERATED-SECRET-REF","favorite":false,"last_used":0,"tags":[]})).unwrap();
        let launch = |profile: &profiles::Profile, agent, voice| {
            launch_argv(profile, agent, "ruwac", "", voice)
                .unwrap()
                .pop()
                .unwrap()
                .contains("codex-voice --check")
        };
        let voice = Some("voice_0123456789abcdef0123456789abcdef");
        assert!(!launch(&profile, 0, None));
        assert!(!launch(&profile, 1, voice));
        assert!(launch(&profile, 0, voice));
        profile.preferences.codex_command = "codex --model generated".into();
        assert!(!launch(&profile, 0, voice));
    }

    #[test]
    fn remote_version_is_checked_and_updates_only_when_enabled() {
        let mut profile: profiles::Profile = serde_json::from_value(json!({"id":"endpoint_demo","machine_id":"machine_demo","name":"Demo","group":"Test","protocol":"SSH","server":"127.0.0.1:2222","username":"generated-user","secret_reference":"GENERATED-SECRET-REF","favorite":false,"last_used":0,"tags":[]})).unwrap();
        let plain = argv(&profile, 0, "ruwac", "").unwrap();
        assert!(!plain.last().unwrap().contains("--prebuilt"));
        profile.preferences.ruwac_install_missing = true;
        let install = argv(&profile, 0, "ruwac", "").unwrap();
        let command = install.last().unwrap();
        assert!(command.contains("--bootstrap --headless --prebuilt"));
        assert!(command.contains("command -v"));
        assert!(!command.contains("|| test -x"));
        assert!(plain.last().unwrap().contains(env!("CARGO_PKG_VERSION")));
    }
    #[test]
    fn fedora_machines_install_ruwac_from_copr_with_dnf() {
        let command = install_ruwac_command("ruwac");
        assert!(command.contains(&format!("copr enable {COPR_PROJECT}")));
        assert!(command.ends_with("--bootstrap --headless --prebuilt"));
        let fedora = fs::read_to_string("/etc/os-release")
            .is_ok_and(|text| text.lines().any(|line| line == "ID=fedora"));
        if !fedora {
            return;
        }
        // Without a distribution package: enable COPR and install with DNF.
        // The stubs never install anything, so the marker check fails and the
        // caller falls back to the per-user installer.
        let dir = std::env::temp_dir().join(format!("ruwac-copr-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let log = dir.join("calls");
        for (name, body) in [
            ("dnf", "echo fedora; echo updates; exit 0"),
            ("rpm", "exit 1"),
            ("sudo", "exit 0"),
        ] {
            let path = dir.join(name);
            fs::write(
                &path,
                format!(
                    "#!/bin/sh\necho \"{name} $*\" >> '{}'\n{body}\n",
                    log.display()
                ),
            )
            .unwrap();
            fs::set_permissions(&path, fs::Permissions::from_mode(0o755)).unwrap();
        }
        // Never the build machine's own RUWAC package: point the marker at the fixture.
        let script = copr_function().replace(
            "/usr/share/ruwac/rpm-installation.json",
            &dir.join("rpm-installation.json").display().to_string(),
        );
        let output = std::process::Command::new("bash")
            .arg("-c")
            .arg(format!("{script}; copr_ruwac; echo rc=$?"))
            .env("PATH", format!("{}:/usr/bin:/bin", dir.display()))
            .output()
            .unwrap();
        let calls = fs::read_to_string(&log).unwrap_or_default();
        fs::remove_dir_all(&dir).unwrap();
        assert!(
            String::from_utf8_lossy(&output.stdout).ends_with("rc=2\n"),
            "{output:?}"
        );
        assert!(
            calls.contains(&format!("sudo dnf -y copr enable {COPR_PROJECT}")),
            "{calls}"
        );
        // Only RUWAC's COPR and Fedora's official repositories are used, with
        // fresh metadata: third-party repositories' keys are never accepted
        // on the user's behalf.
        assert!(
            calls.contains(
                "sudo dnf -y --refresh install --repo=copr:copr.fedorainfracloud.org:zvegelj:apps --setopt=copr:copr.fedorainfracloud.org:zvegelj:apps.skip_if_unavailable=0 --repo=fedora --repo=updates ruwac"
            ),
            "{calls}"
        );
        assert!(!calls.contains("upgrade"), "{calls}");
    }
    #[test]
    fn provisioned_machines_never_block_agent_launch_on_package_checks() {
        let fedora = fs::read_to_string("/etc/os-release")
            .is_ok_and(|text| text.lines().any(|line| line == "ID=fedora"));
        if !fedora {
            return;
        }
        for (timer_enabled, legacy_enabled, expect_dnf_check) in [
            (true, false, false),
            (false, false, true),
            (true, true, true),
        ] {
            let dir = std::env::temp_dir().join(ruwac_protocol::id("copr_timer"));
            fs::create_dir_all(&dir).unwrap();
            let log = dir.join("calls");
            fs::write(
                dir.join("rpm-installation.json"),
                r#"{"kind":"distribution"}"#,
            )
            .unwrap();
            for (name, body) in [
                (
                    "dnf",
                    format!(
                        "echo fedora; echo updates; echo copr:copr.fedorainfracloud.org:zvegelj:apps; {}exit 0",
                        if legacy_enabled {
                            "echo copr:copr.fedorainfracloud.org:zvegelj:ruwac; "
                        } else {
                            ""
                        }
                    ),
                ),
                ("rpm", "exit 0".to_owned()),
                ("sudo", "exit 0".to_owned()),
                ("systemctl", format!("exit {}", u8::from(!timer_enabled))),
            ] {
                let path = dir.join(name);
                fs::write(
                    &path,
                    format!(
                        "#!/bin/sh\necho \"{name} $*\" >> '{}'\n{body}\n",
                        log.display()
                    ),
                )
                .unwrap();
                fs::set_permissions(&path, fs::Permissions::from_mode(0o755)).unwrap();
            }
            let script = copr_function().replace(
                "/usr/share/ruwac/rpm-installation.json",
                &dir.join("rpm-installation.json").display().to_string(),
            );
            let output = std::process::Command::new("bash")
                .arg("-c")
                .arg(format!("{script}; copr_ruwac; echo rc=$?"))
                .env("PATH", format!("{}:/usr/bin:/bin", dir.display()))
                .output()
                .unwrap();
            let calls = fs::read_to_string(&log).unwrap_or_default();
            fs::remove_dir_all(&dir).unwrap();
            let stdout = String::from_utf8_lossy(&output.stdout);
            assert!(stdout.ends_with("rc=0\n"), "{output:?}");
            // GNU grep 3.8+ warns about `\"` in a pattern; the launcher must stay silent.
            assert!(output.stderr.is_empty(), "{output:?}");
            assert_eq!(calls.contains("check-upgrade"), expect_dnf_check, "{calls}");
            assert!(!calls.contains("sudo"), "{calls}");
        }
    }
    #[test]
    fn copr_marker_checks_are_fixed_strings_without_stray_escapes() {
        let script = copr_function();
        assert!(!script.contains("\\\""), "{script}");
        assert_eq!(
            script
                .matches(
                    r#"grep -qsF '"kind":"distribution"' /usr/share/ruwac/rpm-installation.json"#
                )
                .count(),
            3
        );
    }
    #[test]
    fn packaged_cli_wins_over_a_stale_per_user_copy() {
        let dir = std::env::temp_dir().join(ruwac_protocol::id("cli_select"));
        let (home_bin, system) = (dir.join("home/.local/bin"), dir.join("usr-bin-ruwac"));
        fs::create_dir_all(&home_bin).unwrap();
        for path in [home_bin.join("ruwac"), system.clone()] {
            fs::write(&path, "#!/bin/sh\n").unwrap();
            fs::set_permissions(&path, fs::Permissions::from_mode(0o755)).unwrap();
        }
        let marker = dir.join("rpm-installation.json");
        let select = |kind: &str| {
            fs::write(&marker, format!(r#"{{"kind":"{kind}"}}"#)).unwrap();
            let probe = format!(
                "import sys,types\nm=types.ModuleType('remote_agent')\nexec(compile(sys.stdin.read(),'remote-agent.py','exec'),m.__dict__)\n\
                 m.SYSTEM_RUWAC={:?}\nm.DISTRIBUTION_MARKER={:?}\nprint(m.select_executable('ruwac'))\nprint(m.select_executable('/explicit/ruwac'))",
                system.display().to_string(),
                marker.display().to_string()
            );
            let mut child = Command::new("python3")
                .args(["-I", "-c", &probe])
                .env("PATH", format!("{}:/usr/bin:/bin", home_bin.display()))
                .env("HOME", dir.join("home"))
                .stdin(std::process::Stdio::piped())
                .stdout(std::process::Stdio::piped())
                .spawn()
                .unwrap();
            use std::io::Write;
            child
                .stdin
                .take()
                .unwrap()
                .write_all(include_str!("../../../scripts/remote-agent.py").as_bytes())
                .unwrap();
            let out = child.wait_with_output().unwrap();
            assert!(out.status.success(), "{out:?}");
            String::from_utf8(out.stdout).unwrap()
        };
        // A distribution install is canonical even though ~/.local/bin is first on PATH.
        assert_eq!(
            select("distribution"),
            format!("{}\nNone\n", system.display())
        );
        // Without the marker (per-user install), PATH order is kept.
        assert_eq!(
            select("user"),
            format!("{}\nNone\n", home_bin.join("ruwac").display())
        );
        fs::remove_dir_all(&dir).unwrap();
    }
    #[test]
    fn defaults_open_resume_pickers_without_a_prompt() {
        assert_eq!(agent_command(0).unwrap(), ("codex", "codex resume --all"));
        assert_eq!(agent_command(1).unwrap(), ("claude", "claude --resume"));
        assert_eq!(agent_command(5).unwrap(), ("kimi", "kimi --session"));
    }

    #[test]
    fn bootstrap_survives_shell_quoting_and_detaches_without_agent_input() {
        let root = std::env::temp_dir().join(ruwac_protocol::id("launch"));
        fs::create_dir(&root).unwrap();
        fs::set_permissions(&root, fs::Permissions::from_mode(0o700)).unwrap();
        let binary = root.join("remote ' executable");
        let receipt = root.join("receipt.json");
        // A disposable remote CLI process verifies the real shell/Python
        // boundary. It never starts Codex, Claude or an owner daemon.
        fs::write(&binary,format!("#!/usr/bin/python3\nimport json,sys\nfrom pathlib import Path\na=sys.argv\nif '--version' in a:print('RUWAC 0.0.1')\nif 'session.list' in a:\n print(json.dumps({{'result':[]}}))\nif 'session.create' in a:\n Path({:?}).write_text(a[a.index('--params')+1])\n print(json.dumps({{'result':{{'session':'session_generated'}}}}))\n",receipt.to_str().unwrap())).unwrap();
        fs::set_permissions(&binary, fs::Permissions::from_mode(0o700)).unwrap();
        let p = profiles::Profile {
            id: "endpoint_generated".into(),
            machine_id: "machine_generated".into(),
            name: "Generated".into(),
            group: String::new(),
            protocol: "SSH".into(),
            server: "127.0.0.1:22".into(),
            username: "fixture".into(),
            secret_reference: "private-reference-never-in-argv".into(),
            favorite: false,
            last_used: 0,
            tags: vec![],
            preferences: Default::default(),
            inherit: false,
            inherit_credential: false,
            inherit_connection: false,
        };
        for agent in [0, 1] {
            let args = argv(
                &p,
                agent,
                binary.to_str().unwrap(),
                root.join("socket ' quote").to_str().unwrap(),
            )
            .unwrap();
            assert!(!args.join(" ").contains(&p.secret_reference));
            let output = Command::new("bash")
                .arg("-c")
                .arg(args.last().unwrap())
                .output()
                .unwrap();
            assert!(output.status.success(), "bootstrap process failed");
            let params: serde_json::Value =
                serde_json::from_slice(&fs::read(&receipt).unwrap()).unwrap();
            assert_eq!(params["argv"][0], "bash");
            assert_eq!(params["argv"][1], "-lic");
            assert_eq!(params["name"], if agent == 0 { "codex" } else { "claude" });
            let stdout = String::from_utf8_lossy(&output.stdout);
            assert!(stdout.contains("Remote RUWAC 0.0.1:"));
            assert!(stdout.contains("Remote CLI is older than this GUI"));
            assert!(stdout.contains("Closing this view detaches"));
            // Exercise the real shell/launcher boundary after an updater exits
            // its subshell. No network, real agent or owner daemon is used.
            let unavailable = update_then_launch("exit 1", args.last().unwrap());
            let resumed = Command::new("bash")
                .args(["-c", &unavailable])
                .output()
                .unwrap();
            assert!(resumed.status.success());
            assert!(
                String::from_utf8_lossy(&resumed.stdout)
                    .contains("RUWAC update check/install failed")
            );
            let absent_args =
                argv(&p, agent, root.join("absent-cli").to_str().unwrap(), "").unwrap();
            let absent = update_then_launch("exit 1", absent_args.last().unwrap());
            let prior = fs::read(&receipt).unwrap();
            let refused = Command::new("bash").args(["-c", &absent]).output().unwrap();
            assert!(!refused.status.success());
            assert!(String::from_utf8_lossy(&refused.stderr).contains("Install the RUWAC CLI"));
            assert_eq!(fs::read(&receipt).unwrap(), prior);
        }
        let mut custom = p.clone();
        custom.preferences.codex_command = "printf '%s' 'generated command with spaces'".into();
        for backend in ["screen", "tmux", "direct"] {
            custom.preferences.agent_backend = backend.into();
            let args = argv(&custom, 0, "ruwac", "").unwrap();
            assert!(!args.join(" ").contains(&custom.secret_reference));
            if backend == "direct" {
                let output = Command::new("bash")
                    .args(["-c", args.last().unwrap()])
                    .output()
                    .unwrap();
                assert!(output.status.success());
                assert_eq!(
                    String::from_utf8_lossy(&output.stdout),
                    "generated command with spaces"
                );
            } else {
                let script = &args[args.len() - 1];
                assert!(script.starts_with(&format!("exec {backend} ")));
                assert!(script.contains("codex"));
                assert!(script.contains("bash -lic"));
            }
        }
        custom.preferences.agent_backend = "unknown".into();
        assert!(argv(&custom, 0, "ruwac", "").is_err());
        let install = argv(&p, 2, "ruwac", "").unwrap();
        assert!(
            install
                .last()
                .unwrap()
                .ends_with("--bootstrap --headless --prebuilt")
        );
        assert!(!install.join(" ").contains(&p.secret_reference));
        let mut rdp = p.clone();
        rdp.protocol = "RDP".into();
        assert!(argv(&rdp, 0, "ruwac", "").is_err());
        fs::remove_dir_all(root).unwrap();
    }
}
