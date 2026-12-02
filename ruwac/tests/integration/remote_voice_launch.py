#!/usr/bin/env python3
"""Exercise private agent audio settings in real PTYs on a disposable RUWAC engine."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid

from spike import Client, Tui, eventually


SETTINGS = ('PULSE_SERVER', 'PULSE_CLIENTCONFIG', 'PULSE_COOKIE',
            'ALSA_CONFIG_PATH', 'PULSE_SOURCE', 'PULSE_SINK')


def run(binary, evidence):
    source = Path(__file__).resolve().parents[3]
    if evidence == source or source in evidence.parents:
        raise ValueError('Evidence directory must be outside source')
    launcher = source / 'scripts/remote-agent.py'
    evidence.mkdir(mode=0o700, parents=True, exist_ok=True)
    evidence = Path(tempfile.mkdtemp(prefix='remote-voice-launch-', dir=evidence))
    version = subprocess.check_output([binary, '--version'], text=True).split()[-1]
    cases = []
    with contextlib.ExitStack() as cleanup:
        root = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix='rvlaunch-', dir='/tmp')))
        sock = root / 'control.sock'
        env = {key: value for key, value in os.environ.items()
               if key not in ('RUWAC_SOCKET', 'RUWAC_STATE_FILE', 'RUWAC_SESSION',
                              'RUWAC_PANE', 'STY', 'TMUX', 'BASH_ENV', 'ENV', *SETTINGS)}
        env.update(HOME=str(root), XDG_RUNTIME_DIR=str(root), XDG_STATE_HOME=str(root / 'state'),
                   TERM='xterm-256color', PATH=f'{root}:/usr/bin:/bin')
        # A generated startup file stands in for arbitrary login preferences.
        (root / 'bashrc').write_text('export PULSE_SERVER=fixture-default\n')
        bash = root / 'bash'
        bash.write_text(f'#!/bin/sh\nshift\nexec /bin/bash --rcfile {shlex.quote(str(root / "bashrc"))} -ic "$@"\n')
        bash.chmod(0o700)
        attach = root / 'launch'
        attach.write_text('#!/bin/sh\nshift 2\nexec ' +
                          shlex.join([sys.executable, '-I', str(launcher)]) + ' "$@"\n')
        attach.chmod(0o700)
        log = cleanup.enter_context((evidence / 'daemon.log').open('wb'))
        daemon = subprocess.Popen([binary, '--socket', sock, 'serve'], env=env, stdout=log, stderr=log)
        def stop():
            if daemon.poll() is None:
                daemon.terminate()
                try:
                    daemon.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    daemon.kill()
                    daemon.wait(timeout=4)
        cleanup.callback(stop)

        def rpc(method, params=None):
            with Client(sock) as client:
                return client.call(method, params)

        eventually(lambda: rpc('health')['ok'])

        def command(filename):
            code = ('import json,os,sys; from pathlib import Path; '
                    f'Path(sys.argv[1]).write_text(json.dumps({{k:os.getenv(k) for k in {SETTINGS!r}}})); '
                    'print("VOICE_FIXTURE_READY",flush=True); sys.stdin.read()')
            return 'exec ' + shlex.join([sys.executable, '-I', '-c', code, str(root / filename)])

        def args(name, code, voice=None):
            base = [str(binary), str(sock), name, code, '', version]
            return base if voice is None else base + [voice]

        def launch(name, filename, voice=None):
            view = Tui(attach, sock, '', evidence / f'{filename}.pty', env=env,
                       command=args(name, command(filename), voice))
            def dispose_view():
                if view.p.poll() is None:
                    view.finish('kill')
            try:
                eventually(lambda: b'VOICE_FIXTURE_READY' in view.data)
                assert view.finish() == 0
            finally:
                dispose_view()

        def reject(name, voice, message):
            reply = subprocess.run([sys.executable, '-I', launcher, *args(name, 'exit 1', voice)],
                                   env=env, capture_output=True, text=True, timeout=8)
            assert reply.returncode == 1 and message in reply.stderr, reply.stderr

        def session(name):
            return next(row for row in rpc('session.list') if row['name'] == name)

        ordinary = {}
        for name in ('codex', 'claude'):
            launch(name, f'{name}-ordinary')
            original = session(name)
            panes = rpc('pane.list', {'session': original['id']})
            assert len(panes) == 1 and panes[0]['pid'] and not panes[0]['ended']
            ordinary[name] = (original['id'], panes)
            settings = json.loads((root / f'{name}-ordinary').read_text())
            assert settings == {key: 'fixture-default' if key == 'PULSE_SERVER' else None
                                for key in SETTINGS}
        for name, other in [('codex', 'claude'), ('claude', 'codex')]:
            voice_id = 'voice_' + uuid.uuid4().hex
            endpoint = Path('/tmp') / f'ruwac-{voice_id}'
            endpoint.mkdir(mode=0o700)
            cleanup.callback(shutil.rmtree, endpoint)
            for filename in ('alsa.conf', 'client.conf', 'cookie'):
                (endpoint / filename).touch(mode=0o600)
            (endpoint / 'alsa.conf').chmod(0o644)
            reject(name, voice_id, 'Unsafe remote voice configuration')
            shutil.rmtree(endpoint)
            launch(name, name, voice_id)
            assert len((endpoint / 'cookie').read_bytes()) == 256
            assert (endpoint / 'client.conf').read_bytes() == b'autospawn = no\n'
            assert not (endpoint / 'pulse').exists()
            values = json.loads((root / name).read_text())
            assert values == dict(zip(SETTINGS, (
                f'unix:{endpoint}/pulse', str(endpoint / 'client.conf'),
                str(endpoint / 'cookie'), str(endpoint / 'alsa.conf'),
                'ruwac_voice_mic', 'ruwac_voice_speaker')))
            identity = session(f'{name}-{voice_id}')
            panes = rpc('pane.list', {'session': identity['id']})
            assert len(panes) == 1 and panes[0]['pid'] and not panes[0]['ended']
            reject(other, voice_id, 'Voice endpoint already belongs to a different agent')
            launch(name, f'{name}-reattach', voice_id)
            assert not (root / f'{name}-reattach').exists()
            assert identity['id'] == session(f'{name}-{voice_id}')['id']
            assert panes == rpc('pane.list', {'session': identity['id']})
            cases.append({'agent': name, 'pane_reattached': True, 'private_settings': True,
                          'unsafe_configuration_refused': True, 'cross_agent_reuse_refused': True})
        for name, (original, panes) in ordinary.items():
            restarted = f'{name}-ordinary-reattach'
            launch(name, restarted)
            assert not (root / restarted).exists(), 'Ordinary reattach restarted the agent'
            assert session(name)['id'] == original
            assert panes == rpc('pane.list', {'session': original})
        assert len(rpc('session.list')) == 4
        rpc('daemon.stop')
        daemon.wait(timeout=5)
    with binary.open('rb') as program:
        binary_sha256 = hashlib.file_digest(program, 'sha256').hexdigest()
    receipt = {'PASS': True, 'launcher_sha256': hashlib.sha256(launcher.read_bytes()).hexdigest(),
               'engine_sha256': binary_sha256, 'engine_version': version,
               'cases': cases, 'ordinary_pane_preserved': True,
               'ordinary_agents_reattached_while_voice_sessions_exist': list(ordinary),
               'scope': 'Isolated real PTYs with generated stand-ins for native agents'}
    (evidence / 'acceptance.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print(evidence)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    options = parser.parse_args()
    run(options.binary.resolve(), options.evidence.resolve())
