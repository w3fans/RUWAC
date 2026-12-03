#!/usr/bin/env python3
"""Exercise confirmed shutdown and styled recovery against disposable engines."""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import tempfile

from spike import Client, eventually


@contextmanager
def engine(binary, root):
    root.mkdir(mode=0o700, exist_ok=True)
    socket = root / 'control.sock'
    state = root / 'checkpoint.json'
    env = {name: value for name, value in os.environ.items()
           if not name.startswith('RUWAC_') and name not in ('STY', 'TMUX')}
    env.update(HOME=str(root), XDG_RUNTIME_DIR=str(root), XDG_STATE_HOME=str(root),
               RUWAC_STATE_FILE=str(state))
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
                assert control.call('daemon.stopConfirmed', token(preview))['stopped']
                assert process.wait(timeout=10) == 0

        with engine(binary, scratch / 'chosen') as (replacement, socket):
            assert replacement.pid != process.pid
            panes = request(socket, 'pane.list', {'session': selected['session']})
            assert {pane['id'] for pane in panes} == {selected['pane'], new_pane['pane']}
            assert all(pane['ended'] and pane['restored'] and pane['pid'] is None for pane in panes)
            text = request(socket, 'pane.capture', {'pane': selected['pane'], 'format': 'ansi'})['text']
            assert '\x1b[' in text and 'RESTART_HISTORY' in text

        assert other.poll() is None
        panes = request(other_socket, 'pane.list', {'session': unaffected['session']})
        assert panes[0]['pid'] == unaffected['pid'] and not panes[0]['ended']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='ruwac-restart-') as name:
        verify(args.binary.resolve(), Path(name))
    print('Confirmed engine restart preserves recovered history and unrelated processes')
