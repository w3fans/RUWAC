#!/usr/bin/env python3
"""Exercise the CLI image-attach route through real SSH and installed Kimi.

Use the official Node-based package on an isolated Linux test worker. The
provider is launched without network access, with generated model configuration.
This tests the CLI and engine, without relying on a desktop or a provider login.
"""
import argparse
import hashlib
import json
import os
from contextlib import ExitStack
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

from remote_audio_forward import start_fixture_sshd, stop
from spike import Client, eventually
from PIL import Image

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--binary', type=Path, required=True)
parser.add_argument('--node', type=Path, required=True)
parser.add_argument('--bundle', type=Path, required=True,
                    help='Unpacked official Kimi Code npm package directory')
parser.add_argument('--evidence', type=Path, required=True)
parser.add_argument('--expect-unsupported', action='store_true',
                    help='Assert refusal and no draft on a historical engine')
args = parser.parse_args()
binary = args.binary.resolve(strict=True)
node = args.node.resolve(strict=True)
package = args.bundle.resolve(strict=True)
release = json.loads((package/'package.json').read_text())
assert release['name'] == '@moonshot-ai/kimi-code'
args.evidence.mkdir(mode=0o700, exist_ok=True)
root = Path(tempfile.mkdtemp(prefix='kimi-attach-', dir=args.evidence.resolve()))
runtime = root/'run'
runtime.mkdir(mode=0o700)
stage = root/'stage'
stage.mkdir(mode=0o700)
provider = root/'agent'
provider.mkdir(mode=0o700)
settings = provider/'.kimi-code'
settings.mkdir(mode=0o700)
(settings/'config.toml').write_text('''default_model = "fixture-image"
telemetry = false
[providers.fixture]
type = "openai"
base_url = "http://127.0.0.1:9/v1"
api_key = "isolated-fixture"
[models.fixture-image]
provider = "fixture"
model = "fixture-image"
max_context_size = 64000
capabilities = ["image_in"]
''')
modules = provider/'node_modules'/'@moonshot-ai'
modules.mkdir(parents=True, mode=0o700)
(modules/'kimi-code').symlink_to(package)
sock = root/'server.sock'
env = dict(os.environ, XDG_RUNTIME_DIR=str(runtime),
           RUWAC_STATE_FILE=str(root/'state.json'))
input_path = root/'fixture.png'
Image.new('RGB', (16, 12), (21, 85, 149)).save(input_path)
expected = hashlib.sha256(input_path.read_bytes()).hexdigest()

with ExitStack() as cleanup:
    def start(args, log_name):
        log = cleanup.enter_context((root/log_name).open('wb'))
        child = subprocess.Popen([str(x) for x in args], env=env, stdout=log, stderr=log)
        cleanup.callback(stop, child)
        return child

    def rpc(method, args=None):
        with Client(sock) as c:
            return c.call(method, args)

    daemon = start([binary, '--socket', sock, 'serve'], 'daemon.log')
    eventually(sock.exists, 5)
    helper = ''
    if not args.expect_unsupported:
        helper = subprocess.check_output(
            [binary, '--internal-kimi-clipboard-path'], env=env, text=True).strip()
        assert Path(helper, 'wl-paste').resolve() == binary
    clipboard_env = ['--setenv', 'PATH', helper+':/usr/bin:/bin',
                     '--setenv', 'RUWAC_KIMI_CLIPBOARD', '1'] if helper else []
    launch = [
        '/usr/bin/bwrap', '--die-with-parent', '--unshare-net', '--ro-bind', '/', '/',
        '--dev', '/dev', '--proc', '/proc', '--tmpfs', '/tmp', '--bind', str(provider), str(provider),
        '--clearenv', '--setenv', 'HOME', str(provider), '--setenv', 'KIMI_CODE_HOME', str(settings),
        '--setenv', 'TERM', 'xterm-256color', '--setenv', 'LANG', 'C.UTF-8',
        *clipboard_env, '--setenv', 'XDG_SESSION_TYPE', 'wayland',
        '--setenv', 'XDG_RUNTIME_DIR', str(runtime),
        '--setenv', 'KIMI_CODE_NO_AUTO_UPDATE', '1', '--setenv', 'KIMI_CODE_TRUST_WORKSPACE', '1',
        '--chdir', str(provider), '--', str(node),
        str(modules/'kimi-code/dist/main.mjs'),
    ]
    kimi = rpc('session.create', dict(name='Kimi official CLI', rows=32, cols=110, argv=launch))
    decoy_log = root/'decoy.bin'
    receiver = Path(__file__).resolve().parents[1]/'fixtures'/'receiver.py'
    decoy = rpc('session.create', dict(name='Inactive receiver',
        argv=[sys.executable, str(receiver), str(decoy_log)]))
    rpc('pane.wait', dict(pane=decoy['pane'], contains='RUWAC_RECEIVER_READY', timeout_ms=7000))
    capture = lambda: rpc('pane.capture', dict(pane=kimi['pane'], lines=100))['text']
    eventually(lambda: 'context:' in capture(), 15)
    probe = rpc('agent.probe', dict(pane=kimi['pane']))
    assert probe['process_detected'] and probe['adapter'] == 'kimi', probe
    if not args.expect_unsupported:
        assert probe['native_image_clipboard'] is True, probe
    assert '[image #1 (' not in capture()
    forced = root/'forced'
    forced.write_text('#!/bin/sh\nexport XDG_RUNTIME_DIR='+shlex.quote(str(runtime))+'\n'
                      'exec /bin/sh -c "$SSH_ORIGINAL_COMMAND"\n')
    forced.chmod(0o700)
    user, port, identity, known, _ = start_fixture_sshd(env, root, cleanup, force_command=forced)
    config = root/'ssh_config'
    config.write_text(f'Host kimi-fixture\n HostName 127.0.0.1\n Port {port}\n User {user}\n'
                      f' IdentityFile {identity}\n UserKnownHostsFile {known}\n IdentitiesOnly yes\n')
    bin_dir = root/'bin'
    bin_dir.mkdir(mode=0o700)
    ssh = bin_dir/'ssh'
    ssh.write_text('#!/bin/sh\nexec /usr/bin/ssh -F '+shlex.quote(str(config))+' "$@"\n')
    ssh.chmod(0o700)
    result = subprocess.run([binary, '--host', 'kimi-fixture', '--remote-binary', binary, '--socket', sock,
                             'image-attach', kimi['pane'], input_path, stage],
                            env={**env,'PATH':str(bin_dir)+':'+env['PATH']},
                            capture_output=True, timeout=20)
    (root/'attach.json').write_bytes(result.stdout)
    (root/'attach.stderr').write_bytes(result.stderr)
    (root/'composer.txt').write_text(capture())
    configured_draft = capture()
    cached = [p for p in (settings/'files').glob('f_*')
              if hashlib.sha256(p.read_bytes()).hexdigest() == expected]
    assert 'No session yet' in configured_draft and decoy_log.read_bytes() == b''
    if args.expect_unsupported:
        assert result.returncode != 0 and not cached and '[image #1 (' not in configured_draft
    else:
        assert result.returncode == 0, (result.stderr, probe, root)
        value = json.loads(result.stdout)['result']
        assert value['draft_attachment_observed'] and value['transfer_verified'] and value['adapter'] == 'kimi', value
        assert value['sha256'] == expected and value['submitted'] is False
        assert '[image #1 (16×12)]' in configured_draft and len(cached) == 1
    receipt = {'PASS': True, 'scope': 'authentic OpenSSH and official Kimi CLI, isolated model',
               'provider_version': release['version'], 'digest': expected, 'cached': len(cached),
               'decoy_bytes': 0, 'submitted': False, 'expected_refusal': args.expect_unsupported}
    (root/'proof.json').write_text(json.dumps(receipt)+'\n')
    print(receipt)
