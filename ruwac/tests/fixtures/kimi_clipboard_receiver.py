"""Generated Kimi-shaped PTY consumer of the owned Wayland fixture clipboard."""
import os
from pathlib import Path
import subprocess
import sys
import tty

assert os.environ.get('WAYLAND_DISPLAY') == 'ruwac-test'
assert os.environ.get('RUWAC_TEST_MUTTER_INPUT') == '1'
log = Path(sys.argv[1])
tty.setraw(0)
draft = '╭────────────────────────────╮\r\n│ >                          │\r\n╰────────────────────────────╯\r\ncontext: 0%'
os.write(1, ('\x1b[?2004h' + draft).encode())
count = 0
with log.open('wb', buffering=0) as inputs:
    while data := os.read(0, 4096):
        inputs.write(data)
        for key in data:
            if key != 0x16:
                continue
            if log.with_name('expect-text-only').is_file():
                formats = subprocess.check_output(['wl-paste', '--list-types'], text=True, timeout=6).splitlines()
                assert any(kind.startswith('text/plain') for kind in formats), formats
                assert not any(kind.startswith('image/') for kind in formats), formats
                log.with_name('text-clipboard-verified').touch()
                continue
            image = subprocess.check_output(
                ['wl-paste', '--no-newline', '--type', 'image/png'], timeout=6)
            assert image.startswith(b'\x89PNG\r\n\x1a\n')
            count += 1
            attached = log.with_name(f'agent-clipboard-{count}.png')
            temp = attached.with_suffix('.tmp')
            temp.write_bytes(image)
            temp.replace(attached)
