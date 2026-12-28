#!/usr/bin/env python3
"""Automatic saves write only changed terminals, survive SIGKILL, and report failures."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from spike import Client, Tui, eventually

p = argparse.ArgumentParser()
p.add_argument('--binary', required=True)
p.add_argument('--evidence', type=Path, required=True)
a = p.parse_args()
root = Path(tempfile.mkdtemp(prefix='cg-', dir=a.evidence))
root.chmod(0o700)
saves = root / 's'
saves.mkdir(mode=0o700)
sock, state, recent = root / 'c.sock', saves / 'state.json', saves / 'state.recent.json'
env = {k: v for k, v in os.environ.items() if not k.startswith('RUWAC_')}
env['RUWAC_STATE_FILE'] = str(state)
for key in ['HOME', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME']:
    path = root / key.lower()
    path.mkdir(mode=0o700)
    env[key] = str(path)
app = root / 'app.py'
app.write_text('''import sys
for n in range(int(sys.argv[2])): print(sys.argv[1], n, 'x' * 60)
print(sys.argv[1] + '-READY', flush=True)
for line in sys.stdin: print('SAW-' + line.strip(), flush=True)
''')
server, tui, checks = None, None, []


def rpc(method, params=None):
    with Client(sock) as client:
        return client.call(method, params)


def start():
    global server
    with (root / 'daemon.log').open('ab') as log:
        server = subprocess.Popen([a.binary, '--socket', str(sock), 'serve'], env=env, stdout=log, stderr=log)
    eventually(lambda: rpc('health'), 15)


def shows(pane, text):
    return text in rpc('pane.capture', {'pane': pane})['text']


def saved():
    health = rpc('health')
    return health['persistence']['checkpoint_revision'] >= health['revision']


def passed(name):
    checks.append(name)
    print(name, 'PASS', flush=True)


try:
    start()
    quiet, busy = [rpc('session.create', {'name': name, 'argv': [sys.executable, str(app), name, '6000']})
                   for name in ['QUIET', 'BUSY']]
    for row, name in [(quiet, 'QUIET'), (busy, 'BUSY')]:
        eventually(lambda: shows(row['pane'], name + '-READY'), 20)
    rpc('daemon.checkpoint')
    whole = state.read_bytes()
    assert len(whole) > 256 * 1024 and not recent.exists()

    rpc('pane.sendText', {'pane': busy['pane'], 'text': 'latest\n'})
    eventually(lambda: shows(busy['pane'], 'SAW-latest'))
    eventually(lambda: recent.exists() and saved(), 10)
    assert state.read_bytes() == whole, 'The unchanged terminal was written again'
    assert recent.stat().st_mode & 0o777 == 0o600 and recent.stat().st_size < len(whole) * 2 / 3
    passed('CHANGED-TERMINAL-ONLY')

    server.kill()
    server.wait(timeout=10)
    start()
    assert shows(busy['pane'], 'SAW-latest') and shows(quiet['pane'], 'QUIET-READY')
    passed('CHANGES-SURVIVE-SIGKILL')

    rpc('session.create', {'name': 'live', 'argv': [sys.executable, str(app), 'LIVE', '1']})
    rpc('daemon.checkpoint')
    assert not recent.exists() and b'SAW-latest' in state.read_bytes()
    live = next(s['id'] for s in rpc('session.list') if s['name'] == 'live')
    pane = rpc('pane.list', {'session': live})[0]['id']
    eventually(lambda: shows(pane, 'LIVE-READY'))
    passed('EXPLICIT-SAVE-IS-ONE-COMPLETE-FILE')

    tui = Tui(a.binary, sock, live, root / 'tui.bin', cols=150, env=env)
    warning = b'History is not being saved'
    with Client(sock) as viewer:
        viewer.call('session.attach', {'session': live, 'rows': 23, 'cols': 150})
        assert viewer.call('client.render')['history_unsaved'] is False and warning not in tui.data
        state.chmod(0o644)  # Unsafe mode: refused for every user, including root.
        rpc('pane.sendText', {'pane': pane, 'text': 'unsaved\n'})
        eventually(lambda: viewer.call('client.render').get('history_unsaved') is True, 10)
        eventually(lambda: warning in tui.data, 10)
        state.chmod(0o600)
        eventually(lambda: viewer.call('client.render').get('history_unsaved') is False, 10)
    eventually(saved, 10)
    revision = rpc('health')['revision']
    time.sleep(2.5)
    assert rpc('health')['revision'] == revision, 'Recovery left an idle engine saving repeatedly'
    passed('SAVE-FAILURE-SHOWN-UNTIL-RESOLVED')

    # Closing a terminal removes its text from both files with the next save.
    rpc('pane.close', {'pane': quiet['pane']})
    eventually(lambda: saved() and b'QUIET-READY' not in state.read_bytes(), 10)
    assert not recent.exists() or b'QUIET-READY' not in recent.read_bytes()
    passed('CLOSED-TERMINAL-LEAVES-DISK')
finally:
    if tui:
        tui.finish('kill')
    if server and server.poll() is None:
        server.terminate()
        try:
            server.wait(timeout=8)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
assert len(checks) == 5
(a.evidence / 'checkpoint-changes.json').write_text(json.dumps({'status': 'PASS', 'checks': checks}, indent=2) + '\n')
