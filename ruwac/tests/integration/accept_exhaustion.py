#!/usr/bin/env python3
"""A descriptor shortage must not end the engine or the terminals it owns."""
import argparse
import hashlib
import json
import os
import resource
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from spike import Client, eventually

LIMIT = 40

parser = argparse.ArgumentParser()
parser.add_argument('--binary', required=True)
parser.add_argument('--evidence', type=Path, required=True)
args = parser.parse_args()

# Keep the socket path short, whatever the evidence directory is.
root = Path(tempfile.mkdtemp(prefix='rw-accept-', dir='/tmp'))
sock = root / 's'
env = {key: value for key, value in os.environ.items() if not key.startswith('RUWAC_')}
env.update(HOME=str(root), RUWAC_STATE_FILE=str(root / 'state.json'))


def limit_descriptors():
    resource.setrlimit(resource.RLIMIT_NOFILE, (LIMIT, LIMIT))


def rpc(method, params=None):
    with Client(sock) as client:
        return client.call(method, params)


def ready():
    assert engine.poll() is None, 'engine did not start'
    try:
        return rpc('health')
    except (OSError, EOFError):
        return None


def descriptors():
    return len(os.listdir(f'/proc/{engine.pid}/fd'))


def started(process):
    """Kernel start time, which stays the same when a shell execs a program."""
    try:
        return Path(f'/proc/{process}/stat').read_text().rsplit(')', 1)[1].split()[19]
    except (FileNotFoundError, ProcessLookupError):
        return None


def terminal_runs():
    return started(pid) == born


clients = []
log = (root / 'engine.log').open('w+b')
engine = subprocess.Popen([args.binary, '--socket', str(sock), 'serve'], env=env,
                          stdout=log, stderr=log, preexec_fn=limit_descriptors)
try:
    eventually(ready, 15)
    created = rpc('session.create', {'name': 'kept', 'argv': [
        '/bin/sh', '-c', 'read line; echo "GOT-$line"; sleep 60']})
    pid, pane = created['pid'], created['pane']
    born = started(pid)
    assert born

    with Client(sock) as connected:
        assert connected.call('health')['live_panes'] == 1
        # More waiting clients than the engine has descriptors left.
        for _ in range(LIMIT):
            client = socket.socket(socket.AF_UNIX)
            client.settimeout(2)
            clients.append(client)
            try:
                client.connect(str(sock))
            except OSError:
                break
        eventually(lambda: engine.poll() is not None or descriptors() >= LIMIT, 5)
        time.sleep(0.5)
        assert engine.poll() is None, 'an accept error ended the engine'
        assert terminal_runs(), 'an accept error ended a terminal program'
        # An already connected client keeps full control meanwhile.
        connected.call('pane.sendText', {'pane': pane, 'text': 'input\n'})
        eventually(lambda: 'GOT-input' in connected.call('pane.capture', {'pane': pane})['text'], 5)

    for client in clients:
        client.close()
    clients.clear()
    # New clients are served again without restarting anything.
    health = eventually(ready, 10)
    assert health['pid'] == engine.pid and health['live_panes'] == 1
    assert terminal_runs()
    log.flush()
    reports = (root / 'engine.log').read_text().count('cannot accept a client')
    assert reports >= 1, 'the shortage was not reported'
    rpc('daemon.stop')
    assert engine.wait(timeout=10) == 0
    receipt = {'cases': [{'id': 'ENGINE-ACCEPT-DESCRIPTOR-EXHAUSTION', 'status': 'PASS',
                          'engine_kept': True, 'terminal_process_kept': True,
                          'connected_client_kept': True, 'new_clients_served_after': True}],
               'descriptor_limit': LIMIT,
               'sha256': hashlib.sha256(Path(args.binary).read_bytes()).hexdigest()}
    (args.evidence / 'accept-exhaustion.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps(receipt, indent=2))
finally:
    for client in clients:
        client.close()
    if engine.poll() is None:
        engine.kill()
        engine.wait(timeout=5)
    log.close()
    shutil.rmtree(root, ignore_errors=True)
