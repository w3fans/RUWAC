#!/usr/bin/env python3
"""Check the real CLI and private graph with a generated Codex process and audio devices."""
import argparse
import contextlib
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import time
import uuid

from local_voice_audio import sink_objects


def run(binary):
    scripts = Path(__file__).resolve().parents[3] / 'scripts'
    bridge = runpy.run_path(str(scripts / 'voice-audio.py'))
    remote = runpy.run_path(str(scripts / 'remote-agent.py'))
    wait, pactl = bridge['wait_for'], bridge['pactl']
    with contextlib.ExitStack() as cleanup:
        root = Path(cleanup.enter_context(tempfile.TemporaryDirectory(dir='/tmp')))
        endpoint = remote['voice_path']('voice_' + uuid.uuid4().hex)
        remote['prepare_voice_settings'](endpoint)
        cleanup.callback(shutil.rmtree, endpoint)
        graph = root / 'desktop'
        graph.mkdir(mode=0o700)
        desktop, children = bridge['start_graph'](
            graph, '', sink_objects().replace('fixture_speaker', 'ruwac_voice_speaker'), cleanup)
        wait(lambda: 'fixture_mic.monitor' in pactl(desktop, 'list', 'short', 'sources'), children)
        assert pactl(desktop, 'load-module', 'module-remap-source', 'master=fixture_mic.monitor',
                     'source_name=ruwac_voice_mic').isdigit()
        wait(lambda: bridge['has_devices'](desktop, 'ruwac_voice_mic', 'ruwac_voice_speaker'), children)
        fake = root / 'codex'
        fake.write_text('''#!/usr/bin/python3 -I
import os, sys
assert sys.argv[1:] == ['-c', 'audio.microphone="PipeWire Sound Server"',
                       '-c', 'audio.speaker="PipeWire Sound Server"', 'resume', '--all']
print(os.environ['PIPEWIRE_REMOTE'], flush=True)
sys.stdin.buffer.read(1)
''')
        fake.chmod(0o700)
        env = dict(HOME=str(root), PATH=f'{root}:/usr/bin:/bin', XDG_RUNTIME_DIR=str(root))
        cmd = [binary, 'codex-voice']
        assert subprocess.run([*cmd, '--check'], env=env, capture_output=True, timeout=5).returncode
        env.update(PULSE_SERVER=f'unix:{endpoint}/pulse', PULSE_COOKIE=str(endpoint / 'cookie'),
                   ALSA_CONFIG_PATH=str(endpoint / 'alsa.conf'))
        subprocess.run([*cmd, '--check'], env=env, timeout=5, check=True)
        app = cleanup.enter_context(subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env))
        cleanup.callback(app.kill)
        socket = Path(app.stdout.readline().decode().strip())
        assert socket.name == 'ruwac-voice' and socket.parents[2].name.startswith('ruwac-codex-')
        assert not socket.exists()
        alias = endpoint / 'pulse'
        alias.symlink_to(graph / 'pulse')
        time.sleep(.4)
        assert not socket.exists(), 'An unrelated socket must not activate audio'
        alias.unlink()
        for _ in range(2):
            target = endpoint / ('pulse-audio_' + uuid.uuid4().hex)
            os.link(graph / 'pulse', target)
            alias.symlink_to(target.name)
            local = dict(env, PULSE_SERVER='unix:' + str(socket.parents[1] / 'pulse'))
            wait(lambda: socket.is_socket() and bridge['has_devices'](
                local, 'ruwac_voice_mic', 'ruwac_voice_speaker'), [app, *children])
            alias.unlink()
            target.unlink()
            wait(lambda: not socket.parents[1].exists(), [app, *children])
            assert app.poll() is None
        app.stdin.close()
        assert app.wait(timeout=4) == 0
        wait(lambda: not socket.parents[2].exists(), children)
        print('PASS isolated Codex launch, invalid socket refusal, two activations, revocation and exit')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', required=True, type=Path)
    run(parser.parse_args().binary.resolve())
