#!/usr/bin/env python3
"""Verify the workspace frame-ready event for a negotiated RDP framebuffer."""

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import tempfile

from spike import Client, eventually


def stop(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)


def run(args):
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", "/run/user")).resolve()
    display = (runtime / os.environ.get("WAYLAND_DISPLAY", "wayland-0")).resolve()
    if (os.environ.get("GDK_BACKEND") != "wayland"
            or not runtime.is_relative_to(args.evidence.resolve())
            or not display.is_relative_to(runtime)
            or not display.is_socket()):
        raise RuntimeError("Run on an owned Wayland display inside the evidence directory")
    root = Path(tempfile.mkdtemp(prefix="frame-events-", dir=args.evidence))
    env = {
        **os.environ,
        "HOME": str(root / "home"),
        "XDG_CONFIG_HOME": str(root / "config"),
        "XDG_DATA_HOME": str(root / "data"),
        "XDG_CACHE_HOME": str(root / "cache"),
        "GTK_A11Y": "none",
        "GSETTINGS_BACKEND": "memory",
    }
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
        Path(env[key]).mkdir(mode=0o700)
    control = root / "control.sock"
    ipc = control.with_suffix(".gui.sock")
    request_path = root / "gui-request.json"
    response_path = root / "gui-response.json"
    sequence = 0

    def command(action, **params):
        nonlocal sequence
        sequence += 1
        pending = request_path.with_suffix(".tmp")
        pending.write_text(json.dumps({"seq": sequence, "action": action, **params}))
        pending.replace(request_path)

        def result():
            response = json.loads(response_path.read_text())
            return response["result"] if response["seq"] == sequence else None

        return eventually(result, 10)

    with ExitStack() as stack:
        def start(name, argv, process_env=env):
            log = stack.enter_context((root / (name + ".log")).open("wb"))
            child = subprocess.Popen(argv, env=process_env, stdout=log, stderr=subprocess.STDOUT)
            stack.callback(stop, child)

        key = root / "key.pem"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-subj", "/CN=RUWAC-local-fixture", "-addext", "subjectAltName=IP:127.0.0.1",
             "-keyout", key, "-out", root / "cert.pem"],
            env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
        )
        key.chmod(0o600)
        start("peer", [args.server, root], {**env, "RUWAC_FIXTURE_HONOR_CLIENT_SIZE": "1"})
        ready = root / "server-ready.json"
        eventually(ready.is_file, 10)
        port = json.loads(ready.read_text())["ports"][0]
        start("engine", [args.binary, "--socket", control, "serve"])
        eventually(control.exists, 10)
        start("gui", [args.gui, "--socket", control, "--fixture-dir", root])
        command("inspect")
        eventually(ipc.exists, 10)
        with Client(ipc) as client:
            subscription = client.call("workspace.events.subscribe", {"types": ["rdp"]})
        command("rdp-open", port=port)
        size = [1280, 720]
        eventually(lambda: command("rdp-inspect", rdp=0)["size"] == size, 20)
        print("Decoded framebuffer at 1280×720", flush=True)

        cursor = subscription["cursor"]

        def first_frame_event():
            nonlocal cursor
            with Client(ipc) as client:
                polled = client.call("workspace.events.poll", {
                    "subscription": subscription["subscription"], "after": cursor, "limit": 50,
                })
            cursor = polled["cursor"]
            return next((event for event in polled["events"]
                         if event["kind"] == "rdp" and event["data"]["phase"] == "connected"
                         and event["data"]["frame_available"]), None)

        event = eventually(first_frame_event, 10)
        receipt = {"id": "RDP-NEGOTIATED-FRAME-EVENT", "PASS": True, "size": size, "event": event}
        (root / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(json.dumps(receipt))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "gui", "server", "evidence"):
        parser.add_argument("--" + name, type=Path, required=True)
    run(parser.parse_args())
