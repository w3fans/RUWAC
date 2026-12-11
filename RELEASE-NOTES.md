RUWAC v0.6.14

- Ctrl+V attaches clipboard images to the selected supported local agent or saved SSH terminal without pressing Enter.
- Ctrl+Shift+V explicitly pastes from the desktop clipboard. Ordinary terminals still receive literal Ctrl+V.
- Linux clipboard transport was tested on GNOME Wayland with generated provider receivers and authenticated SSH.
- Includes security updates for serde_json and P-521 dependencies.
