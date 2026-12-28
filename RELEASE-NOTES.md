RUWAC v0.6.31

- RUWAC now writes far less to disk. Automatic saves store only the terminals that changed instead of rewriting all history every two seconds. With 20 full terminals and one of them printing, writes fell from about 6 MB/s to 0.01 MB/s.
- The terminal status bar and the desktop now warn you while history cannot be saved. Previously only ruwac health showed this.
- Pasting an image into Claude Code now works when it shows its effort level at the right of the mode line.
- Saved history stays readable by earlier versions. After a crash, an earlier version may miss up to the last five minutes.
- Running engines keep their current behavior until you restart them. New engines use the changes immediately.
