#!/usr/bin/env python3
"""Exercise confirmed restart through a private, authenticated OpenSSH PTY."""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import pwd
import shlex
import socket
import subprocess
import tempfile

from confirmed_engine_restart import confirm_from_terminal, engine, fixture_env, request, session
from spike import eventually


@contextmanager
def ssh_peer(root, binary, target):
    user = pwd.getpwuid(os.getuid()).pw_name
    for role in ('host', 'client'):
        subprocess.run(['/usr/bin/ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', root / role],
                       check=True, timeout=5)
    with socket.socket() as reserve:
        reserve.bind(('127.0.0.1', 0))
        port = reserve.getsockname()[1]
    authorized = root / 'authorized_keys'
    authorized.write_bytes((root / 'client.pub').read_bytes())
    authorized.chmod(0o600)
    known_hosts = root / 'known_hosts'
    public_key = (root / 'host.pub').read_text().split()[:2]
    known_hosts.write_text(f'[127.0.0.1]:{port} ' + ' '.join(public_key) + '\n')

    forced = root / 'force-restart'
    expected = [str(binary), '--socket', str(target), 'engine', 'restart']
    forced.write_text('#!/usr/bin/python3\nimport os, shlex\n'
                      f'expected = {expected!r}\n'
                      'if shlex.split(os.environ.get("SSH_ORIGINAL_COMMAND", "")) != expected:\n'
                      '    raise SystemExit(126)\n'
                      'for key in list(os.environ):\n'
                      '    if key.startswith("RUWAC_"):\n'
                      '        os.environ.pop(key)\n'
                      f'os.environ.update(HOME={str(root)!r}, XDG_RUNTIME_DIR={str(root)!r}, '
                      f'XDG_STATE_HOME={str(root)!r})\n'
                      'os.execv(expected[0], expected)\n')
    forced.chmod(0o700)
    server_conf = root / 'sshd.conf'
    server_conf.write_text(f'ListenAddress 127.0.0.1\nPort {port}\nHostKey {root}/host\n'
                           f'PidFile {root}/sshd.pid\nAuthorizedKeysFile {authorized}\n'
                           f'AllowUsers {user}\nForceCommand {forced}\nDisableForwarding yes\n'
                           'StrictModes yes\nPasswordAuthentication no\nKbdInteractiveAuthentication no\n'
                           'UsePAM no\nPermitTTY yes\nLogLevel ERROR\n')
    client_conf = root / 'ssh.config'
    client_conf.write_text(f'Host ruwac-verified-restart\n  HostName 127.0.0.1\n  Port {port}\n'
                           f'  User {user}\n  IdentityFile {root}/client\n  IdentitiesOnly yes\n'
                           f'  UserKnownHostsFile {known_hosts}\n  GlobalKnownHostsFile /dev/null\n')
    bin_dir = root / 'bin'
    bin_dir.mkdir(mode=0o700)
    ssh = bin_dir / 'ssh'
    ssh.write_text('#!/bin/sh\nexec /usr/bin/ssh -F ' + shlex.quote(str(client_conf)) + ' "$@"\n')
    ssh.chmod(0o700)
    with (root / 'ssh.log').open('wb') as log, subprocess.Popen(
        ['/usr/sbin/sshd', '-D', '-e', '-f', server_conf], stdout=log, stderr=subprocess.STDOUT,
    ) as server:
        def ready():
            assert server.poll() is None, (root / 'ssh.log').read_text(errors='replace')
            with socket.socket() as probe:
                probe.settimeout(0.3)
                return probe.connect_ex(('127.0.0.1', port)) == 0

        try:
            eventually(ready, 5)
            env = dict(fixture_env(root), PATH=f'{bin_dir}:/usr/bin:/bin')
            for key in ('SSH_AUTH_SOCK', 'SSH_AGENT_PID', 'SSH_ASKPASS'):
                env.pop(key, None)
            yield env
        except Exception as error:
            server_log = (root / 'ssh.log').read_text(errors='replace')
            if server_log:
                error.add_note(server_log)
            raise
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()


def verify(binary, root):
    with engine(binary, root / 'engine') as (original, target):
        terminal = session(target, 'Remote restart fixture')
        with ssh_peer(root, binary, target) as env:
            args = [binary, '--host', 'ruwac-verified-restart', '--remote-binary', binary,
                    '--socket', target, 'engine', 'restart']
            confirm_from_terminal(args, env, '')
            assert request(target, 'health')['pid'] == original.pid
            try:
                confirm_from_terminal(args, env, f'restart {original.pid}')
                assert original.wait(timeout=5) == 0
                assert request(target, 'health')['pid'] != original.pid
                restored = request(target, 'pane.list', {'session': terminal['session']})
                assert restored[0]['id'] == terminal['pane'] and restored[0]['restored']
            finally:
                if target.exists():
                    request(target, 'daemon.stop')
                    eventually(lambda: not target.exists())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    args = parser.parse_args()
    # OpenSSH StrictModes rejects authorized_keys below public /tmp on CI.
    runtime = Path('/run/user') / str(os.getuid())
    with tempfile.TemporaryDirectory(prefix='ruwac-ssh-restart-', dir=runtime) as name:
        verify(args.binary.resolve(), Path(name))
    print('Authenticated SSH restart cancellation, confirmation and recovery PASS')
