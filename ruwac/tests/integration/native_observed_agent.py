#!/usr/bin/env python3
"""Exercise discovery, project search and exact navigation for a local foreground agent."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from confirmed_engine_restart import engine, fixture_env, request
from spike import eventually


def verify(binary, desktop, root):
    project = root / 'generated-project'
    project.mkdir(mode=0o700)
    foreground = root / 'codex'
    shutil.copy2('/usr/bin/cat', foreground)
    fixture = root / 'fixture'
    fixture.mkdir(mode=0o700)
    with engine(binary, root / 'runtime') as (_, socket):
        decoy = request(socket, 'session.create', {'name': 'Decoy', 'argv': ['/usr/bin/cat']})
        agent = request(socket, 'session.create', {
            'name': 'Observed agent',
            'argv': ['/usr/bin/sh', '-c', 'cd "$1" && exec "$2"', 'sh', str(project), str(foreground)],
        })
        eventually(lambda: request(socket, 'job.query', {'pane': agent['pane']})['foreground']
                   == {'pid': agent['pid'], 'command': 'codex', 'cwd': str(project)})
        env = dict(fixture_env(root / 'runtime'), GDK_BACKEND='x11', GTK_USE_PORTAL='0',
                   GSETTINGS_BACKEND='memory', GSK_RENDERER='cairo', GTK_A11Y='none')
        with (root / 'desktop.log').open('wb') as log, subprocess.Popen(
            [desktop, '--new-instance', '--socket', socket, '--session', decoy['session'],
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

            def rows_visible():
                return widget('agent-session').get('visible')

            try:
                ui('host-shortcuts', operation='header')
                try:
                    eventually(rows_visible, 8)
                except AssertionError as error:
                    raise AssertionError('The Agents menu did not list the local foreground process') from error
                assert widget('agent-session-search')['visible']
                widget('agent-session-search', fields={'agent-session-search': 'missing-project'})
                eventually(lambda: rows_visible() is False, 5)
                widget('agent-session-search', fields={'agent-session-search': 'generated-project codex'})
                eventually(rows_visible, 5)
                ui('host-shortcuts', click='agent-session')

                def selected_agent():
                    state = ui('inspect', view=1)
                    return state.get('target') == agent['pane'] and state.get('selected_tab') == 1

                eventually(selected_agent, 8)
                ui('tab-select', tab=0)
                ui('host-shortcuts', operation='header')
                eventually(rows_visible, 8)
                request(socket, 'pane.close', {'pane': agent['pane']})
                ui('host-shortcuts', click='agent-session')
                eventually(lambda: 'Foreground process changed' in (
                    widget('agent-session-status').get('text') or ''), 8)
                state = ui('inspect', view=0)
                assert state.get('selected_tab') == 0 and state.get('target') == decoy['pane']
            finally:
                if gui.poll() is None:
                    gui.terminate()
                    try:
                        gui.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        gui.kill()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--desktop', type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='ruwac-observed-agent-') as name:
        verify(args.binary.resolve(), args.desktop.resolve(), Path(name))
    print('Local agent discovery, project search and stale-pane refusal PASS')
