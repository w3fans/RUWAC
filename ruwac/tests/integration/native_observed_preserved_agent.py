#!/usr/bin/env python3
"""Exercise discovery and exact navigation on a separate disposable engine."""

import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import struct
import subprocess
import tempfile

from confirmed_engine_restart import engine, fixture_env, request
from spike import Client, eventually


def verify(binary, desktop, preserved_binary, root):
    runtime = root / 'rt'
    fixture = root / 'fixture'
    fixture.mkdir(mode=0o700)
    foreground = root / 'codex'
    shutil.copy2('/usr/bin/cat', foreground)
    project = root / 'generated-project'
    project.mkdir(mode=0o700)
    with (engine(binary, runtime) as (_, current),
          engine(preserved_binary, runtime, 'engine-preserved.sock', 'preserved.json') as (_, preserved)):
        local = request(current, 'session.create', {'name': 'Current', 'argv': ['/usr/bin/cat']})
        agent = request(preserved, 'session.create', {
            'name': 'Observed agent',
            'argv': ['/usr/bin/sh', '-c', 'cd "$1" && exec "$2"', 'sh', project.as_posix(), foreground.as_posix()],
        })
        eventually(lambda: request(preserved, 'job.query', {'pane': agent['pane']})['foreground']
                   == {'pid': agent['pid'], 'command': 'codex', 'cwd': project.as_posix()})
        decoy = request(preserved, 'window.create', {
            'session': agent['session'], 'name': 'Decoy', 'argv': ['/usr/bin/cat'],
        })
        request(preserved, 'window.select', {'window': decoy['window']})
        env = dict(fixture_env(runtime), XDG_CONFIG_HOME=str(root / 'config'),
                   XDG_CACHE_HOME=str(root / 'cache'), XDG_DATA_HOME=str(root / 'data'),
                   GDK_BACKEND='x11', GTK_USE_PORTAL='0', GSETTINGS_BACKEND='memory',
                   GSK_RENDERER='cairo', GTK_A11Y='none')
        with (root / 'desktop.log').open('wb') as log, subprocess.Popen(
            [desktop, '--new-instance', '--socket', current, '--session', local['session'],
             '--fixture-dir', fixture], env=env, stdout=log, stderr=subprocess.STDOUT,
        ) as gui:
            serial = 0

            def ui(action, **arguments):
                nonlocal serial
                assert gui.poll() is None, (root / 'desktop.log').read_text(errors='replace')
                serial += 1
                draft = fixture / 'request.tmp'
                draft.write_text(json.dumps({'seq': serial, 'action': action, **arguments}))
                draft.replace(fixture / 'gui-request.json')

                def response():
                    try:
                        reply = json.loads((fixture / 'gui-response.json').read_text())
                        return (reply['result'],) if reply['seq'] == serial else None
                    except (OSError, ValueError):
                        return None

                return eventually(response, 5)[0]

            def widget(name, **arguments):
                return next((row for row in ui('host-shortcuts', **arguments)['widgets']
                             if row['name'] == name), {})

            def open_menu():
                ui('host-shortcuts', operation='header')
                try:
                    eventually(lambda: widget('agent-session').get('visible'), 8)
                except AssertionError as error:
                    raise AssertionError('The Agents menu omitted the foreground agent on the other engine') from error

            def child_process():
                listener = preserved.with_suffix('.gui.sock')
                with socket.socket(socket.AF_UNIX) as control:
                    try:
                        control.connect(listener.as_posix())
                    except (FileNotFoundError, ConnectionRefusedError):
                        return None
                    pid, uid, _ = struct.unpack('iii', control.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                assert uid == os.getuid() and pid not in (os.getpid(), gui.pid)
                return pid

            def xdotool(*args, capture=False):
                result = subprocess.run(['xdotool', *args], env=env, check=not capture,
                                        capture_output=capture, text=True, timeout=5)
                return result.stdout.strip() if result.returncode == 0 and capture else None

            try:
                with Client(preserved) as observer:
                    observer.call('session.attach', {'session': agent['session'], 'non_sizing': True})
                    assert observer.call('client.render', {})['active_pane'] == decoy['pane']
                    open_menu()
                    widget('agent-session-search', fields={'agent-session-search': 'generated-project codex'})
                    eventually(lambda: widget('agent-session').get('visible'), 5)
                    ui('host-shortcuts', click='agent-session')
                    pid = eventually(child_process, 8)
                    handle = os.pidfd_open(pid)
                    try:
                        window = eventually(lambda: xdotool('search', '--onlyvisible', '--pid',
                                                              str(pid), capture=True), 5).split()[0]
                        xdotool('windowfocus', '--sync', window)
                        xdotool('mousemove', '--window', window, '180', '220', 'click', '1')
                        xdotool('type', '--clearmodifiers', 'OBSERVED_AGENT_EXACT_PANE')
                        xdotool('key', 'Return')
                        request(preserved, 'pane.wait', {'pane': agent['pane'],
                                'contains': 'OBSERVED_AGENT_EXACT_PANE', 'timeout_ms': 5000})
                        assert observer.call('client.render', {})['active_pane'] == decoy['pane']
                        assert request(preserved, 'job.query', {'pane': agent['pane']})['pid'] == agent['pid']
                    finally:
                        signal.pidfd_send_signal(handle, signal.SIGTERM)
                        os.close(handle)
                        eventually(lambda: child_process() is None, 7)

                open_menu()
                request(preserved, 'pane.close', {'pane': agent['pane']})
                ui('host-shortcuts', click='agent-session')
                eventually(lambda: 'Unable to open the terminal' in
                           (widget('agent-session-status').get('text') or ''), 8)
                assert child_process() is None
                assert [session['id'] for session in request(current, 'session.list')] == [local['session']]
            finally:
                if gui.poll() is None:
                    gui.terminate()
                    try:
                        gui.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        gui.kill()
                        gui.wait(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', required=True, type=Path)
    parser.add_argument('--desktop', required=True, type=Path)
    parser.add_argument('--preserved-binary', required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='ruwac-observed-preserved-') as name:
        verify(args.binary.resolve(), args.desktop.resolve(), args.preserved_binary.resolve(), Path(name))
    print('Preserved foreground agent discovery, exact navigation and stale-pane refusal PASS')
