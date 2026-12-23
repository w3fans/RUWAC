RUWAC v0.6.29

- Unusual program output could put unlimited zero-width characters in one terminal cell. That stopped history from being saved for every session, blocked a normal engine stop and prevented attaching to the affected session. Each cell now keeps up to 64 of these characters. Ordinary accents and emoji sequences are unchanged.
- If one terminal still cannot be saved, its last saved history is kept, other terminals are saved and the error names the affected terminal.
- The engine no longer exits when it temporarily cannot accept a new client, for example when it runs out of file descriptors. Running terminals and connected clients continue, and new clients can connect once the shortage ends.
- These are engine fixes. An engine that is already running keeps its earlier behavior until you restart it, which ends the programs it is running.
