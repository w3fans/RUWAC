#!/usr/bin/env python3
"""Exercise confirmed shutdown and styled recovery against disposable engines."""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import pty
import select
import subprocess
import tempfile
import time

from spike import Client, eventually


def fixture_env(root):
    env = {name: value for name, value in os.environ.items()
           if not name.startswith('RUWAC_') and name not in ('STY', 'TMUX')}
    return dict(env, HOME=str(root), XDG_RUNTIME_DIR=str(root), XDG_STATE_HOME=str(root))


@contextmanager
def engine(binary, root, socket_name='control.sock', state_name='checkpoint.json'):
    root.mkdir(mode=0o700, exist_ok=True)
    socket = root / socket_name
    state = root / state_name
    env = dict(fixture_env(root), RUWAC_STATE_FILE=str(state))
    with (root / 'daemon.log').open('ab') as log:
        process = subprocess.Popen([binary, '--socket', socket, 'serve'], env=env,
                                   stdout=log, stderr=subprocess.STDOUT)
        try:
            eventually(lambda: socket.exists() and request(socket, 'health')['pid'] == process.pid)
            yield process, socket
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def request(socket, method, params=None):
    with Client(socket) as control:
        return control.call(method, params)


def session(socket, name):
    terminal = request(socket, 'session.create', {
        'name': name,
        'argv': ['/bin/sh', '-c', r"printf '\033[31mRESTART_HISTORY\033[0m\n'; exec cat"],
    })
    request(socket, 'pane.wait', {'pane': terminal['pane'], 'contains': 'RESTART_HISTORY',
                                  'timeout_ms': 5000})
    return terminal


def token(preview):
    return {'confirmation': preview['confirmation']}


def visible_history(client):
    # Restored grids retain colors. ANSI capture of a restored archive has an
    # established plain-text fallback, so inspect the data used by the viewer.
    marker = 'RESTART_HISTORY'
    for pane in client.call('client.render')['panes']:
        for row in pane['grid']['cells']:
            start = ''.join(cell[0] for cell in row).find(marker)
            if start >= 0:
                colors = [cell[2] for cell in row[start:start + len(marker)]]
                assert colors == [1] * len(marker), colors
                return
    raise AssertionError('The terminal marker is missing from the rendered cells')


def verify(binary, scratch):
    with engine(binary, scratch / 'other') as (other, other_socket):
        unaffected = session(other_socket, 'Unrelated fixture')
        with engine(binary, scratch / 'chosen') as (process, socket):
            selected = session(socket, 'Selected fixture')
            with Client(socket) as control:
                cancelled = control.call('daemon.restartPreview')

            with Client(socket) as control, Client(socket) as viewer:
                control.call('daemon.stopConfirmed', token(cancelled), error='STALE_CONFIRMATION')
                assert process.poll() is None
                changed = control.call('daemon.restartPreview')
                viewer.call('session.attach', {'session': selected['session'], 'rows': 24, 'cols': 80})
                control.call('daemon.stopConfirmed', token(changed), error='STALE_CONFIRMATION')
                assert process.poll() is None

                changed = control.call('daemon.restartPreview')
                new_pane = control.call('pane.create', {
                    'window': selected['window'], 'argv': ['/bin/cat'],
                })
                control.call('daemon.stopConfirmed', token(changed), error='STALE_CONFIRMATION')
                assert process.poll() is None

                # The last revision was already saved. An unsafe replacement
                # still has to fail the new durable write before process exit.
                control.call('daemon.checkpoint')
                blocked = control.call('daemon.restartPreview')
                checkpoint = Path(blocked['checkpoint']['path'])
                assert checkpoint == scratch / 'chosen' / 'checkpoint.json'
                saved = checkpoint.with_name('before-failure.json')
                checkpoint.rename(saved)
                checkpoint.symlink_to(saved)
                try:
                    control.call('daemon.stopConfirmed', token(blocked), error='CHECKPOINT')
                    assert process.poll() is None
                finally:
                    checkpoint.unlink()
                    saved.rename(checkpoint)

                preview = control.call('daemon.restartPreview')
                assert preview['pid'] == process.pid
                assert preview['attached_clients'] == 1
                assert {pane['pid'] for item in preview['sessions'] for window in item['windows']
                        for pane in window['panes']} == {selected['pid'], new_pane['pid']}
                with Client(other_socket) as mistaken:
                    mistaken.call('daemon.stopConfirmed', token(preview), error='STALE_CONFIRMATION')
                visible_history(viewer)
                assert control.call('daemon.stopConfirmed', token(preview))['stopped']
                assert process.wait(timeout=10) == 0

        with engine(binary, scratch / 'chosen') as (replacement, socket):
            assert replacement.pid != process.pid
            panes = request(socket, 'pane.list', {'session': selected['session']})
            assert {pane['id'] for pane in panes} == {selected['pane'], new_pane['pane']}
            assert all(pane['ended'] and pane['restored'] and pane['pid'] is None for pane in panes)
            with Client(socket) as viewer:
                viewer.call('session.attach', {'session': selected['session'], 'rows': 24, 'cols': 80})
                visible_history(viewer)

        assert other.poll() is None
        panes = request(other_socket, 'pane.list', {'session': unaffected['session']})
        assert panes[0]['pid'] == unaffected['pid'] and not panes[0]['ended']


def confirm_from_terminal(args, env, answer):
    master, slave = pty.openpty()
    try:
        with subprocess.Popen(args, env=env,
                              stdin=slave, stdout=slave, stderr=slave,
                              start_new_session=True) as command:
            try:
                until = time.monotonic() + 5
                output = bytearray()
                while b'to confirm' not in output and time.monotonic() < until:
                    if select.select([master], [], [], 0.1)[0]:
                        output.extend(os.read(master, 8192))
                    if command.poll() is not None:
                        break
                assert b'to confirm' in output, output.decode(errors='replace')
                os.write(master, answer.encode() + b'\n')
                assert command.wait(timeout=25) == 0
            finally:
                if command.poll() is None:
                    command.kill()
    finally:
        os.close(slave)
        os.close(master)


def verify_cli(binary, root):
    with engine(binary, root) as (original, socket):
        opened = session(socket, 'Interactive fixture')
        env = fixture_env(root)
        args = [binary, '--socket', socket, 'engine', 'restart']
        refusal = subprocess.run(args, env=env,
                                 input=b'', capture_output=True, timeout=5)
        assert refusal.returncode and b'interactive terminal' in refusal.stderr
        confirm_from_terminal(args, env, '')
        assert request(socket, 'health')['pid'] == original.pid
        try:
            confirm_from_terminal(args, env, f'restart {original.pid}')
            assert original.wait(timeout=5) == 0
            assert request(socket, 'health')['pid'] != original.pid
            panes = request(socket, 'pane.list', {'session': opened['session']})
            assert panes[0]['id'] == opened['pane'] and panes[0]['restored']
        finally:
            if socket.exists():
                request(socket, 'daemon.stop')
                eventually(lambda: not socket.exists())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='ruwac-restart-') as name:
        verify(args.binary.resolve(), Path(name))
        verify_cli(args.binary.resolve(), Path(name) / 'cli')
    print('Confirmed engine restart preserves recovered history and unrelated processes')
