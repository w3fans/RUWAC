#!/usr/bin/env python3
"""Exercise ordinary GUI recovery and shell exit in a disposable GTK display."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from spike import Client, eventually

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--binary", required=True)
parser.add_argument("--gui", required=True)
parser.add_argument("--evidence", required=True)
args = parser.parse_args()
root = Path(tempfile.mkdtemp(prefix="exit-", dir=args.evidence))
env = {k: v for k, v in os.environ.items() if not k.startswith("RUWAC_")}
for key in ("HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
    (root / key).mkdir(mode=0o700)
    env[key] = str(root / key)
env.update(SHELL="/bin/bash", GTK_A11Y="none")
sock = root / "control.sock"
children = []


def start(binary, name, *options):
    with (root / (name + ".log")).open("wb") as log:
        process = subprocess.Popen([binary, "--socket", sock, *options], env=env,
                                   stdout=log, stderr=subprocess.STDOUT)
    children.append(process)
    return process


def rpc(method, **params):
    with Client(sock) as client:
        return client.call(method, params)


def shells():
    return {row["id"]: [p["pid"] for p in rpc("pane.list", session=row["id"])]
            for row in rpc("session.list")}


def launch(name, tabs):
    folder = root / name
    folder.mkdir(mode=0o700)
    gui = start(args.gui, name, "--fixture-dir", folder)
    seq = 0

    def command(action, **params):
        nonlocal seq
        seq += 1
        tmp = folder / "request.tmp"
        tmp.write_text(json.dumps(dict(seq=seq, action=action, **params)))
        tmp.replace(folder / "gui-request.json")

        def response():
            reply = json.loads((folder / "gui-response.json").read_text())
            if reply["seq"] == seq:
                return [reply["result"]]

        return eventually(response, 12)[0]

    assert command("inspect")["tabs"] == tabs
    command("tab-select", tab=0)
    eventually(lambda: command("inspect").get("target"))
    return gui, command


def exit_shell(command, view):
    for key in ("e", "x", "i", "t", "Return"):
        command("key", view=view, key=key)


try:
    daemon = start(args.binary, "daemon", "serve")
    eventually(sock.is_socket)
    gui, command = launch("initial", 1)
    original = shells()
    assert command("new-terminal")["clicked"]
    eventually(lambda: command("inspect", view=1).get("target"))
    before = shells()
    assert len(before) == 2
    command("workspace-close")
    assert gui.wait(10) == 0
    gui, command = launch("restored", 2)
    assert shells() == before
    command("tab-select", tab=1)
    eventually(lambda: command("inspect", view=1).get("target"))
    exit_shell(command, 1)
    eventually(lambda: command("inspect")["tabs"] == 1)
    assert shells() == original
    eventually(lambda: command("inspect", view=0).get("target"))
    exit_shell(command, 0)
    assert gui.wait(10) == 0
    assert not shells()
    gui, command = launch("fresh", 1)
    assert len(shells()) == 1 and not (before.keys() & shells().keys())
    # Add a second daemon window to the same detached session. Exiting one
    # shell must switch to the live peer. Exiting both must leave no dead row.
    session, = shells()
    command("workspace-close")
    assert gui.wait(10) == 0
    rpc("window.create", session=session, argv=["/bin/bash", "-l"])
    gui, command = launch("windows", 1)
    first = command("inspect")["target"]
    exit_shell(command, 0)
    eventually(lambda: command("inspect").get("target") not in ("", first, None))
    assert list(shells()) == [session]
    exit_shell(command, 0)
    assert gui.wait(10) == 0
    assert not shells()
    gui, command = launch("before-disable", 1)
    fresh = shells()
    command("workspace-close")
    assert gui.wait(10) == 0
    settings = root / "XDG_CONFIG_HOME/RUWAC/ui.json"
    with settings.open("w") as file:
        os.fchmod(file.fileno(), 0o600)
        json.dump(dict(schema=3, width=260, pinned=False, restore_workspace=False), file)
    gui, command = launch("disabled", 1)
    assert len(shells()) == 2 and fresh.items() <= shells().items()
    command("workspace-close")
    assert gui.wait(10) == 0 and daemon.poll() is None
    print("PASS workspace restore, explicit shell exit, opt-out and process preservation")
finally:
    for child in reversed(children):
        if child.poll() is None:
            child.terminate()
            child.wait(10)
