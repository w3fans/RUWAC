#!/usr/bin/env python3
"""Run the private desktop audio graph for one explicit sharing activation."""
import contextlib
from enum import IntEnum
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import stat
import subprocess
import sys
import time


class Failure(IntEnum):
    HELPER = 1
    DEPENDENCIES = 2
    DESKTOP_AUDIO = 3
    DEVICE_LOST = 4
    SSH = 5


class VoiceError(Exception):
    def __init__(self, message, failure=Failure.HELPER):
        super().__init__(message)
        self.failure = failure


class VoiceCancelled(Exception):
    pass


CORE = """
context.properties = {
  core.name = ruwac-voice
  core.daemon = true
  support.dbus = false
  default.clock.rate = 48000
}
context.spa-libs = {
  audio.convert.* = audioconvert/libspa-audioconvert
  support.* = support/libspa-support
}
context.modules = [
  { name = libpipewire-module-protocol-native }
  { name = libpipewire-module-access }
  { name = libpipewire-module-metadata }
  { name = libpipewire-module-spa-node-factory }
  { name = libpipewire-module-client-node }
  { name = libpipewire-module-client-device }
  { name = libpipewire-module-adapter }
  { name = libpipewire-module-link-factory }
  { name = libpipewire-module-session-manager }
  @MODULES@
]
context.objects = [
  { factory = spa-node-factory args = {
      factory.name = support.node.driver
      node.name = RUWAC-Audio-Driver
      node.group = pipewire.dummy
      priority.driver = 20000
  } }
  @OBJECTS@
]
"""

PULSE = """
context.properties = { support.dbus = false }
context.spa-libs = {
  audio.convert.* = audioconvert/libspa-audioconvert
  support.* = support/libspa-support
}
context.modules = [
  { name = libpipewire-module-protocol-native }
  { name = libpipewire-module-client-node }
  { name = libpipewire-module-adapter }
  { name = libpipewire-module-metadata }
  { name = libpipewire-module-protocol-pulse args = {
      server.address = [ @PULSE_SOCKET@ ]
  } }
]
"""


def owned(path, kind, private=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return (kind(info.st_mode) and info.st_uid == os.geteuid()
            and (not private or stat.S_IMODE(info.st_mode) == 0o700))


def wait_for(check, children, seconds=5, before_check=None):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if before_check is not None:
            before_check()
        if any(child.poll() is not None for child in children):
            raise VoiceError('An audio helper stopped')
        if check():
            return
        time.sleep(0.025)
    raise VoiceError('The private audio graph did not become ready')


def stop_process(child):
    if child.poll() is None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(child.pid, signal.SIGTERM)
        try:
            child.wait(timeout=1)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=1)


def start_process(args, env, cleanup, output=subprocess.DEVNULL, diagnostics=subprocess.DEVNULL):
    child = subprocess.Popen(args, env=env, start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=output, stderr=diagnostics)
    cleanup.callback(stop_process, child)
    return child


def start_graph(root, modules, objects, cleanup, diagnostics=subprocess.DEVNULL, before_start=None):
    """Start a graph with a private socket, state directories and policy manager."""
    for name in ('run', 'config', 'state', 'data', 'cache'):
        (root / name).mkdir(mode=0o700)
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(('PIPEWIRE_', 'PULSE_', 'WIREPLUMBER_', 'XDG_'))
           and key not in ('DBUS_SESSION_BUS_ADDRESS', 'DBUS_SESSION_BUS_PID', 'DISPLAY', 'WAYLAND_DISPLAY')}
    env.update(XDG_RUNTIME_DIR=str(root / 'run'), XDG_CONFIG_HOME=str(root / 'config'),
               XDG_STATE_HOME=str(root / 'state'), XDG_DATA_HOME=str(root / 'data'),
               XDG_CACHE_HOME=str(root / 'cache'), PIPEWIRE_REMOTE='ruwac-voice',
               PULSE_SERVER=f'unix:{root}/pulse', GIO_USE_VFS='local', LC_ALL='C')
    (root / 'voice-core.conf').write_text(CORE.replace('@MODULES@', modules).replace('@OBJECTS@', objects))
    (root / 'voice-pulse.conf').write_text(PULSE.replace('@PULSE_SOCKET@', json.dumps(env['PULSE_SERVER'])))
    children = []

    def start(args, extra=None):
        if before_start is not None:
            before_start()
        children.append(start_process(args, {**env, **(extra or {})}, cleanup,
                                      output=diagnostics, diagnostics=diagnostics))

    config = {'PIPEWIRE_CONFIG_DIR': str(root)}
    start(['pipewire', '-c', 'voice-core.conf'], config)
    wait_for(lambda: (root / 'run' / 'ruwac-voice').is_socket(), children, before_check=before_start)
    start(['dbus-run-session', '--', 'wireplumber', '-p', 'policy'])
    start(['pipewire-pulse', '-c', 'voice-pulse.conf'], config)
    wait_for(lambda: (root / 'pulse').is_socket(), children, before_check=before_start)
    return env, children


def tunnels(socket_path, source, sink):
    address = json.dumps(f'unix:{socket_path}')
    return '\n'.join(f"""
        {{ name = libpipewire-module-pulse-tunnel args = {{
            tunnel.mode = {mode}
            pulse.server.address = {address}
            reconnect.interval.ms = 0
            audio.rate = 48000
            # Bound microphone history while allowing independent audio clocks.
            pulse.latency = {latency_ms}
            target.object = {json.dumps(target)}
            node.name = {name}
            node.description = "{label}"
        }} }}
    """ for mode, name, label, target, latency_ms in (
        ('source', 'ruwac_voice_mic', 'RUWAC shared microphone', source, 100),
        ('sink', 'ruwac_voice_speaker', 'RUWAC shared speaker', sink, 200),
    ))


def pactl(env, *args):
    result = subprocess.run(['pactl', *args], env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=1)
    return result.stdout.strip() if result.returncode == 0 else ''


def desktop_microphone(env):
    name = pactl(env, 'get-default-source')
    try:
        sources = json.loads(pactl(env, '-f', 'json', 'list', 'sources'))
        source = next(item for item in sources if item['name'] == name)
        monitor = source['monitor_source']
    except (ValueError, StopIteration, KeyError, TypeError) as error:
        raise VoiceError('The default microphone could not be verified', Failure.DESKTOP_AUDIO) from error
    if monitor not in ('', None):
        raise VoiceError('The default source is a speaker monitor', Failure.DESKTOP_AUDIO)
    return name


def has_devices(env, source, sink):
    for kind, name in (('sources', source), ('sinks', sink)):
        if not any(row.split('\t')[1:2] == [name] for row in pactl(env, 'list', 'short', kind).splitlines()):
            return False
    return True


def watch_audio(children, subscriptions, forward):
    transport = [forward.stdout] if forward else []
    buffers = {child.stdout: b'' for child, _ in subscriptions}
    while True:
        readable, _, _ = select.select([sys.stdin.buffer, *buffers, *transport], [], [], 0.25)
        if sys.stdin.buffer in readable:
            return
        if transport and transport[0] in readable:
            raise VoiceError('The SSH audio connection stopped', Failure.SSH)
        if any(child.poll() is not None for child in children):
            raise VoiceError('An audio helper stopped')
        for child, verify_devices in subscriptions:
            stream = child.stdout
            if stream not in readable:
                continue
            block = os.read(stream.fileno(), 4096)
            if not block:
                raise VoiceError('Audio device monitoring stopped')
            *events, buffers[stream] = (buffers[stream] + block).split(b'\n')
            if len(buffers[stream]) > 4096:
                raise VoiceError('Invalid audio device event')
            if any(row.startswith((b"Event 'remove' on source #", b"Event 'remove' on sink #"))
                   for row in events) and not verify_devices():
                raise VoiceError('The selected audio device disconnected', Failure.DEVICE_LOST)


def check_parent():
    if select.select([sys.stdin.buffer], [], [], 0)[0]:
        raise VoiceCancelled


def finish_forward(child):
    child.stdin.close()
    try:
        # The forwarding worker owns bounded OpenSSH cleanup.
        child.wait(timeout=15)
    except subprocess.TimeoutExpired:
        stop_process(child)
    finally:
        child.stdout.close()


def open_forward(executable, request, cleanup):
    check_parent()
    child = subprocess.Popen([executable], env=dict(os.environ, RUWAC_WEB_FORWARD_WORKER='1'),
                             start_new_session=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    cleanup.callback(finish_forward, child)
    child.stdin.write((json.dumps(request) + '\n').encode())
    child.stdin.flush()
    reply = b''
    deadline = time.monotonic() + 16
    while b'\n' not in reply:
        remaining = max(0, deadline - time.monotonic())
        readable, _, _ = select.select([sys.stdin.buffer, child.stdout], [], [], remaining)
        if sys.stdin.buffer in readable:
            raise VoiceCancelled
        if not readable:
            raise VoiceError('The SSH audio connection timed out', Failure.SSH)
        block = os.read(child.stdout.fileno(), 4096)
        if not block or len(reply) + len(block) > 4096:
            raise VoiceError('The SSH audio connection could not be established', Failure.SSH)
        reply += block
    if reply != b'{"ok":true}\n':
        raise VoiceError('The SSH audio connection returned an invalid response', Failure.SSH)
    return child


def serve(runtime, voice_id, socket_path, forward_request=None):
    if select.select([sys.stdin.buffer], [], [], 0)[0]:
        return
    if not re.fullmatch(r'voice_[0-9a-f]{32}', voice_id):
        raise VoiceError('Invalid desktop voice identity')
    if not owned(runtime, stat.S_ISDIR, private=True):
        raise VoiceError('Unsafe desktop runtime directory')
    if not owned(socket_path, stat.S_ISSOCK):
        raise VoiceError('The local PulseAudio socket is unavailable', Failure.DESKTOP_AUDIO)
    required = ('pipewire', 'pipewire-pulse', 'wireplumber', 'dbus-run-session', 'pactl', 'pacat', 'stdbuf')
    missing = [command for command in required if shutil.which(command) is None]
    if missing:
        raise VoiceError('Desktop audio helpers are missing: ' + ', '.join(missing), Failure.DEPENDENCIES)
    desktop = dict(os.environ, PULSE_SERVER=f'unix:{socket_path}', LC_ALL='C')
    source = desktop_microphone(desktop)
    sink = pactl(desktop, 'get-default-sink')
    if not has_devices(desktop, source, sink):
        raise VoiceError('Set a local default microphone and speaker before sharing audio', Failure.DESKTOP_AUDIO)
    base = runtime / 'ruwac-voice'
    base.mkdir(mode=0o700, exist_ok=True)
    if not owned(base, stat.S_ISDIR, private=True):
        raise VoiceError('Unsafe desktop voice directory')
    root = base / voice_id
    root.mkdir(mode=0o700)
    with contextlib.ExitStack() as forwarding, contextlib.ExitStack() as cleanup:
        cleanup.callback(shutil.rmtree, root)
        try:
            env, children = start_graph(root, tunnels(socket_path, source, sink), '', cleanup,
                                        before_start=check_parent)
            def private_ready():
                return has_devices(env, 'ruwac_voice_mic', 'ruwac_voice_speaker')
            wait_for(private_ready, children, before_check=check_parent)
            subscriptions = []
            for scope, check in (
                (desktop, lambda: has_devices(desktop, source, sink)),
                (env, private_ready),
            ):
                check_parent()
                child = start_process(['stdbuf', '-oL', 'pactl', 'subscribe'], scope, cleanup,
                                      output=subprocess.PIPE)
                children.append(child)
                subscriptions.append((child, check))
            if not all(check() for _, check in subscriptions):
                raise VoiceError('The selected audio device disconnected', Failure.DEVICE_LOST)
            forward = open_forward(*forward_request, forwarding) if forward_request else None
            check_parent()
            # A paused Pulse tunnel can queue audio from the previous recorder.
            # Consume the private source into /dev/null while consent is active,
            # so recording clients attach to live input instead of a paused queue.
            drain = start_process(['pacat', '--record', '--raw', '--format=s16le',
                                   '--rate=48000', '--channels=2', '--latency-msec=50',
                                   '--process-time-msec=10', '--device=ruwac_voice_mic'],
                                  env, cleanup)
            children.append(drain)

            def drain_ready():
                streams = json.loads(pactl(env, '-f', 'json', 'list', 'source-outputs') or '[]')
                return any(stream['properties'].get('application.process.id') == str(drain.pid)
                           for stream in streams)

            wait_for(drain_ready, children, before_check=check_parent)
            check_parent()
            print('READY', flush=True)
            watch_audio(children, subscriptions, forward)
        except VoiceCancelled:
            return


def main():
    if len(sys.argv) != 5:
        raise VoiceError('Invalid desktop voice request')
    runtime = Path(f'/run/user/{os.getuid()}')
    def cancel(_signal, _frame):
        raise VoiceCancelled
    signal.signal(signal.SIGTERM, cancel)
    signal.signal(signal.SIGHUP, cancel)
    try:
        voice_id, executable, token, process = sys.argv[1:]
        if not process.isascii() or not process.isdecimal() or len(process) > 10:
            raise VoiceError('Invalid SSH process identity')
        request = {'token': token, 'pid': int(process), 'voice_id': voice_id}
        serve(runtime, voice_id, runtime / 'pulse' / 'native', (executable, request))
    except VoiceCancelled:
        pass


if __name__ == '__main__':
    try:
        main()
    except VoiceError as error:
        print(str(error), file=sys.stderr)
        sys.exit(error.failure)
    except (OSError, subprocess.SubprocessError):
        print('Desktop audio helper failed', file=sys.stderr)
        sys.exit(Failure.HELPER)
