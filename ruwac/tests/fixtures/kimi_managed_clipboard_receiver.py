#!/usr/bin/env python3
"""Generated terminal receiver exercising the actual managed wl-paste helper."""

import os
from pathlib import Path
import struct
import subprocess
import sys
import termios
import tty


def render(image):
    marker = '' if image is None else f'[image #1 ({image[0]}×{image[1]})]'
    screen = (
        '\x1b[2J\x1b[HNo session yet\r\n'
        '╭─────────────────────────────────────╮\r\n'
        f'│ > {marker:<33}│\r\n'
        '╰─────────────────────────────────────╯\r\n'
        'context: 0%\r\n'
    )
    os.write(1, screen.encode())


def receive_png():
    kinds = subprocess.check_output(['wl-paste', '--list-types'], timeout=3)
    if kinds != b'image/png\n':
        raise ValueError(f'Unexpected image offer: {kinds!r}')
    png = subprocess.check_output(['wl-paste', '--type', 'image/png', '--no-newline'], timeout=3)
    if len(png) < 24 or png[:16] != b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR':
        raise ValueError('Clipboard reply is missing the PNG header')
    return png, struct.unpack('>II', png[16:24])


def main():
    settings = Path(sys.argv[1])
    cache = settings / 'files'
    cache.mkdir(mode=0o700)
    mode = termios.tcgetattr(0)
    tty.setraw(0)
    os.write(1, b'\x1b[?2004h')
    render(None)
    try:
        with (settings / 'input.bin').open('xb', buffering=0) as inputs:
            while (key := os.read(0, 1)):
                inputs.write(key)
                if key != b'\x16':
                    continue
                png, dimensions = receive_png()
                with (cache / 'f_fixture').open('xb') as payload:
                    payload.write(png)
                render(dimensions)
    finally:
        termios.tcsetattr(0, termios.TCSANOW, mode)


if __name__ == '__main__':
    main()
