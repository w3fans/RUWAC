#!/usr/bin/env python3
"""Check saved-agent navigation across isolated engines on a disposable X11 display.

Needs OpenSSH client/server and xdotool. For example:
  dbus-run-session -- xvfb-run -a python3 -B native_preserved_agent.py \
    --binary /path/to/ruwac --gui /path/to/ruwac-desktop --scratch /tmp

Pass --preserved-binary to exercise compatibility with a specific older release.
"""
import argparse
import hashlib
import json
import os
import pwd
import shlex
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import uuid
from contextlib import ExitStack
from pathlib import Path

from spike import Client, eventually


def run(options, root, runtime, processes):
    user = pwd.getpwuid(os.getuid()).pw_name
    cli = options.binary.resolve()
    desktop = options.gui.resolve()
    preserved = (options.preserved_binary or cli).resolve()
    version = subprocess.check_output([preserved, '-v'], text=True, timeout=5).split()
    assert len(version) == 2 and version[0] == 'RUWAC', version
    control = runtime / f'engine-{version[1]}.sock'
    default_control = runtime / 'control.sock'
    installation = root / 'installation'
    installation.mkdir(mode=0o700)
    for binary, name in ((cli, 'ruwac'), (desktop, 'ruwac-desktop')):
        try:
            os.link(binary, installation / name)
        except OSError:
            shutil.copy2(binary, installation / name)
    desktop = installation / 'ruwac-desktop'

    env = os.environ.copy()
    for key in ('RUWAC_SOCKET', 'RUWAC_STATE_FILE', 'SSH_AUTH_SOCK', 'SSH_AGENT_PID',
                'SSH_ASKPASS', 'RUWAC_ASKPASS_REF', 'BASH_ENV', 'ENV', 'STY', 'TMUX'):
        env.pop(key, None)
    env.update(XDG_RUNTIME_DIR=str(runtime), GDK_BACKEND='x11', GTK_USE_PORTAL='0',
               GSETTINGS_BACKEND='memory', GTK_A11Y='none', PYTHONDONTWRITEBYTECODE='1')
    directories = {
        'HOME': 'home', 'XDG_CONFIG_HOME': 'config', 'XDG_CACHE_HOME': 'cache',
        'XDG_DATA_HOME': 'data', 'XDG_STATE_HOME': 'state',
    }
    for key, path in directories.items():
        directory = root / path
        directory.mkdir(mode=0o700)
        env[key] = str(directory)

    def start(args, label):
        log = processes.enter_context((root / (label + '.log')).open('wb'))
        child = subprocess.Popen([str(arg) for arg in args], env=env, stdout=log, stderr=log)
        def stop():
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)
        processes.callback(stop)
        return child

    ssh_wrapper = root / 'bin'
    ssh_wrapper.mkdir(mode=0o700)
    ssh_config = root / 'ssh_config'
    ssh_config.write_text('')
    ssh_config.chmod(0o600)
    executable = ssh_wrapper / 'ssh'
    executable.write_text('#!/bin/sh\nexec /usr/bin/ssh -F ' + shlex.quote(str(ssh_config)) + ' "$@"\n')
    executable.chmod(0o700)
    env['PATH'] = str(ssh_wrapper) + ':/usr/bin:/bin'
    for name in ('host', 'client'):
        subprocess.run(['ssh-keygen','-q','-t','ed25519','-N','','-f',str(root/name)],
                       check=True, env=env, timeout=8)
    authorized = runtime / 'authorized_keys'
    authorized.write_bytes((root / 'client.pub').read_bytes())
    authorized.chmod(0o600)
    with socket.socket() as reserve:
        reserve.bind(('127.0.0.1', 0))
        port = reserve.getsockname()[1]
    host_key = (root / 'host.pub').read_text().split()[:2]
    known_hosts = root / 'known_hosts'
    known_hosts.write_text(f'[127.0.0.1]:{port} ' + ' '.join(host_key) + '\n')
    known_hosts.chmod(0o600)
    sshd_config = root / 'sshd.conf'
    forced = root / 'shell'
    forced.write_text('#!/bin/sh\nexport HOME=' + shlex.quote(env['HOME']) + '\nexec /bin/sh -c "$SSH_ORIGINAL_COMMAND"\n')
    forced.chmod(0o700)
    sshd_config.write_text(f'ListenAddress 127.0.0.1\nPort {port}\nHostKey {root}/host\n'
                           f'PidFile {runtime}/sshd.pid\nAuthorizedKeysFile {authorized}\n'
                           f'StrictModes yes\nPasswordAuthentication no\nKbdInteractiveAuthentication no\nUsePAM no\n'
                           f'AllowUsers {user}\nForceCommand {forced}\nDisableForwarding yes\nLogLevel ERROR\n')
    server = start(['/usr/sbin/sshd','-D','-e','-f',sshd_config], 'ssh')

    def listening():
        assert server.poll() is None
        with socket.socket() as probe:
            probe.settimeout(0.3)
            return probe.connect_ex(('127.0.0.1', port)) == 0
    eventually(listening, 5)
    marker = 'RUWAC_GENERATED_AGENT_READY'
    receiver = root / 'receiver.py'
    received_input = root / 'saved-agent-input'
    receiver.write_text(
        f'from pathlib import Path\n'
        f'print({marker!r}, flush=True)\n'
        f'Path({str(received_input)!r}).write_text(input())\n'
        f'input()\n'
    )
    identity = uuid.uuid4().hex
    profile = {
        'id': 'endpoint_' + identity, 'machine_id': 'machine_' + identity,
        'name': 'Generated saved agent', 'group': 'Fixture', 'protocol': 'SSH',
        'server': f'127.0.0.1:{port}', 'username': user,
        'secret_reference': 'generated-unused', 'favorite': False, 'last_used': 0, 'tags': [],
        'preferences': {
            'identity_file': str(root / 'client'), 'known_hosts': str(known_hosts),
            'agent_backend': 'direct', 'codex_command': shlex.join([sys.executable, str(receiver)]),
        },
    }
    library = Path(env['XDG_CONFIG_HOME']) / 'RUWAC' / 'machines.json'
    library.parent.mkdir(mode=0o700)
    library.write_text(json.dumps({'schema': 1, 'items': [profile], 'groups': []}))
    library.chmod(0o600)

    daemon = start([preserved, '--socket', control, 'serve'], 'preserved-daemon')
    eventually(control.exists, 5)
    def rpc(method, params=None):
        with Client(control) as client:
            return client.call(method, params)
    def stop_daemon():
        if daemon.poll() is None:
            rpc('daemon.stop', {})
            daemon.wait(timeout=5)
    processes.callback(stop_daemon)
    first = rpc('session.create', {'name':'Local control','argv':['/usr/bin/sh','-c','read -r line']})
    fixture_path = root / 'preserved-fixture'
    fixture_path.mkdir(mode=0o700)
    gui = start([desktop, '--new-instance', '--socket', control, '--session',
                 first['session'], '--fixture-dir', fixture_path], 'gui')
    seq = 0
    def ui(action, **arguments):
        nonlocal seq
        assert gui.poll() is None
        seq += 1
        request = fixture_path / 'gui-request.tmp'
        request.write_text(json.dumps({'seq': seq, 'action': action, **arguments}))
        request.replace(fixture_path / 'gui-request.json')
        def response():
            try:
                item = json.loads((fixture_path / 'gui-response.json').read_text())
                return (item['result'],) if item['seq'] == seq else None
            except (OSError, ValueError):
                return None
        return eventually(response, 8)[0]
    def rows():
        return [row for row in ui('host-shortcuts')['widgets'] if row['name'] == 'agent-session']

    ui('host-shortcuts', operation='header')
    eventually(lambda: any(row['name'] == 'machine-codex'
                           for row in ui('host-shortcuts')['widgets']), 8)
    ui('host-shortcuts', click='machine-codex')

    def generated_launch():
        return next((row for row in ui('launch-contexts')['entries'] if row['provider'] == 'codex'), None)

    launch = eventually(generated_launch, 12)
    rpc('pane.wait', {'pane': launch['pane'], 'contains': marker, 'timeout_ms': 4000})

    def agent_is_running():
        return rpc('job.query', {'pane': launch['pane']})['phase'] == 'running'

    assert agent_is_running()
    ui('host-shortcuts', close=True)
    ui('tab-select', tab=0)
    ui('host-shortcuts', operation='header')
    eventually(lambda: any(row['sensitive'] for row in rows()), 8)
    ui('host-shortcuts', click='agent-session')

    def selected_saved_pane():
        state = ui('inspect', view=1)
        return state.get('target') == launch['pane'] and state.get('selected_tab') == 1

    eventually(selected_saved_pane, 8)
    ui('workspace-close')
    assert gui.wait(timeout=8) == 0
    assert agent_is_running()

    default = start([cli, '--socket', default_control, 'serve'], 'default-daemon')
    eventually(default_control.exists, 5)
    with Client(default_control) as client:
        initial = client.call('session.create', {
            'name': 'Current engine fixture', 'argv': ['/usr/bin/sh', '-c', 'read -r line'],
        })
    fixture_path = root / 'current-fixture'
    fixture_path.mkdir(mode=0o700)
    gui = start([desktop, '--new-instance', '--window-id', 'window_' + uuid.uuid4().hex,
                 '--socket', default_control, '--session', initial['session'],
                 '--fixture-dir', fixture_path], 'current-gui')
    seq = 0
    ui('host-shortcuts', operation='header')
    eventually(lambda: 'Agent sessions' in ui('host-shortcuts')['sections'], 8)
    try:
        eventually(lambda: any(row['sensitive'] for row in rows()), 10)
    except AssertionError as error:
        raise AssertionError('The current engine did not list the running saved agent') from error

    decoy = rpc('window.create', {
        'session': launch['session'], 'name': 'Decoy', 'argv': ['/usr/bin/sh', '-c', 'read -r line'],
    })
    rpc('window.select', {'window': decoy['window']})

    def sessions_on(sock):
        with Client(sock) as client:
            return {row['id'] for row in client.call('session.list', {})}

    before = sessions_on(control)
    invalid = subprocess.run(
        [desktop, '--socket', control, '--window-id', 'window_' + uuid.uuid4().hex,
         '--saved-agent', launch['pane'], '0' * 64],
        env=env, capture_output=True, text=True, timeout=8,
    )
    assert invalid.returncode and 'selected engine changed' in invalid.stderr.lower()
    assert sessions_on(control) == before

    def attached_gui():
        gui_socket = control.with_suffix('.gui.sock')
        lifecycle = socket.socket(socket.AF_UNIX)
        try:
            lifecycle.connect(str(gui_socket))
        except (FileNotFoundError, ConnectionRefusedError):
            lifecycle.close()
            return None
        try:
            pid, uid, _ = struct.unpack('iii', lifecycle.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            assert uid == os.getuid() and pid not in (os.getpid(), gui.pid)
            handle = os.pidfd_open(pid)
            processes.callback(os.close, handle)
            def stop_child_window():
                try:
                    signal.pidfd_send_signal(handle, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            processes.callback(stop_child_window)
        finally:
            lifecycle.close()
        return pid, handle

    def correct_workspace():
        with Client(control.with_suffix('.gui.sock')) as child:
            state = child.call('workspace.list', {})
        sessions = [row['session'] for row in state['views'] if row['kind'] == 'terminal']
        return sessions == [launch['session']]
    def xdotool(*args, capture=False):
        result = subprocess.run(['xdotool', *args], env=env, check=not capture,
                                capture_output=capture, text=True, timeout=5)
        return result.stdout.strip() if result.returncode == 0 and capture else None

    with Client(control) as observer:
        observer.call('session.attach', {'session': launch['session'], 'non_sizing': True})
        assert observer.call('client.render', {})['active_pane'] == decoy['pane']
        ui('host-shortcuts', click='agent-session')
        pid, handle = eventually(attached_gui, 8)
        eventually(correct_workspace, 8)

        visible_windows = eventually(lambda: xdotool('search', '--onlyvisible', '--pid',
                                                      str(pid), capture=True), 5)
        window = visible_windows.split()[0]
        xdotool('windowfocus', '--sync', window)
        xdotool('mousemove', '--window', window, '180', '220', 'click', '1')
        assert xdotool('getwindowfocus', capture=True) == window
        sentinel = 'generated-preserved-agent'
        xdotool('type', '--clearmodifiers', sentinel)
        xdotool('key', 'Return')
        eventually(lambda: received_input.exists() and received_input.read_text() == sentinel, 5)

        assert observer.call('client.render', {})['active_pane'] == decoy['pane']
        assert agent_is_running()
        assert sessions_on(control) == before
        assert sessions_on(default_control) == {initial['session']}
        signal.pidfd_send_signal(handle, signal.SIGTERM)
        eventually(lambda: not Path('/proc', str(pid)).exists(), 7)

    with Client(default_control) as client:
        client.call('daemon.stop', {})
    assert default.wait(timeout=5) == 0
    with desktop.open('rb') as binary:
        desktop_sha256 = hashlib.file_digest(binary, 'sha256').hexdigest()
    return {
        'PASS': True, 'preserved_engine_version': version[1],
        'explicit_saved_socket_opened': True, 'input_received_by_exact_saved_pane': True,
        'other_view_kept_decoy_focus': True, 'stale_engine_rejected_without_new_session': True,
        'desktop_sha256': desktop_sha256,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--binary',type=Path, required=True)
    parser.add_argument('--gui',type=Path, required=True)
    parser.add_argument('--preserved-binary', type=Path)
    parser.add_argument('--scratch', type=Path, required=True)
    args = parser.parse_args()
    assert os.environ.get('DISPLAY'), 'Run under a disposable Xvfb display'
    with tempfile.TemporaryDirectory(prefix='ra-', dir=args.scratch) as name, \
         tempfile.TemporaryDirectory(prefix='ra-', dir=args.scratch) as runtime, \
         ExitStack() as processes:
        try:
            result = run(args, Path(name), Path(runtime), processes)
        except Exception:
            for path in Path(name).glob('*.log'):
                print(f'{path.name}\n{path.read_text(errors="replace")[-2400:]}',file=sys.stderr)
            raise
    print(json.dumps({**result,'fixture_processes_stopped': True}))


if __name__ == '__main__':
    main()
