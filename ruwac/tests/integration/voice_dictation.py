#!/usr/bin/env python3
"""Exercise the local dictation protocol with generated audio and no real devices."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

HELPER = Path(__file__).resolve().parents[2] / 'gui/dictation.py'


class Dictation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.model = self.root / '.local/share/RUWAC/dictation'
        self.model.mkdir(parents=True)
        (self.model / 'ggml-base.bin').touch()
        self.decoder = self.model / 'whisper-cli'
        self.decoder.write_text(f'''#!{sys.executable}
import io, sys, wave
with wave.open(io.BytesIO(sys.stdin.buffer.read()), 'rb') as clip:
    assert clip.getframerate() == 16000 and clip.getnframes() == 16000
print(" generated   draft\\nnext line")
''')
        self.decoder.chmod(0o700)
        self.path = self.root / 'generated clip.wav'

    def request(self, mode='--dictate-wav'):
        child = subprocess.Popen([sys.executable, '-I', HELPER, mode],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 env=dict(HOME=str(self.root), PATH=str(self.root),
                                          XDG_RUNTIME_DIR=str(self.root)))
        self.addCleanup(child.__exit__, None, None, None)
        if mode == '--dictate-wav':
            child.stdin.write(os.fsencode(self.path) + b'\n')
            child.stdin.flush()
        return child

    def clip(self, sample=b'\x00\x10', seconds=1):
        with wave.open(str(self.path), 'wb') as audio:
            audio.setparams((1, 2, 16000, 0, 'NONE', ''))
            audio.writeframes(sample * 16000 * seconds)

    def test_selected_file_produces_one_line_without_creating_a_recording(self):
        self.clip()
        before = list(self.root.rglob('*'))
        child = self.request()
        self.assertEqual(child.wait(timeout=5), 0)
        self.assertEqual(child.stdout.read(), b'TRANSCRIBING\ngenerated draft next line\n')
        self.assertEqual(before, list(self.root.rglob('*')))

    def test_missing_microphone_and_model_are_distinct(self):
        self.assertEqual(self.request('--dictate').wait(timeout=5), 3)
        self.decoder.unlink()
        self.assertEqual(self.request('--dictate').wait(timeout=5), 6)

    def test_silence_oversize_malformed_and_link_fail_closed(self):
        self.clip(b'\x00\x00')
        self.assertEqual(self.request().wait(timeout=5), 7)
        self.clip(seconds=61)
        self.assertEqual(self.request().wait(timeout=5), 9)
        self.path.write_bytes(b'bad')
        self.assertEqual(self.request().wait(timeout=5), 9)
        self.clip()
        self.path.symlink_to(self.path.rename(self.root / 'target.wav'))
        self.assertEqual(self.request().wait(timeout=5), 9)

    def test_closing_control_pipe_cancels_delayed_recognition(self):
        self.clip()
        self.decoder.write_text(f'#!{sys.executable}\nimport time\ntime.sleep(10)\n')
        child = self.request()
        self.assertEqual(child.stdout.readline(), b'TRANSCRIBING\n')
        child.stdin.close()
        self.assertEqual(child.wait(timeout=3), 0)
        self.assertEqual(child.stdout.read(), b'')


if __name__ == '__main__':
    unittest.main()
