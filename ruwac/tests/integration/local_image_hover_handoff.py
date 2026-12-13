#!/usr/bin/env python3
"""Exercise hover and deliberate input during an explicitly held nested PNG offer."""

import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import zlib

from spike import Client, Tui, eventually, exact


def frame(peer, value):
    body = json.dumps(value).encode()
    peer.sendall(struct.pack('!I', len(body)) + body)


def read_frame(peer):
    size, = struct.unpack('!I', exact(peer, 4))
    return json.loads(exact(peer, size))


def png_chunk(kind, data):
    return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--engine', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    receiver = Path(__file__).resolve().parents[1] / 'fixtures/receiver.py'
    with tempfile.TemporaryDirectory(prefix='rwh-', dir=f'/run/user/{os.getuid()}') as scratch:
        root = Path(scratch)
        env = {key: value for key, value in os.environ.items()
               if key not in ('DISPLAY', 'WAYLAND_DISPLAY', 'RUWAC_SOCKET', 'RUWAC_SESSION',
                              'RUWAC_PANE', 'RUWAC_KEYMAP', 'RUWAC_SHORTCUTS', 'STY', 'TMUX')}
        for key in ('HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_STATE_HOME', 'XDG_RUNTIME_DIR'):
            directory = root / key
            directory.mkdir(mode=0o700)
            env[key] = str(directory)
        env.update(TERM='xterm-256color', RUWAC_STATE_FILE=str(root / 'state.json'))
        offers = root / 'XDG_RUNTIME_DIR/ruwac-image-offers'
        offers.mkdir(mode=0o700)
        control = root / 'control.sock'
        image = root / 'owned.png'
        image.write_bytes(b'\x89PNG\r\n\x1a\n'
                          + png_chunk(b'IHDR', struct.pack('!IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
                          + png_chunk(b'IDAT', zlib.compress(b'\0\xff\0\0'))
                          + png_chunk(b'IEND', b''))
        image.chmod(0o600)
        agent = root / 'codex'
        shutil.copy2(sys.executable, agent)
        bootstrap = ("import os,runpy,sys;"
                     "os.write(1,b'GPT-6.1-Sol\\r\\n> Ask Codex\\r\\n');"
                     "sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')")
        args.evidence.mkdir(mode=0o700, parents=True, exist_ok=True)
        results = []
        receipt_path = args.evidence / 'local-image-hover-cases.json'
        receipt_path.write_text('[]\n')

        def record(case_id, status, **details):
            results.append({'id': case_id, 'status': status, **details})
            receipt_path.write_text(json.dumps(results, indent=2) + '\n')

        def rpc(method, params=None):
            with Client(control) as client:
                return client.call(method, params)

        with (args.evidence / 'engine.log').open('wb') as log:
            engine = subprocess.Popen([args.engine, '--socket', control, 'serve'],
                                      env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                eventually(control.exists)
                for name, mouse, should_attach in (
                    ('hover', b'\x1b[<35;2;2M', True),
                    ('shift-hover', b'\x1b[<39;2;2M', True),
                    ('drag', b'\x1b[<32;2;2M', False),
                    ('wheel', b'\x1b[<64;2;2M', False),
                ):
                    case_id = f'LOCAL-IMAGE-{name.upper()}-' + (
                        'PRESERVES-OFFER' if should_attach else 'CANCELS-OFFER'
                    )
                    receipt = root / (name + '.bin')
                    session = rpc('session.create', {'name': name,
                                  'argv': [str(agent), '-c', bootstrap, str(receiver), str(receipt)]})
                    rpc('pane.wait', {'pane': session['pane'], 'contains': 'RUWAC_RECEIVER_READY',
                                     'timeout_ms': 5000})
                    terminal = Tui(args.binary, control, session['session'],
                                   args.evidence / (name + '.pty'), env=env)
                    try:
                        eventually(lambda: b'GPT-' in terminal.data)
                        setup = b'/mouse-motion//paste-on/'
                        terminal.send(setup)
                        eventually(lambda: b'\x1b[?1003h' in terminal.data)
                        eventually(lambda: receipt.read_bytes() == setup)
                        proc = Path(f'/proc/{terminal.p.pid}/stat').read_text()
                        start = proc.rsplit(') ', 1)[1].split()[19]
                        path = offers / f'{terminal.p.pid}-{start}.sock'
                        with socket.socket(socket.AF_UNIX) as producer:
                            producer.settimeout(4)
                            producer.bind(str(path))
                            path.chmod(0o600)
                            producer.listen()
                            terminal.send(b'\x16')
                            peer, _ = producer.accept()
                            with peer:
                                peer.settimeout(4)
                                pid, uid, _ = struct.unpack('3i', peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                                assert (pid, uid) == (terminal.p.pid, os.getuid())
                                assert read_frame(peer) == {'version': 1, 'kind': 'local-image'}
                                terminal.send(mouse)
                                # The original mouse event still reaches the foreground program.
                                eventually(lambda: receipt.read_bytes() == setup + mouse)
                                offer_cancelled = False
                                if should_attach:
                                    frame(peer, {'version': 1, 'path': str(image)})
                                    result = read_frame(peer)
                                    assert result['queued'] is True and result['submitted'] is False
                                    expected = setup + mouse + b'\x1b[200~' + os.fsencode(image) + b'\x1b[201~'
                                    eventually(lambda: receipt.read_bytes() == expected)
                                else:
                                    offer_cancelled = peer.recv(1) == b''
                                    assert offer_cancelled
                                    assert receipt.read_bytes() == setup + mouse
                        actual = receipt.read_bytes()
                        record(case_id, 'PASS', observations={
                            'mouse_hex': actual[len(setup):len(setup) + len(mouse)].hex(),
                            'framed_paths': actual.count(b'\x1b[200~'),
                            'submitted': b'\r' in actual or b'\n' in actual,
                            'offer_cancelled': offer_cancelled,
                        })
                        print(case_id, 'PASS', flush=True)
                    except Exception as error:
                        record(case_id, 'FAIL', error=type(error).__name__)
                        raise
                    finally:
                        saved = args.evidence / receipt.name
                        saved.write_bytes(receipt.read_bytes())
                        terminal.finish()
            finally:
                if engine.poll() is None:
                    try:
                        rpc('daemon.stop')
                    except (OSError, EOFError):
                        engine.terminate()
                    try:
                        engine.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        engine.kill()
                        engine.wait(timeout=3)
                        raise


if __name__ == '__main__':
    main()
