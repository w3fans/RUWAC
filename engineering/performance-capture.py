#!/usr/bin/env python3
"""Collect repeat measurements with the existing real-PTY benchmark driver."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys

from verify import git


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=Path.cwd())
    p.add_argument('--binary', type=Path, required=True)
    p.add_argument('--binary-source', required=True, help='Git commit identified by the binary provenance')
    p.add_argument('--toolchain', required=True, help='Toolchain recorded in the build receipt')
    p.add_argument('--evidence', type=Path, required=True)
    p.add_argument('--repeats', type=int, choices=range(3, 11), default=3)
    p.add_argument('--keys', type=int, choices=range(60, 501), default=120,
                   metavar='60..500')
    a = p.parse_args()
    root, out, binary = a.root.resolve(), a.evidence.resolve(), a.binary.resolve(strict=True)
    if out == root or root in out.parents:
        p.error('Evidence must be outside the source tree')
    out.mkdir(mode=0o700)
    driver = root/'ruwac/tests/benchmarks/typing_latency.py'
    echo = root/'ruwac/tests/fixtures/typing_echo.py'
    sources = [driver, echo]
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    harness = {str(path.relative_to(root)):digest(path) for path in sources}
    binary_hash = digest(binary)
    harness_commit = git(root,'rev-parse','HEAD').decode().strip()
    commit = git(root,'rev-parse','--verify',a.binary_source+'^{commit}').decode().strip()
    dirty = bool(git(root, 'status','--porcelain'))
    cpu = next((line.split(':',1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                if line.startswith('model name')), platform.machine())
    identity = {'cpu':cpu,'kernel':platform.release(),'os':platform.platform(),'python':platform.python_version(),
                'toolchain':a.toolchain,'harness':harness,'workload':{'topologies':'ruwac','keys':a.keys,'panes':1,'pacing':'active'}}
    rows = []
    for n in range(a.repeats):
        evidence = out/f'run-{n+1}'
        evidence.mkdir(mode=0o700)
        with (evidence/'benchmark.log').open('xb') as log:
            subprocess.run([sys.executable,driver,'--binary',binary,'--evidence',evidence,
                            '--topologies','ruwac','--keys',str(a.keys),'--seed',str(n+1)],
                           cwd=root,stdout=log,stderr=subprocess.STDOUT,timeout=120,check=True)
        receipt, = evidence.glob('*/typing-latency.json')
        report = json.loads(receipt.read_text())
        measured = report['results']['ruwac']
        if measured['timeouts'] != 0 or measured['latency']['n'] != a.keys:
            raise ValueError('Timed-out or incomplete benchmark')
        rows.append({'tui_p50_ms':measured['latency']['p50_ms'],'tui_p99_ms':measured['latency']['p99_ms'],
                     'fixture_cpu_seconds':report['fixture_cpu_seconds'],'benchmark_sha256':digest(receipt)})
    if binary_hash != digest(binary) or harness != {str(path.relative_to(root)):digest(path) for path in sources}:
        raise ValueError('Benchmark inputs changed during measurement')
    result = {'identity':identity,'source':{'binary_commit':commit,'harness_commit':harness_commit,'dirty_harness':dirty},'artifact_sha256':binary_hash,'runs':rows}
    (out/'measurements.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__ == '__main__':
    main()
