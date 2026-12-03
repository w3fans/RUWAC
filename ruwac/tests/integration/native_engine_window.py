#!/usr/bin/env python3
"""Run under dbus-run-session and xvfb-run with the built CLI and desktop."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path

from spike import Client, eventually


SHIM = '''#!/usr/bin/python3
import json, os, sys, time
from pathlib import Path
root = Path(os.environ['RUWAC_FIXTURE_ROOT'])
args = sys.argv[1:]
socket = root/'runtime'/'control.sock'
preserved = socket.with_name('engine-0.4.84.sock')
if args == ['--socket', str(socket), 'engine', 'status', '--json']:
    engines = [{'socket': str(s), 'version': v, 'live_terminals': 1}
               for s,v in ((socket,'0.6.4'),(preserved,'0.4.84'))]
    print(json.dumps({'result': {'machine': {'engines': engines}}}))
elif args == ['--socket', str(preserved), 'gui', '--new-instance']:
    with (root/'launches').open('a') as log:
        log.write(str(os.getpid()) + '\\n')
    deadline = time.monotonic() + 15
    while not (root/'release').exists() and time.monotonic() < deadline:
        time.sleep(.025)
    sys.exit(0 if (root/'release').exists() else 1)
else:
    sys.exit(1)
'''


def verify(binary, desktop, root, processes):
    env = os.environ.copy()
    for key in ('RUWAC_SOCKET', 'RUWAC_STATE_FILE', 'STY', 'TMUX'):
        env.pop(key, None)
    for key, name in (('HOME','home'), ('XDG_RUNTIME_DIR','runtime'),
                      ('XDG_STATE_HOME','state'), ('XDG_CONFIG_HOME','config'),
                      ('XDG_CACHE_HOME','cache'), ('XDG_DATA_HOME','data')):
        folder = root / name
        folder.mkdir(mode=0o700)
        env[key] = str(folder)
    env.update(RUWAC_FIXTURE_ROOT=str(root), GSETTINGS_BACKEND='memory', GTK_USE_PORTAL='0',
               GIO_USE_VFS='local', GSK_RENDERER='cairo', GDK_BACKEND='x11', GTK_A11Y='none')
    socket = root / 'runtime' / 'control.sock'
    executable = root / 'ruwac-desktop'
    try:
        os.link(desktop, executable)
    except OSError:
        shutil.copy2(desktop, executable)
    shim = root / 'ruwac'
    shim.write_text(SHIM)
    shim.chmod(0o700)

    def start(args, name):
        log = processes.enter_context((root / (name + '.log')).open('wb'))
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

    start([binary, '--socket', socket, 'serve'], 'engine')
    eventually(socket.exists, 5)
    with Client(socket) as rpc:
        terminal = rpc.call('session.create', {'name': 'Fixture', 'argv': ['/usr/bin/sh','-c','read -r line']})
    gui = start([executable, '--socket', socket, '--session', terminal['session'],
                 '--fixture-dir', root], 'desktop')
    processes.callback((root/'release').touch)
    sequence = 0

    def send(action, **params):
        nonlocal sequence
        assert gui.poll() is None
        sequence += 1
        request = root / 'request.tmp'
        request.write_text(json.dumps({'seq': sequence, 'action': action, **params}))
        request.replace(root / 'gui-request.json')
        return sequence

    def response(expected, timeout=5):
        def read():
            try:
                reply = json.loads((root / 'gui-response.json').read_text())
            except (OSError, ValueError):
                return None
            return (reply['result'],) if reply['seq'] == expected else None
        return eventually(read, timeout)[0]

    def launches():
        log = root/'launches'
        return log.read_text().splitlines() if log.exists() else []

    def click():
        return send('updates', click='engine-open-0.4.84')

    assert response(send('updates', operation='open'))['dialog']

    def started():
        first = click()
        try:
            pids = eventually(launches, .35)
        except AssertionError:
            response(first)
            return None
        return first, pids

    first, pids = eventually(started, 8)
    assert len(pids) == 1
    try:
        assert response(first, 4)['dialog']
    except AssertionError as error:
        raise AssertionError('The original window failed to respond while its child was open') from error
    assert Path('/proc', pids[0]).exists(), 'The fixture child exited before the response'
    assert response(click())['dialog'] and launches() == pids
    assert response(send('inspect'))['target'] == terminal['pane']
    (root/'release').touch()
    eventually(lambda: not Path('/proc', pids[0]).exists(), 5)

    def opened_again():
        response(click())
        return len(launches()) == 2

    eventually(opened_again, 5)
    with Client(socket) as rpc:
        assert rpc.call('pane.list', {'session': terminal['session']})[0]['pid'] == terminal['pid']
        rpc.call('daemon.stop', {})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--desktop', type=Path, required=True)
    parser.add_argument('--scratch', type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='engine-window-', dir=args.scratch) as name, ExitStack() as processes:
        verify(args.binary.resolve(), args.desktop.resolve(), Path(name), processes)
    print('Preserved engine window responsiveness and terminal continuity PASS')


if __name__ == '__main__':
    main()
