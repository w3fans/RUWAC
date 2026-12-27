#!/usr/bin/env python3
"""Named sessions are found across engines, including from inside a pane of
another engine (RUWAC_SOCKET set); a name held in two engines is refused."""
import argparse, json, os, subprocess, tempfile, time
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('--binary', required=True)
p.add_argument('--evidence', type=Path, required=True)
a = p.parse_args()
root = Path(tempfile.mkdtemp(prefix='engine-lookup-', dir=a.evidence)); root.chmod(0o700)
# Socket paths must stay below SUN_LEN, so the runtime directory is short.
runtime = Path(tempfile.mkdtemp(prefix='rl-')); runtime.chmod(0o700)
(root / 'runtime-path.txt').write_text(str(runtime))
engines = runtime / 'ruwac'; engines.mkdir(mode=0o700)
base = {k: v for k, v in os.environ.items() if not k.startswith('RUWAC_')}
base.update(XDG_RUNTIME_DIR=str(runtime), HOME=str(root), SHELL='/bin/sh', TERM='xterm-256color')
first, second = engines / 'control.sock', engines / 'engine-9.sock'
checks, cases, daemons = [], [], []


def record(name, check, **observations):
    checks.append(check)
    cases.append({'id': name, 'status': 'PASS', 'observations': observations})


def run(*args, socket=None, pane=None, check=True):
    env = dict(base)
    if pane:
        env['RUWAC_SOCKET'] = str(pane)  # as inherited by every pane of that engine
    argv = [a.binary] + (['--socket', str(socket)] if socket else []) + list(args)
    q = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=20)
    if check and q.returncode:
        raise AssertionError((argv, q.returncode, q.stdout, q.stderr))
    return q


def sessions(socket):
    return json.loads(run('session', 'list', '--json', socket=socket).stdout)['result']


def create(socket, name):
    return json.loads(run('session', 'create', '--name', name, '--detach', '--json',
                          socket=socket).stdout)['result']['session']


try:
    for sock in [first, second]:
        daemons.append(subprocess.Popen([a.binary, '--socket', str(sock), 'serve'], env=base,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        for _ in range(200):
            if sock.exists():
                break
            time.sleep(.05)
        assert sock.exists(), ('engine did not start', str(sock))
    d = create(first, 'd')

    # A pane of the second engine asks for "d": it lives in the first engine.
    q = run('-dmS', 'd', pane=second)
    assert d in q.stdout, q.stdout
    assert not [s for s in sessions(second) if s['name'] == 'd'], sessions(second)
    record('LOOKUP-REUSES-SESSION-IN-ANOTHER-ENGINE', 'pane of another engine reuses the existing named session',
           created_duplicates=len([s for s in sessions(second) if s['name'] == 'd']))

    # A genuinely new name from inside a pane stays in the pane's engine.
    run('-dmS', 'fresh', pane=second)
    assert [s for s in sessions(second) if s['name'] == 'fresh']
    assert not [s for s in sessions(first) if s['name'] == 'fresh']
    record('LOOKUP-NEW-SESSION-STAYS-IN-PANE-ENGINE', 'new named session from a pane is created in that pane engine',
           in_pane_engine=len([s for s in sessions(second) if s['name'] == 'fresh']),
           in_other_engine=len([s for s in sessions(first) if s['name'] == 'fresh']))

    # The same name in two engines is ambiguous: refused, with both IDs.
    d2 = create(second, 'd')
    for pane in [second, None]:
        q = run('-dmS', 'd', pane=pane, check=False)
        assert q.returncode != 0 and 'exists in 2 engines' in q.stderr, (q.stdout, q.stderr)
        assert d in q.stderr and d2 in q.stderr, q.stderr
    assert len([s for s in sessions(first) + sessions(second) if s['name'] == 'd']) == 2
    record('LOOKUP-AMBIGUOUS-NAME-REFUSED', 'name held in two engines is refused from a pane and from outside',
           refused=2, sessions_after=len([s for s in sessions(first) + sessions(second) if s['name'] == 'd']))

    q = run('-dmS', d2, pane=first)
    assert d2 in q.stdout, q.stdout
    record('LOOKUP-SESSION-ID-SELECTS-ITS-ENGINE', 'session ID selects the session in its own engine',
           selected_exact_session=d2 in q.stdout)

    listing = run('-ls', pane=second).stdout
    assert listing.count('Engine ') == 2, listing
    assert '! Session name "d" is used 2 times' in listing, listing
    rows = json.loads(run('-ls', '--json').stdout)['result']
    dup = {r['id']: r['duplicate_name'] for r in rows}
    assert dup[d] and dup[d2] and not any(dup[r['id']] for r in rows if r['name'] != 'd'), rows
    assert {r['engine_socket'] for r in rows} == {str(first), str(second)}, rows
    record('LOOKUP-LISTS-ENGINES-AND-DUPLICATES', '-ls names each engine and flags the duplicate name',
           engines=listing.count('Engine '), duplicates=sum(dup.values()))

    # Dead sessions in a non-default engine are wiped by a plain -wipe, and
    # -wipe NAME finds its session in whichever engine holds it.
    def dead(socket, name):
        sid = json.loads(run('rpc', 'session.create', '--params',
                             json.dumps({'name': name, 'argv': ['/bin/sh', '-c', 'exit 0']}),
                             socket=socket).stdout)['result']['session']
        for _ in range(100):
            panes = json.loads(run('pane', 'list', '--session', sid, '--json', socket=socket).stdout)['result']
            if panes and all(x['ended'] for x in panes):
                return sid
            time.sleep(.05)
        raise AssertionError('pane did not end')
    gone1, gone2 = dead(second, 'gone1'), dead(second, 'gone2')
    q = run('-wipe', '--json')
    total = json.loads(q.stdout)
    remaining = {x['id'] for x in sessions(first) + sessions(second)}
    assert gone1 not in remaining and gone2 not in remaining and total['removed_sessions'] >= 2, q.stdout
    assert d in remaining and d2 in remaining, remaining
    record('LOOKUP-WIPE-REMOVES-ONLY-DEAD-SESSIONS', 'plain -wipe removes dead sessions in every engine and keeps live ones',
           dead_removed=2 - len({gone1, gone2} & remaining), live_kept=len({d, d2} & remaining))
    gone3 = dead(second, 'gone3')
    run('-wipe', 'gone3', pane=first)
    assert gone3 not in {x['id'] for x in sessions(second)}
    record('LOOKUP-WIPE-NAME-FINDS-OTHER-ENGINE', '-wipe NAME from another engine pane cleans the session where it lives',
           removed=gone3 not in {x['id'] for x in sessions(second)})
    (a.evidence / 'engine-session-lookup.json').write_text(
        json.dumps({'status': 'PASS', 'checks': checks}, indent=2))
    (a.evidence / 'agent-cases.json').write_text(json.dumps(cases, indent=2) + '\n')
    print(f'Engine session lookup PASS {len(checks)} checks')
finally:
    import shutil
    for q in daemons:
        q.terminate()
        try:
            q.wait(timeout=5)
        except subprocess.TimeoutExpired:
            q.kill()
    shutil.rmtree(runtime, ignore_errors=True)
