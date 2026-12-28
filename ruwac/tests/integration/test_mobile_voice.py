#!/usr/bin/env python3
"""The mobile voice adapter must refuse every launch it cannot verify.

A generated executable answers the engine queries and generated processes stand
in for the agent and the audio tools. No microphone, speaker or engine is used.
"""
import contextlib
import json
import os
from pathlib import Path
import runpy
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

SCRIPTS = Path(__file__).resolve().parents[3] / 'scripts'
HOST = runpy.run_path(str(SCRIPTS / 'linux-voice-pcm-host.py'))
VOICE = 'a' * 8


class MobileVoice(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='voice-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.engine = socket.socket(socket.AF_UNIX)
        self.addCleanup(self.engine.close)
        self.engine.bind(str(self.root / 'engine.sock'))
        self.endpoint = self.root / 'voice'
        self.agent = self.start_agent()
        foreground = {'pid': self.agent.pid, 'command': 'codex', 'cwd': '/'}
        self.target = {'session': 's', 'window': 'w', 'pane': 'p', 'pid': 7, 'started_ms': 9,
                       'foreground': foreground}
        self.job = {**self.target, 'phase': 'running', 'pane_ended': False, 'session_name': 'codex-' + VOICE}
        self.probe = {'pane': 'p', 'foreground_pid': self.agent.pid, 'process_detected': True, 'adapter': 'codex'}

    def start_agent(self, **changes):
        audio = {'PULSE_SERVER': f'unix:{self.endpoint}/pulse', 'PULSE_CLIENTCONFIG': f'{self.endpoint}/client.conf',
                 'PULSE_COOKIE': f'{self.endpoint}/cookie', 'ALSA_CONFIG_PATH': f'{self.endpoint}/alsa.conf',
                 'PULSE_SOURCE': 'ruwac_voice_mic', 'PULSE_SINK': 'ruwac_voice_speaker', **changes}
        process = subprocess.Popen(['/usr/bin/sleep', '60'], env={k: v for k, v in audio.items() if v is not None})
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    def review(self):
        (self.root / 'job.query').write_text(json.dumps({'result': self.job}))
        (self.root / 'agent.probe').write_text(json.dumps({'result': self.probe}))
        ruwac = self.root / 'ruwac'
        ruwac.write_text(f'#!/bin/sh\nexec cat "{self.root}/$4"\n')
        ruwac.chmod(0o700)
        return HOST['ReviewedLaunch'](ruwac, self.root / 'engine.sock', VOICE, self.endpoint, self.target)

    def refuse(self):
        with self.assertRaises(RuntimeError):
            self.review()

    def test_exact_reviewed_launch_is_accepted_and_replacement_refused(self):
        reviewed = self.review()
        reviewed.check(force=True)
        self.job['foreground'] = {**self.job['foreground'], 'pid': self.start_agent().pid}
        (self.root / 'job.query').write_text(json.dumps({'result': self.job}))
        with self.assertRaises(RuntimeError):
            reviewed.check(force=True)

    def test_another_session_pane_or_ended_launch_is_refused(self):
        original = dict(self.job)
        for change in ({'session_name': 'codex-other'}, {'pane': 'other'}, {'started_ms': 10},
                       {'phase': 'ended'}, {'pane_ended': True}, {'foreground': None}):
            with self.subTest(change=change):
                self.job = {**original, **change}
                self.refuse()

    def test_foreground_must_be_the_reviewed_agent(self):
        original = dict(self.probe)
        for change in ({'process_detected': False}, {'adapter': 'claude'}, {'foreground_pid': 1}, {'pane': 'other'}):
            with self.subTest(change=change):
                self.probe = {**original, **change}
                self.refuse()

    def test_foreground_without_its_private_audio_endpoint_is_refused(self):
        for change in ({'PULSE_SERVER': None}, {'PULSE_SERVER': 'unix:/nonexistent/pulse/native'}, {'PULSE_SOURCE': 'other'}):
            with self.subTest(change=change):
                pid = self.start_agent(**change).pid
                foreground = {**self.target['foreground'], 'pid': pid}
                self.target['foreground'] = self.job['foreground'] = foreground
                self.probe['foreground_pid'] = pid
                self.refuse()

    def test_replaced_engine_socket_is_refused(self):
        reviewed = self.review()
        (self.root / 'engine.sock').unlink()
        (self.root / 'engine.sock').write_text('not a socket')
        with self.assertRaises(RuntimeError):
            reviewed.check(force=True)

    def test_launcher_requires_a_reviewed_target(self):
        for arguments in ([], [VOICE], [VOICE, '--engine', '/x', '--ruwac', '/y']):
            result = subprocess.run([sys.executable, str(SCRIPTS / 'ruwac-mobile-voice.py'), *arguments],
                                    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, '')
            self.assertIn('A reviewed engine and foreground are required', result.stderr)

    def test_audio_is_relayed_both_ways_and_stops_at_end_of_input(self):
        with self.streams() as (client, relay, received, heard):
            thread = threading.Thread(target=relay)
            thread.start()
            os.write(client, b'microphone')
            self.assertEqual(os.read(received, 64), b'microphone')
            self.assertEqual(os.read(heard, 64), b'speaker\n')
            os.close(client)
            thread.join(5)
            self.assertFalse(thread.is_alive())

    @contextlib.contextmanager
    def streams(self):
        microphone, client = os.pipe()
        heard, speaker = os.pipe()
        received, playback_out = os.pipe()
        playback = subprocess.Popen(['/usr/bin/cat'], stdin=subprocess.PIPE, stdout=playback_out)
        capture = subprocess.Popen(['/bin/sh', '-c', 'echo speaker; exec sleep 60'], stdout=subprocess.PIPE)
        try:
            yield (client, lambda: HOST['relay'](microphone, speaker, playback, capture, [playback, capture], None),
                   received, heard)
        finally:
            for child in (playback, capture):
                child.kill()
                child.wait()
            playback.stdin.close()
            capture.stdout.close()
            for descriptor in (microphone, heard, speaker, received, playback_out):
                os.close(descriptor)


if __name__ == '__main__':
    unittest.main()
