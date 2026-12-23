#!/usr/bin/env python3
"""A session started after `su - USER` (no XDG_RUNTIME_DIR) is found, reused and
kept by a direct login of the same user, and the other way round.

The real per-user directories are fixed paths, so each case runs in a private
mount namespace with empty /tmp and /run and never sees the user's engines."""
import argparse, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('--binary', required=True, type=Path)
p.add_argument('--evidence', type=Path, required=True)
p.add_argument('--case', choices=['su', 'direct'])
a = p.parse_args()

if not a.case:
    root = Path(tempfile.mkdtemp(prefix='login-lookup-', dir=a.evidence.resolve()))
    binary = shutil.copy2(a.binary, root / 'ruwac')
    checks = []
    for case in ['su', 'direct']:
        # Everything started inside the case ends with its PID namespace.
        q = subprocess.run(['unshare', '--map-current-user', '--keep-caps', '--mount', '--pid', '--fork',
                            '--kill-child', '--mount-proc', sys.executable, '-B',
                            str(Path(__file__).resolve()), '--case', case,
                            '--binary', str(binary), '--evidence', str(root)],
                           capture_output=True, text=True, timeout=90)
        assert q.returncode == 0, (case, q.stdout, q.stderr)
        checks += json.loads(q.stdout)
    (a.evidence / 'engine-login-lookup.json').write_text(
        json.dumps({'status': 'PASS', 'checks': checks}, indent=2))
    print(f'Engine login lookup PASS {len(checks)} checks')
    raise SystemExit

uid = os.getuid()
# Evidence may itself be below /tmp or /run: keep the inputs on a new mount.
work = Path('/mnt')
subprocess.run(['mount', '-t', 'tmpfs', 'tmpfs', work], check=True)
binary = shutil.copy2(a.binary, work / 'ruwac')
for place in ['/tmp', '/run']:
    subprocess.run(['mount', '-t', 'tmpfs', 'tmpfs', place], check=True)
login = Path(f'/run/user/{uid}')
login.mkdir(parents=True, mode=0o755)
login.chmod(0o700)
home = work / 'home'
home.mkdir(mode=0o700)
su = {'HOME': str(home), 'SHELL': '/bin/sh', 'TERM': 'xterm-256color', 'PATH': '/usr/bin:/bin'}
direct = {**su, 'XDG_RUNTIME_DIR': str(login)}
starter, other = (su, direct) if a.case == 'su' else (direct, su)
folders = {'su': Path(f'/tmp/ruwac-{uid}'), 'direct': login / 'ruwac'}
expected = folders[a.case] / 'control.sock'
unused = folders['direct' if a.case == 'su' else 'su']


def run(env, *args, check=True):
    q = subprocess.run([binary, *args], env=env, capture_output=True, text=True, timeout=20)
    if check and q.returncode:
        raise AssertionError((args, q.returncode, q.stdout, q.stderr))
    return q


def rows(env):
    return {r['name']: r['id'] for r in json.loads(run(env, '-ls', '--json').stdout)['result']}


checks = []
for env in [su, direct]:
    q = run(env, '-ls', check=False)
    assert q.returncode and 'No RUWAC engine is running' in q.stderr, (q.stdout, q.stderr)
    assert all(str(f) in q.stderr for f in folders.values()), q.stderr
checks.append('no engine: -ls says where it looked')

run(starter, '-dmS', 'd')
assert expected.exists() and not unused.exists()
first = rows(starter)
assert list(first) == ['d'] and rows(other) == first, (first, rows(other))
assert first['d'] in run(other, '-ls').stdout
checks.append('the other login lists the session')

assert first['d'] in run(other, '-dmS', 'd').stdout
run(other, '-dmS', 'e')
assert rows(starter) == rows(other) and sorted(rows(other)) == ['d', 'e'], rows(other)
assert not (unused / 'control.sock').exists()
checks.append('the other login reuses the engine for existing and new sessions')

pane = {**other, 'RUWAC_SOCKET': str(expected)}
assert rows(pane) == rows(other)
checks.append('a pane with the other login environment finds the same sessions')

# Restarting that default engine from the other login keeps its saved history.
for name in ['d', 'e']:
    run(other, 'kill-session', name)
run(other, 'rpc', 'session.create', '--params',
    json.dumps({'name': 'kept', 'argv': ['/bin/sh', '-c', 'echo saved-text']}))
for _ in range(100):
    saved = home / '.local/state/RUWAC/terminal-history.json'
    if saved.exists() and 'kept' in saved.read_text():
        break
    time.sleep(.05)
run(other, 'engine', 'stop')
for _ in range(100):
    if not expected.exists():
        break
    time.sleep(.05)
subprocess.Popen([binary, '--socket', expected, 'serve'], env=other,
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(100):
    if run(other, '-ls', '--json', check=False).returncode == 0:
        break
    time.sleep(.05)
assert 'kept' in rows(starter), rows(starter)
checks.append('restarting from the other login keeps the saved history')
print(json.dumps([f'{a.case}: {c}' for c in checks]))
