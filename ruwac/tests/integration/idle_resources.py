#!/usr/bin/env python3
"""An idle engine must stop writing to disk and stay within CPU and memory bounds."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from spike import Client, eventually

PANES = 5
IDLE_SECONDS = 6
MAX_CPU_FRACTION = 0.05
MAX_MEMORY_MIB = 96

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--binary', required=True)
parser.add_argument('--evidence', type=Path, required=True)
args = parser.parse_args()
args.evidence.mkdir(parents=True, exist_ok=True)
root = Path(tempfile.mkdtemp(prefix='idle-', dir=args.evidence))
env = {key: value for key, value in os.environ.items() if not key.startswith('RUWAC_')}
env['XDG_STATE_HOME'] = str(root / 'state')
cases = []


def usage(pid):
    fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
    written = dict(line.split(': ') for line in Path(f'/proc/{pid}/io').read_text().splitlines())
    status = Path(f'/proc/{pid}/status').read_text()
    memory = int(next(line.split()[1] for line in status.splitlines() if line.startswith('VmRSS:')))
    return (int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK'), int(written['wchar']), memory / 1024


def record(case, observations, measured):
    cases.append({'id': case, 'status': 'PASS' if all(observations.values()) else 'FAIL',
                  'observations': observations, 'measured': measured})
    print(case, cases[-1]['status'], measured, flush=True)


socket = root / 'control.sock'
with (root / 'engine.log').open('wb') as log:
    engine = subprocess.Popen([args.binary, '--socket', str(socket), 'serve'], env=env, stdout=log, stderr=log)
try:
    eventually(socket.exists)
    with Client(socket) as client:
        panes = [
            client.call('session.create', {
                'name': f'idle-{index}',
                'argv': ['/bin/sh', '-c', 'seq 2000; echo IDLE-READY; exec sleep 600'],
            })['pane']
            for index in range(PANES)
        ]
        for pane in panes:
            client.call('pane.wait', {'pane': pane, 'contains': 'IDLE-READY', 'timeout_ms': 5000})
        saved = client.call('health')['persistence']
        eventually(lambda: not client.call('health')['persistence']['pending']
                   and client.call('health')['persistence']['checkpoint_revision'], 15)
    # No client is connected while the engine is measured.
    time.sleep(1)
    cpu_before, written_before, _ = usage(engine.pid)
    started = time.monotonic()
    time.sleep(IDLE_SECONDS)
    cpu_after, written_after, memory = usage(engine.pid)
    cpu = (cpu_after - cpu_before) / (time.monotonic() - started)
    history = [path for path in (root / 'state').rglob('*.json') if path.stat().st_size]
    history += [path for path in root.glob('*history*') if path.stat().st_size]
    record('IDLE-HISTORY-SAVED-ONCE', {'persistence_enabled': saved['enabled'], 'history_on_disk': bool(history)},
           {'files': len(history)})
    record('IDLE-ENGINE-STOPS-WRITING', {'under_one_page': written_after - written_before < 4096},
           {'bytes': written_after - written_before})
    record('IDLE-ENGINE-CPU-BOUNDED', {'within_limit': cpu <= MAX_CPU_FRACTION}, {'cpu_fraction': round(cpu, 4)})
    record('IDLE-ENGINE-MEMORY-BOUNDED', {'within_limit': memory <= MAX_MEMORY_MIB}, {'mib': round(memory, 1)})
finally:
    engine.terminate()
    engine.wait(timeout=10)
    (args.evidence / 'idle-cases.json').write_text(json.dumps(cases, indent=2) + '\n')
assert all(case['status'] == 'PASS' for case in cases)
print('Idle resources PASS', len(cases), 'cases')
