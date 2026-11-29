RUWAC v0.4.85 — Ctrl+S no longer freezes panes; tabs 11 to 20; drag selection past the edge

Ctrl+S in a RUWAC pane now reaches the program (in bash: forward history
search) instead of freezing the pane until Ctrl+Q. New panes start with
XON/XOFF flow control off; `stty ixon` turns it back on. Panes that were
already running keep their setting, and `stty -ixon` fixes one.

Tabs 11 to 20 are numbered 11, 22, 33 … 99, 00. Press the same Alt+digit
twice quickly to reach them: tab 11 is Alt+1 twice, tab 12 is Alt+2 twice,
tab 20 is Alt+0 twice. A single Alt+digit still selects tabs 1 to 10.

Dragging a selection above or below a RUWAC window keeps selecting into
history, also in a nested RUWAC session, and releasing the button outside the
window completes the selection.

Ctrl+V goes to the focused application. In a RUWAC terminal, use
Ctrl+Shift+V for desktop clipboard paste. Ctrl+click opens a web link or an
existing local file. Alt+M and Alt+digits remain host shortcuts. A second
physical tap of the same Alt+digit works across tab focus changes.

The desktop uses URL parser 2.5.9 to address RUSTSEC-2026-0592.

Verification covers headless and desktop unit tests, real-PTY flow-control,
nested mouse and session suites, and isolated GTK sessions in which the
published 0.4.83 fails the new edge-drag and Ctrl+S checks. The desktop RSA
advisory remains visible.

Update a Fedora machine with:

    sudo dnf upgrade --refresh ruwac ruwac-desktop

Reopen the GUI to load the new client; running engines and terminals are kept.
