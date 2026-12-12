#!/usr/bin/env python3
"""Shared mobile PCM adapter for a Linux RUWAC voice launch."""

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import runpy
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid


HEADER = b"RUWAC-PCM/1 s16le 16000 1\n"
CAPABILITY = b"RUWAC-PCM/1 available\n"
FORMAT = ("--raw", "--format=s16le", "--rate=16000", "--channels=1", "--latency-msec=100")
CHUNK = 2048
BUFFER_LIMIT = 8192
STALL_SECONDS = 3
TARGET_CHECK_SECONDS = 1


class VoiceClosed(Exception):
    pass


class ReviewedLaunch:
    def __init__(self, executable, socket, voice_id, endpoint, target):
        self.command = [str(executable), "--socket", str(socket), "rpc", "job.query", "--params",
                        json.dumps({"pane": target["pane"]})]
        self.probe = [str(executable), "--socket", str(socket), "rpc", "agent.probe", "--params",
                      json.dumps({"pane": target["pane"]})]
        self.socket = Path(socket)
        self.voice_id = voice_id
        self.target = target
        self.audio_environment = {
            b"PULSE_SERVER": os.fsencode(f"unix:{endpoint}/pulse"),
            b"PULSE_CLIENTCONFIG": os.fsencode(endpoint / "client.conf"),
            b"PULSE_COOKIE": os.fsencode(endpoint / "cookie"),
            b"ALSA_CONFIG_PATH": os.fsencode(endpoint / "alsa.conf"),
            b"PULSE_SOURCE": b"ruwac_voice_mic",
            b"PULSE_SINK": b"ruwac_voice_speaker",
        }
        self.identity = self.observed_identity(verify_agent=True)
        self.next_check = time.monotonic() + TARGET_CHECK_SECONDS

    def socket_identity(self):
        info = self.socket.lstat()
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.geteuid():
            raise RuntimeError("The reviewed Linux engine socket is unavailable")
        return info.st_dev, info.st_ino

    def observed_identity(self, verify_agent=False):
        engine = self.socket_identity()
        try:
            reply = json.loads(subprocess.check_output(self.command, timeout=1, stderr=subprocess.DEVNULL))
        except (OSError, ValueError, subprocess.SubprocessError):
            raise RuntimeError("The reviewed Linux voice launch changed") from None
        job = reply["result"]
        foreground = job["foreground"] or {}
        if (engine != self.socket_identity() or job["phase"] != "running" or job["pane_ended"]
                or job["session_name"] not in (f"codex-{self.voice_id}", f"claude-{self.voice_id}")
                or any(job[key] != self.target[key] for key in ("session", "window", "pane", "pid", "started_ms"))
                or any(foreground.get(key) != self.target["foreground"][key] for key in ("pid", "command", "cwd"))):
            raise RuntimeError("The reviewed Linux voice launch changed")
        if verify_agent:
            try:
                probe = json.loads(subprocess.check_output(self.probe, timeout=1, stderr=subprocess.DEVNULL))["result"]
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                raise RuntimeError("The reviewed Linux voice agent could not be verified") from None
            if (probe.get("pane") != job["pane"] or probe.get("foreground_pid") != foreground["pid"]
                    or probe.get("process_detected") is not True
                    or probe.get("adapter") != job["session_name"].split("-", 1)[0]):
                raise RuntimeError("The reviewed Linux voice agent is not in the foreground")
        process = Path("/proc") / str(foreground["pid"])
        if process.stat().st_uid != os.geteuid():
            raise RuntimeError("The reviewed Linux voice launch belongs to another account")
        # Field 22 is the process start time. Parse after the final ')' because
        # the kernel command name may contain spaces and parentheses.
        started = (process / "stat").read_text().rsplit(")", 1)[1].split()[19]
        self.verify_audio_environment(process)
        return engine, started

    def verify_audio_environment(self, process):
        # Read only this UID's reviewed foreground, and keep only the names used
        # by remote-agent.py. The rest of the environment can include secrets.
        try:
            limit = os.sysconf("SC_ARG_MAX")
            with (process / "environ").open("rb") as stream:
                entries = stream.read(limit + 1)
            if len(entries) > limit:
                raise ValueError
            observed = {}
            for entry in entries.split(b"\0"):
                name, _, value = entry.partition(b"=")
                if name in self.audio_environment:
                    if name in observed:
                        raise ValueError
                    observed[name] = value
            if observed != self.audio_environment:
                raise ValueError
        except (OSError, ValueError):
            raise RuntimeError("The reviewed Linux voice foreground is missing its private audio endpoint") from None

    def check(self, force=False):
        if force or time.monotonic() >= self.next_check:
            if self.observed_identity(verify_agent=force) != self.identity:
                raise RuntimeError("The reviewed Linux voice process was replaced")
            self.next_check = time.monotonic() + TARGET_CHECK_SECONDS


def stop(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=2)


def close_lease(lease):
    lease.stdin.close()
    try:
        lease.wait(timeout=2)
    except subprocess.TimeoutExpired:
        stop(lease)


def expect(lease, message):
    if not select.select([lease.stdout], [], [], 6)[0] or lease.stdout.readline(16) != message:
        raise RuntimeError("The Linux voice lease did not acknowledge the request")


def check_client_startup():
    if select.select([sys.stdin.fileno()], [], [], 0)[0]:
        if not os.read(sys.stdin.fileno(), 1):
            raise VoiceClosed
        raise RuntimeError("PCM arrived before the host was ready")


def relay(input_fd, output_fd, playback, capture, children, reviewed):
    paths = [(input_fd, playback.stdin.fileno()), (capture.stdout.fileno(), output_fd)]
    for source, sink in paths:
        os.set_blocking(source, False)
        os.set_blocking(sink, False)
    buffers = {sink: bytearray() for _, sink in paths}
    activity = {sink: time.monotonic() for _, sink in paths}
    while all(child.poll() is None for child in children):
        if reviewed:
            reviewed.check()
        readable, writable, _ = select.select(
            [source for source, sink in paths if len(buffers[sink]) < BUFFER_LIMIT],
            [sink for _, sink in paths if buffers[sink]], [], 0.1,
        )
        for source, sink in paths:
            queued = buffers[sink]
            if source in readable:
                try:
                    data = os.read(source, min(CHUNK, BUFFER_LIMIT - len(queued)))
                except BlockingIOError:
                    data = None
                if data == b"":
                    if source == input_fd:
                        return
                    raise RuntimeError("The private speaker stream ended")
                if data:
                    if not queued:
                        activity[sink] = time.monotonic()
                    queued.extend(data)
            if sink in writable:
                try:
                    written = os.write(sink, queued)
                except BlockingIOError:
                    written = 0
                if written:
                    del queued[:written]
                    activity[sink] = time.monotonic()
            if queued and time.monotonic() - activity[sink] >= STALL_SECONDS:
                raise RuntimeError("The PCM receiver stopped consuming audio")
    raise RuntimeError("A private Linux audio worker stopped")


def open_voice(remote_agent, voice_audio, voice_id, endpoint, reviewed):
    graph = runpy.run_path(str(voice_audio))
    activation = "audio_" + uuid.uuid4().hex
    with ExitStack() as cleanup:
        lease = subprocess.Popen(
            [sys.executable, "-I", str(remote_agent), "--hold-voice", voice_id, activation],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        cleanup.callback(close_lease, lease)
        expect(lease, b"READY\n")
        check_client_startup()

        root = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix="ruwac-pcm-", dir="/tmp")))
        environment, graph_children = graph["start_graph"](
            root, "", "", cleanup, before_start=check_client_startup,
        )
        for arguments in (
            ("module-null-sink", "sink_name=ruwac_inject"),
            ("module-null-sink", "sink_name=ruwac_voice_speaker"),
            ("module-remap-source", "source_name=ruwac_voice_mic", "master=ruwac_inject.monitor"),
        ):
            check_client_startup()
            subprocess.run(
                ["pactl", "load-module", *arguments], env=environment, check=True,
                timeout=5, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            )
        socket = endpoint / ("pulse-" + activation)
        (root / "pulse").rename(socket)
        lease.stdin.write(b"activate\n")
        lease.stdin.flush()
        expect(lease, b"ACTIVE\n")
        environment["PULSE_SERVER"] = f"unix:{socket}"

        playback = subprocess.Popen(
            ["pacat", "--playback", "--device=ruwac_inject", *FORMAT], env=environment,
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        )
        cleanup.callback(stop, playback)
        capture = subprocess.Popen(
            ["parec", "--device=ruwac_voice_speaker.monitor", *FORMAT], env=environment,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        )
        cleanup.callback(stop, capture)
        check_client_startup()
        if reviewed:
            reviewed.check(force=True)
        sys.stdout.buffer.write(HEADER)
        sys.stdout.buffer.flush()
        relay(sys.stdin.fileno(), sys.stdout.fileno(), playback, capture,
              [lease, playback, capture, *graph_children], reviewed)


def request_stop(_signal, _frame):
    raise VoiceClosed


def main():
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument("remote_agent", type=Path)
    arguments.add_argument("voice_audio", type=Path)
    arguments.add_argument("voice_id")
    arguments.add_argument("--reviewed-target", type=json.loads)
    arguments.add_argument("--engine", type=Path)
    arguments.add_argument("--ruwac", type=Path)
    arguments.add_argument("--check", action="store_true", help="Check this reviewed launch without opening an audio lease")
    args = arguments.parse_args()
    options = (args.reviewed_target, args.engine, args.ruwac)
    if (args.check or any(options)) and not all(options):
        arguments.error("--reviewed-target, --engine and --ruwac are required together")
    signal.signal(signal.SIGHUP, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    try:
        agent = runpy.run_path(str(args.remote_agent.resolve()))
        try:
            endpoint = agent["voice_path"](args.voice_id)
        except agent["LaunchError"] as error:
            raise RuntimeError("Invalid voice endpoint identity") from error
        reviewed = ReviewedLaunch(args.ruwac, args.engine, args.voice_id, endpoint, args.reviewed_target) if all(options) else None
        if args.check:
            for tool in ("pipewire", "pipewire-pulse", "wireplumber", "dbus-run-session", "pactl", "pacat", "parec"):
                if not shutil.which(tool):
                    raise RuntimeError("The Linux mobile voice adapter is missing an audio dependency")
            if not args.voice_audio.is_file():
                raise RuntimeError("The Linux mobile voice graph helper is unavailable")
            try:
                with agent["voice_directory"](endpoint) as directory:
                    agent["verify_voice_settings"](directory)
                    reviewed.check(force=True)
            except agent["LaunchError"] as error:
                raise RuntimeError("The reviewed Linux voice endpoint is unavailable") from error
            sys.stdout.buffer.write(CAPABILITY)
        else:
            open_voice(args.remote_agent.resolve(), args.voice_audio.resolve(), args.voice_id, endpoint, reviewed)
    except (VoiceClosed, BrokenPipeError):
        pass
    except (RuntimeError, OSError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
