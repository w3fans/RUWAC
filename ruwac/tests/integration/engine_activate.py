#!/usr/bin/env python3
"""Exercise explicit engine activation with a live older engine and a recorded SSH command."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from spike import Client, eventually


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--legacy", required=True, type=Path)
    args = parser.parse_args()
    binary, legacy = args.binary.resolve(), args.legacy.resolve()
    with tempfile.TemporaryDirectory(prefix="ra-") as directory:
        root = Path(directory)
        runtime = root / "run"
        state = root / "state"
        socket = runtime / "ruwac" / "control.sock"
        socket.parent.mkdir(mode=0o700, parents=True)
        runtime.chmod(0o700)
        state.mkdir(mode=0o700)
        env = {key: value for key, value in os.environ.items()
               if key not in {"RUWAC_SOCKET", "RUWAC_STATE_FILE", "RUWAC_SESSION", "RUWAC_PANE"}}
        env.update(HOME=str(root), XDG_RUNTIME_DIR=str(runtime), XDG_STATE_HOME=str(state))

        def cli(*command, environment=env, check=True):
            return subprocess.run([binary, *command], env=environment, capture_output=True,
                                  text=True, timeout=15, check=check)

        with (root / "old.log").open("w") as log:
            old = subprocess.Popen([legacy, "--socket", socket, "serve"], env=env,
                                   stdout=log, stderr=subprocess.STDOUT)
        try:
            eventually(socket.exists, 10)
            with Client(socket) as client:
                session = client.call("session.create", {
                    "name": "retained work", "argv": ["/bin/sleep", "60"],
                })
                panes = client.call("pane.list", {"session": session["session"]})
                assert len(panes) == 1 and panes[0]["pid"] > 0
                inside = dict(env, RUWAC_SOCKET=str(socket))

                refused = cli("--socket", socket, "engine", "activate", environment=inside, check=False)
                assert refused.returncode != 0 and "omit --socket" in refused.stderr
                assert not list(socket.parent.glob("engine-*.sock"))
                result = json.loads(cli("engine", "activate", "--json", environment=inside).stdout)["result"]
                active = result["socket"]
                assert result["matches_installed"] and active != str(socket)
                assert result["machine"]["route_for_new_sessions"] == active

                shim = root / "ssh"
                record = root / "ssh.json"
                shim.write_text(
                    "#!/usr/bin/python3\nimport json, os, sys\nfrom pathlib import Path\n"
                    "Path(os.environ['SSH_FIXTURE_RECORD']).write_text(json.dumps(sys.argv[1:]))\n"
                    "os.execv('/bin/sh', ['sh', '-c', sys.argv[-1]])\n"
                )
                shim.chmod(0o700)
                remote = dict(env, PATH=str(root) + os.pathsep + env["PATH"],
                              SSH_FIXTURE_RECORD=str(record))
                observed = json.loads(cli("--host", "fixture", "--remote-binary", binary,
                                          "engine", "activate", environment=remote).stdout)["result"]
                argv = json.loads(record.read_text())
                assert observed["socket"] == active and not observed["start_requested"]
                assert "StrictHostKeyChecking=yes" in argv and "ForwardAgent=no" in argv
                assert old.poll() is None
                assert client.call("pane.list", {"session": session["session"]}) == panes
        finally:
            for endpoint in socket.parent.glob("*.sock"):
                if endpoint != socket and not endpoint.name.startswith("engine-"):
                    continue
                try:
                    with Client(endpoint) as client:
                        client.call("daemon.stop")
                except (FileNotFoundError, ConnectionRefusedError):
                    pass
            if old.poll() is None:
                old.terminate()
            old.wait(timeout=10)
            eventually(lambda: not list(socket.parent.glob("engine-*.sock")), 10)
    print("PASS: explicit endpoint refusal, local and SSH activation, and original PTY continuity")


if __name__ == "__main__":
    main()
