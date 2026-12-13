#!/usr/bin/env python3
"""Verify endpoint certificate trust when copying a machine in an owned GTK test seat."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from spike import Client, eventually

parser = argparse.ArgumentParser(description=__doc__)
for name in ('binary', 'gui', 'evidence'):
    parser.add_argument('--' + name, type=Path, required=True)
args = parser.parse_args()
assert os.environ.get('WAYLAND_DISPLAY') == 'ruwac-test'
assert os.environ.get('RUWAC_TEST_MUTTER_INPUT') == '1'
root = Path(tempfile.mkdtemp(prefix='trust-copy-', dir=os.environ['XDG_RUNTIME_DIR']))
socket = root/'daemon.sock'
env = {**os.environ, 'RUWAC_STATE_FILE':str(root/'state.json')}
for key in ('HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME'):
    path = root/key
    path.mkdir(mode=0o700)
    env[key] = str(path)
for key in ('RUWAC_SOCKET', 'RUWAC_PANE', 'RUWAC_SESSION'):
    env.pop(key, None)
sequence = 0

def command(action, **query):
    global sequence
    sequence += 1
    pending = root/'gui-request.tmp'
    pending.write_text(json.dumps(dict(seq=sequence, action=action, **query)))
    pending.replace(root/'gui-request.json')

    def response():
        try:
            row = json.loads((root/'gui-response.json').read_text())
            if row['seq'] == sequence:
                return row['result']
        except (OSError, ValueError):
            pass
        status = desktop.poll()
        if status is not None:
            raise RuntimeError(f'Desktop exited with status {status} during {action}')
        return None

    try:
        return eventually(response, 12)
    except AssertionError as error:
        raise AssertionError(f'No desktop response to {action} (request {sequence})') from error

def editor(**query):
    result = command('profile-editor', **query)
    assert result.get('error') is None, result.get('error')
    if query['operation'] != 'layout':
        assert result.get('applied'), f"Machine editor did not handle {query['operation']}"
    return result

def edit():
    # The isolated inventory contains just this machine and its linked endpoints.
    editor(operation='edit', response='keep')
    eventually(lambda: editor(operation='layout')['dialogs'], 10)

pin = 'pin-sha256:'+'1'*64+'@3389:192.0.2.10'
sibling_pin = 'pin-sha256:'+'2'*64+'@3390:192.0.2.10'
ca_file = str(root/'generated-ca.pem')
name = 'Generated RDP copy'
args.evidence.mkdir(mode=0o700, exist_ok=True)
with (args.evidence/'daemon.log').open('wb') as daemon_log, (args.evidence/'gui.log').open('wb') as gui_log:
    daemon = subprocess.Popen([args.binary, '--socket', socket, 'serve'], env=env,
                              stdout=daemon_log, stderr=subprocess.STDOUT)
    desktop = None
    try:
        eventually(socket.exists)
        # Keep the editor window alive independently of the test user's login shell.
        with Client(socket) as daemon_rpc:
            terminal = daemon_rpc.call('session.create', {
                'name': 'Generated certificate copy seat', 'argv': ['/usr/bin/sleep', '300'],
            })
        desktop = subprocess.Popen(
            [args.gui, '--new-instance', '--socket', socket, '--session', terminal['session'],
             '--show-machines', '--fixture-dir', root],
            env=env, stdout=gui_log, stderr=subprocess.STDOUT,
        )
        eventually(lambda: command('inspect').get('target'), 20)
        # Let Wayland map the editor and establish text-input focus before saving.
        editor(operation='new', response='keep', fields={'0':name,'3':'192.0.2.10','10':pin,'26':1})
        eventually(lambda: any(d['fields'] for d in editor(operation='layout')['dialogs']), 10)
        created = editor(operation='inspect')
        assert any(item['name'] == name for item in created['items']), 'Generated machine was not saved'
        edit()
        editor(operation='inspect', response='endpoint', fields={'3':'192.0.2.10:3390','10':sibling_pin,'26':2})
        edit()
        original = editor(operation='inspect', response='endpoint', fields={'3':'192.0.2.10:3391','10':ca_file})
        original = {item['server']:item for item in original['items'] if item['name']==name}
        assert len(original) == 3
        assert original['192.0.2.10']['preferences']['trust'] == pin
        assert original['192.0.2.10:3390']['preferences']['trust'] == sibling_pin
        edit()
        copied = editor(operation='inspect', response='duplicate')
        current = {item['server']:item for item in copied['items'] if item['name']==name}
        assert current == original
        copies = {item['server']:item for item in copied['items'] if item['name']==name+' (copy)'}
        assert copies.keys() == original.keys()
        def trust(items, server):
            return items[server].get('preferences',{}).get('trust','')
        source_endpoints = {item['id'] for item in original.values()}
        copied_endpoints = {item['id'] for item in copies.values()}
        source_machines = {item['machine_id'] for item in original.values()}
        copied_machines = {item['machine_id'] for item in copies.values()}
        result = {
            'primary_pin_removed': trust(copies,'192.0.2.10') == '',
            'sibling_pin_removed': trust(copies,'192.0.2.10:3390') == '',
            'ca_file_preserved': trust(copies,'192.0.2.10:3391') == ca_file,
            'original_profiles_preserved': current == original,
            'new_endpoint_ids': (len(copied_endpoints) == len(copies)
                                 and '' not in copied_endpoints
                                 and copied_endpoints.isdisjoint(source_endpoints)),
            'independent_machine_id': (len(copied_machines) == 1
                                       and '' not in copied_machines
                                       and copied_machines.isdisjoint(source_machines)),
        }
        result['PASS'] = all(result.values())
        (args.evidence/'copy-trust.json').write_text(json.dumps(result,indent=2)+'\n')
        cases = []
        for case, keys in (
            ('NATIVE-RDP-MACHINE-COPY-CLEARS-ENDPOINT-PINS',
             ('primary_pin_removed', 'sibling_pin_removed', 'new_endpoint_ids', 'independent_machine_id')),
            ('NATIVE-RDP-MACHINE-COPY-PRESERVES-CA-AND-SOURCE',
             ('ca_file_preserved', 'original_profiles_preserved')),
        ):
            observations = {key: result[key] for key in keys}
            cases.append({'id': case, 'status': 'PASS' if all(observations.values()) else 'FAIL',
                          'observations': observations})
        (args.evidence/'acceptance.json').write_text(json.dumps({'cases': cases}, indent=2)+'\n')
        assert result['PASS'], result
        print(result)
    except Exception:
        for log in ('gui.log', 'daemon.log'):
            tail = (args.evidence / log).read_bytes()[-4096:]
            if tail:
                print(f'{log}:\n{tail.decode(errors="replace")}', flush=True)
        raise
    finally:
        for process in (desktop, daemon):
            if process and process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
