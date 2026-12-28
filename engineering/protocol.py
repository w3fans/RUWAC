#!/usr/bin/env python3
"""Check portable protocol-v0 vectors, optionally against a disposable Linux engine."""
import argparse
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
import time


def matches(expected, value):
    if isinstance(expected, dict):
        return isinstance(value, dict) and all(key in value and matches(item, value[key])
                                               for key, item in expected.items())
    return type(expected) is type(value) and expected == value


def exact(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise ValueError('truncated protocol frame')
    return data


def exchange(peer, frame):
    peer.sendall(frame)
    with peer.makefile('rb') as wire:
        size = struct.unpack('>I', exact(wire, 4))[0]
        if not 0 < size <= 1048576:
            raise ValueError('invalid protocol frame size')
        value = json.loads(exact(wire, size))
    if ('result' in value) == ('error' in value):
        raise ValueError('response must have exactly one of result and error')
    return value


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--binary', type=Path)
    p.add_argument('--evidence', type=Path)
    args = p.parse_args()
    fixture = Path(__file__).with_name('fixtures')/'protocol-v0.json'
    cases = json.loads(fixture.read_text())['cases']
    assert len({row['id'] for row in cases}) == len(cases) > 0
    for row in cases:
        frame = bytes.fromhex(row['frame_hex'])
        size = struct.unpack('>I', frame[:4])[0]
        assert size == len(frame)-4 and 0 < size <= 1048576
        assert json.loads(frame[4:]) == row['request']
    if not args.binary:
        print(json.dumps({'vectors': len(cases), 'wire_vectors': 'PASS', 'engine': 'NOT_RUN'}))
        return
    with tempfile.TemporaryDirectory(prefix='rw-wire-', dir='/tmp') as folder:
        endpoint = Path(folder)/'engine.sock'
        env = {**os.environ, 'RUWAC_STATE_FILE': str(Path(folder)/'history')}
        engine = subprocess.Popen([str(args.binary.resolve()),'--socket',str(endpoint),'serve'],env=env)
        try:
            end = time.monotonic()+3
            while not endpoint.is_socket() and time.monotonic()<end and engine.poll() is None:
                time.sleep(.01)
            with socket.socket(socket.AF_UNIX) as peer:
                peer.settimeout(3)
                peer.connect(str(endpoint))
                results = []
                for row in cases:
                    reply = exchange(peer, bytes.fromhex(row['frame_hex']))
                    assert matches(row['response'], reply), row['id']
                    results.append({'id': row['id'], 'status': 'PASS',
                                    'observations': {'correlated': reply['id'] == row['request']['id'],
                                                     'reply': 'result' if 'result' in reply else 'error'}})
        finally:
            if engine.poll() is None:
                engine.terminate()
                engine.wait(timeout=4)
    if args.evidence:
        (args.evidence/'protocol-cases.json').write_text(json.dumps(results, indent=2)+'\n')
    print(json.dumps({'vectors':len(cases), 'wire_vectors':'PASS','engine':'PASS'}))


if __name__ == '__main__':
    main()
