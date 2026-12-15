#!/usr/bin/env python3
"""Embedded SSH launcher: create once, then share the named persistent session.

Only the session identity is reused. A later command preference never sends
input to, replaces, or restarts a live process. No agent account is probed.
"""
import contextlib
import fcntl
import json
import hashlib
import re
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import sys
import time


class LaunchError(Exception):
    """A fixed, safe-to-display launcher diagnostic."""


SYSTEM_RUWAC = '/usr/bin/ruwac'
DISTRIBUTION_MARKER = '/usr/share/ruwac/rpm-installation.json'


def select_executable(binary):
    """The RUWAC CLI to use for the default name `ruwac`, or an explicit path.

    On a machine with a distribution (COPR/DNF) installation the packaged CLI
    is canonical. A leftover per-user copy in ~/.local/bin usually comes first
    on PATH and would otherwise shadow the updated package.
    """
    if binary == 'ruwac':
        try:
            with open(DISTRIBUTION_MARKER, encoding='utf-8') as marker:
                distribution = json.load(marker).get('kind') == 'distribution'
        except (OSError, ValueError, AttributeError):
            distribution = False
        if distribution and os.path.isfile(SYSTEM_RUWAC) and os.access(SYSTEM_RUWAC, os.X_OK):
            return SYSTEM_RUWAC
    exe = shutil.which(binary)
    if not exe and binary == 'ruwac':
        candidate = os.path.expanduser('~/.local/bin/ruwac')
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            exe = candidate
    return exe



VOICE_SETTINGS = {
    'alsa.conf': b"""pcm.ruwac_mic { type pulse device "ruwac_voice_mic" }
pcm.ruwac_speaker { type pulse device "ruwac_voice_speaker" }
pcm.!default { type asym capture.pcm "ruwac_mic" playback.pcm "ruwac_speaker" }
""",
    'client.conf': b'autospawn = no\n',
}


def voice_path(voice_id):
    if not re.fullmatch(r'voice_[0-9a-f]{32}', voice_id):
        raise LaunchError('Invalid voice endpoint identity')
    return Path('/tmp') / f'ruwac-{voice_id}'


@contextlib.contextmanager
def voice_directory(endpoint):
    directory = os.open(endpoint, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise LaunchError('Unsafe remote voice directory')
        # Lock the directory itself, so no lock files accumulate across toggles.
        try:
            fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise LaunchError('Remote voice endpoint is already in use') from error
        yield directory
    finally:
        os.close(directory)


def verify_voice_settings(directory):
    for filename, expected in (*VOICE_SETTINGS.items(), ('cookie', None)):
        fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise LaunchError('Unsafe remote voice configuration')
            size = len(expected) if expected is not None else 256
            data = stream.read(size + 1)
            if len(data) != size or (expected is not None and data != expected):
                raise LaunchError('Unexpected remote voice configuration')


def prepare_voice_settings(endpoint):
    try:
        endpoint.mkdir(mode=0o700)
    except FileExistsError:
        with voice_directory(endpoint) as directory:
            verify_voice_settings(directory)
        return
    created = []
    try:
        with voice_directory(endpoint) as directory:
            try:
                for filename, value in (*VOICE_SETTINGS.items(), ('cookie', os.urandom(256))):
                    fd = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                 0o600, dir_fd=directory)
                    created.append(filename)
                    with os.fdopen(fd, 'wb') as stream:
                        os.fchmod(stream.fileno(), 0o600)
                        stream.write(value)
            except OSError:
                for filename in created:
                    os.unlink(filename, dir_fd=directory)
                raise
    except OSError:
        endpoint.rmdir()
        raise


def remove_voice_socket(directory, name):
    try:
        info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.geteuid():
        raise LaunchError('Unexpected file in remote voice endpoint')
    os.unlink(name, dir_fd=directory)


def hold_voice_endpoint(voice_id, lease_id):
    """Hold an agent's stable socket alias for this SSH control channel only."""
    socket_pattern = r'pulse-audio_[0-9a-f]{32}'
    if not re.fullmatch(r'audio_[0-9a-f]{32}', lease_id):
        raise LaunchError('Invalid voice activation identity')
    name = f'pulse-{lease_id}'
    with voice_directory(voice_path(voice_id)) as directory:
        verify_voice_settings(directory)
        try:
            previous = os.readlink('pulse', dir_fd=directory)
        except FileNotFoundError:
            pass
        else:
            if not re.fullmatch(socket_pattern, previous):
                raise LaunchError('Unexpected remote voice socket alias')
            os.unlink('pulse', dir_fd=directory)
        for entry in os.listdir(directory):
            if re.fullmatch(socket_pattern, entry):
                remove_voice_socket(directory, entry)
        print('READY', flush=True)
        try:
            if sys.stdin.buffer.readline(16) != b'activate\n':
                return
            info = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.geteuid():
                raise LaunchError('Remote voice socket is unavailable')
            os.symlink(name, 'pulse', dir_fd=directory)
            print('ACTIVE', flush=True)
            sys.stdin.buffer.read(1)
        finally:
            try:
                if os.readlink('pulse', dir_fd=directory) == name:
                    os.unlink('pulse', dir_fd=directory)
            except FileNotFoundError:
                pass
            remove_voice_socket(directory, name)


def voice_agent_argv(command, voice_id):
    """Apply the broker's private audio configuration only to the new pane."""
    endpoint = voice_path(voice_id)
    try:
        prepare_voice_settings(endpoint)
    except OSError as error:
        raise LaunchError('Private remote voice settings are unavailable') from error

    # Export after the login shell reads its initial configuration. The
    # endpoint may be offline until the desktop enables microphone sharing.
    environment = {
        'PULSE_SERVER': f'unix:{endpoint}/pulse',
        'PULSE_CLIENTCONFIG': str(endpoint / 'client.conf'),
        'PULSE_COOKIE': str(endpoint / 'cookie'),
        'ALSA_CONFIG_PATH': str(endpoint / 'alsa.conf'),
        'PULSE_SOURCE': 'ruwac_voice_mic',
        'PULSE_SINK': 'ruwac_voice_speaker',
    }
    exports = ' '.join(f'{name}={shlex.quote(value)}' for name, value in environment.items())
    return ['bash', '-lic', f'export {exports}\n{command}']


def main():
    if len(sys.argv) == 4 and sys.argv[1] == '--hold-voice':
        hold_voice_endpoint(sys.argv[2], sys.argv[3])
        return
    if len(sys.argv) not in (5, 6, 7, 8):
        raise LaunchError('Invalid remote agent request')
    binary, socket, name, command = sys.argv[1:5]
    shared = sys.argv[5] if len(sys.argv) >= 6 else ''
    expected = sys.argv[6] if len(sys.argv) >= 7 else None
    voice_id = sys.argv[7] if len(sys.argv) == 8 else None
    if shared and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', shared):
        raise LaunchError('Use a short session name containing letters, digits, dots, underscores or hyphens')
    if voice_id is not None:
        if shared or name not in ('codex', 'claude') or not re.fullmatch(r'voice_[0-9a-f]{32}', voice_id):
            raise LaunchError('Invalid voice agent request')
        session_name = f'{name}-{voice_id}'
    else:
        session_name = shared or name
    if name not in ('codex', 'claude', 'kimi'):
        raise LaunchError('Choose a supported remote agent')
    exe = select_executable(binary)
    if not exe:
        raise LaunchError('Install the RUWAC CLI on this machine before launching a persistent agent.')
    # Check the executable actually selected on every connection, including
    # reattachment. Installing a new CLI never replaces a running engine.
    check = subprocess.run([exe, '--version'], capture_output=True, text=True, timeout=5)
    match = re.fullmatch(r'RUWAC ([0-9]+\.[0-9]+\.[0-9]+)\s*', check.stdout)
    if check.returncode or not match:
        raise LaunchError('The selected remote RUWAC executable did not report a valid version')
    current = match[1]
    print(f'Remote RUWAC {current}: {exe}', flush=True)
    if expected is not None:
        if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', expected):
            raise LaunchError('Invalid expected RUWAC version')
        if tuple(map(int, current.split('.'))) < tuple(map(int, expected.split('.'))):
            print('Remote CLI is older than this GUI. Enable automatic RUWAC installation '
                  'or use Install / update remote RUWAC CLI in Machines. '
                  'An existing session keeps its running engine until explicitly restarted.', flush=True)
    # Use precisely the CLI default, including an explicit remote environment override.
    if not socket:
        runtime = os.environ.get('XDG_RUNTIME_DIR')
        socket = os.environ.get('RUWAC_SOCKET',
                                f'{runtime}/ruwac/control.sock' if runtime is not None
                                else f'/tmp/ruwac-{os.geteuid()}/control.sock')
    socket = os.path.abspath(socket)
    cli = [exe, '--socket', socket]
    if shared:
        usage = subprocess.run(cli + ['attach', '--help'], capture_output=True, text=True, timeout=5)
        if '--window' not in usage.stdout + usage.stderr:
            raise LaunchError('Update the remote RUWAC CLI before enabling shared agent windows')
    subprocess.run(cli + ['start'], check=True, stdout=subprocess.DEVNULL, timeout=20)

    def rpc(method, params):
        reply = json.loads(subprocess.check_output(
            cli + ['rpc', method, '--params', json.dumps(params)], text=True, timeout=15))
        if 'error' in reply or 'result' not in reply:
            raise LaunchError('Remote RUWAC request failed')
        return reply['result']

    def launch_argv():
        if voice_id:
            return voice_agent_argv(command, voice_id)
        if name != 'kimi' or rpc('capabilities', {}).get('kimi_headless_clipboard') is not True:
            return ['bash', '-lic', command]
        # An existing native display or a preserved older daemon keeps the
        # agent's current clipboard route. Only this new command inherits PATH.
        helper = shlex.join([exe, '--internal-kimi-clipboard-path'])
        clipboard = f'''if [ -z "${{WAYLAND_DISPLAY:-}}${{DISPLAY:-}}" ] &&
                  __ruwac_clip_bin=$({helper} 2>/dev/null); then
    export PATH="$__ruwac_clip_bin:$PATH" XDG_SESSION_TYPE=wayland RUWAC_KIMI_CLIPBOARD=1
fi
unset __ruwac_clip_bin
'''
        return ['bash', '-lic', clipboard + command]

    if shared and rpc('capabilities', {}).get('independent_client_focus') is not True:
        raise LaunchError('Shared agent windows need an engine with independent client focus; keep separate sessions until the remote engine is updated')
    window = None
    # Serialize launchers for this session and this daemon, including parallel
    # SSH connections. Old running daemons need no new protocol or restart.
    directory = os.open(Path(socket).parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise LaunchError('Remote daemon directory must be private and owned by this account')
        if shared:
            lock_name = '.agent-session-' + hashlib.sha256(shared.encode()).hexdigest()[:24]
        else:
            lock_name = '.agent-voice' if voice_id else '.agent-' + name
        lock = os.open(lock_name + '.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK,
                       0o600, dir_fd=directory)
    finally:
        os.close(directory)
    try:
        info = os.fstat(lock)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o077 or info.st_nlink != 1):
            raise LaunchError('Unsafe remote agent launch lock')
        deadline = time.monotonic() + 20
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise LaunchError('Another remote launch is busy; retry shortly')
                time.sleep(0.05)
        sessions = rpc('session.list', {})
        if voice_id and any(s.get('name') in {f'codex-{voice_id}', f'claude-{voice_id}'}
                            and s['name'] != session_name for s in sessions):
            raise LaunchError('Voice endpoint already belongs to a different agent')
        matches = [s for s in sessions if s.get('name') == session_name]
        if len(matches) > 1:
            raise LaunchError('Multiple sessions have this name. Use ruwac -ls and attach by session ID.')
        if matches:
            sid = matches[0]['id']
            state = 'Reattaching to'
        else:
            created = rpc('session.create', {'name': session_name, 'argv': launch_argv()})
            sid = created['session']
            if shared:
                window = created['window']
                rpc('window.rename', {'window': window, 'name': name})
            state = 'Created'
        if shared and window is None:
            windows = [w for w in rpc('window.list', {'session': sid}) if w.get('name') == name]
            if len(windows) > 1:
                raise LaunchError('Multiple agent windows have this name. Attach and choose a window explicitly.')
            if windows:
                window = windows[0]['id']
            else:
                window = rpc('window.create', {'session': sid, 'name': name, 'argv': launch_argv()})['window']
        if window is not None and (not isinstance(window, str) or not window.startswith('window_')):
            raise LaunchError('Remote agent window identity rejected')
        if not isinstance(sid, str) or not sid.startswith('session_'):
            raise LaunchError('Remote RUWAC session identity rejected')
    finally:
        # Keep the lock inode, but never pass an open lock to the attached client.
        os.close(lock)
    print(f'{state} persistent {name} session: {sid}', flush=True)
    print('Closing this view detaches; the remote agent keeps running.', flush=True)
    if name == 'kimi':
        os.environ['RUWAC_SSH_IMAGE_VIEW'] = '1'
    os.execv(exe, cli + ['attach', '--session', sid] + (['--window', window] if window else []))


if __name__ == '__main__':
    try:
        main()
    except LaunchError as error:
        print(f'Remote agent launch failed: {error}', file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        # Do not echo subprocess commands, configuration, or authentication data.
        print('Remote agent launch failed. Check RUWAC availability and the private daemon directory; '
              'use ruwac -ls to resolve duplicate session names.', file=sys.stderr)
        sys.exit(1)
