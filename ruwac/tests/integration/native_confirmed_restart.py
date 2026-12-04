#!/usr/bin/env python3
"""Exercise the installed-style Updates restart workflow under private Xvfb."""

import argparse
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from confirmed_engine_restart import engine, fixture_env, request, session
from spike import eventually


TITLE = r'^Restart engine\?$'


def windows():
    found = subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', TITLE],
                           capture_output=True, text=True, timeout=5)
    return found.stdout.splitlines()


def keyboard(*args):
    return subprocess.run(['xdotool', *args], check=True, timeout=5)


def verify(binary, desktop, root):
    install = root / 'install'
    install.mkdir(mode=0o700)
    marker = root / 'share' / 'ruwac' / 'rpm-installation.json'
    marker.parent.mkdir(parents=True)
    marker.write_text('{"kind":"distribution"}\n')
    (install / 'ruwac').symlink_to(binary)
    gui = install / 'ruwac-desktop'
    try:
        os.link(desktop, gui)
    except OSError:
        shutil.copy2(desktop, gui)
    runtime = root / 'runtime'
    env = dict(fixture_env(runtime), GDK_BACKEND='x11', GTK_USE_PORTAL='0',
               GSETTINGS_BACKEND='memory', GSK_RENDERER='cairo', GTK_A11Y='none')
    with engine(binary, runtime) as (own, own_socket), \
            engine(binary, runtime, 'engine-chosen.sock', 'chosen-history.json') as (old, chosen_socket):
        unaffected = session(own_socket, 'Desktop management session')
        interrupted = session(chosen_socket, 'Engine selected for restart')
        with (root / 'desktop.log').open('wb') as log, subprocess.Popen(
            [gui, '--new-instance', '--socket', own_socket, '--session', unaffected['session'],
             '--fixture-dir', root], env=env, stdout=log, stderr=subprocess.STDOUT,
        ) as process:
            sequence = itertools.count(1)

            def updates(**parameters):
                assert process.poll() is None
                serial = next(sequence)
                draft = root / 'request.tmp'
                draft.write_text(json.dumps({'seq': serial, 'action': 'updates', **parameters}))
                draft.replace(root / 'gui-request.json')

                def response():
                    try:
                        reply = json.loads((root / 'gui-response.json').read_text())
                    except (OSError, ValueError):
                        return None
                    return reply['result'] if reply['seq'] == serial else None

                return eventually(response, 5)

            def prompt():
                updates(click='engine-restart-engine-chosen.sock')
                window = windows()
                return window[0] if window else None

            try:
                assert updates(operation='open')['dialog']
                keyboard('windowfocus', '--sync', eventually(prompt, 8))
                keyboard('key', 'Escape')
                eventually(lambda: not windows(), 5)
                assert request(chosen_socket, 'health')['pid'] == old.pid

                keyboard('windowfocus', '--sync', eventually(prompt, 8))
                keyboard('type', '--clearmodifiers', f'restart {old.pid}')
                keyboard('key', 'Return')
                assert old.wait(timeout=15) == 0
                eventually(lambda: 'Recovered 1 ended session(s)' in updates()['status'], 15)
                assert request(chosen_socket, 'health')['pid'] != old.pid
                panes = request(chosen_socket, 'pane.list', {'session': interrupted['session']})
                assert panes[0]['id'] == interrupted['pane'] and panes[0]['restored']
                assert request(own_socket, 'health')['pid'] == own.pid
                panes = request(own_socket, 'pane.list', {'session': unaffected['session']})
                assert panes[0]['pid'] == unaffected['pid'] and not panes[0]['ended']
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                if chosen_socket.exists():
                    request(chosen_socket, 'daemon.stop')
                    eventually(lambda: not chosen_socket.exists())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--desktop', type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='ruwac-restart-ui-') as name:
        verify(args.binary.resolve(), args.desktop.resolve(), Path(name))
    print('Desktop restart cancellation, confirmation and independent engine continuity PASS')
