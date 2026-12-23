//! Per-user engine sockets. A direct login has XDG_RUNTIME_DIR; `su - USER`
//! normally does not, so the same user can have engines in either place.
use std::path::{Path, PathBuf};

/// This environment's default socket first, then the one that the same user's
/// other kind of login uses. A custom runtime directory stays isolated.
pub fn default_sockets(uid: u32) -> Vec<PathBuf> {
    sockets(std::env::var("XDG_RUNTIME_DIR").ok().as_deref(), uid)
}

fn sockets(runtime: Option<&str>, uid: u32) -> Vec<PathBuf> {
    let login = format!("/run/user/{uid}");
    let fallback = PathBuf::from(format!("/tmp/ruwac-{uid}/control.sock"));
    let within = |runtime: &str| Path::new(runtime).join("ruwac/control.sock");
    match runtime {
        None => vec![fallback, within(&login)],
        Some(runtime) if Path::new(runtime) == Path::new(&login) => {
            vec![within(runtime), fallback]
        }
        Some(runtime) => vec![within(runtime)],
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn both_kinds_of_login_know_the_same_sockets() {
        let login = format!("/run/user/{}", 1000);
        let mut direct = sockets(Some(&login), 1000);
        let su = sockets(None, 1000);
        assert_eq!(direct[0], Path::new(&login).join("ruwac/control.sock"));
        assert_eq!(su[0], Path::new("/tmp/ruwac-1000/control.sock"));
        direct.reverse();
        assert_eq!(direct, su);
    }

    #[test]
    fn custom_runtime_directories_stay_isolated() {
        assert_eq!(
            sockets(Some("/tmp/fixture"), 1000),
            [Path::new("/tmp/fixture/ruwac/control.sock")]
        );
    }
}
