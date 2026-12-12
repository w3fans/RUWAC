RUWAC v0.6.16

- Corrected stale text on middle-click in nested RUWAC when the Wayland PRIMARY owner is slow. An outer RUWAC terminal that acknowledges the clipboard request now lets the nested client wait for the current selection. If that read fails or times out, the client sends no text.
- Linux release acceptance now checks the delayed case through a real Wayland middle-click with exact byte verification and an independent inactive terminal.
