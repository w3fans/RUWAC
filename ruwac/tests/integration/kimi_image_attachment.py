#!/usr/bin/env python3
"""Exercise RUWAC image attachment through real SSH and installed Kimi.

Use the official Node-based package on an isolated Linux test worker. The
provider is launched without network access, with generated model configuration.
Without --gui, this tests the CLI and engine. With --gui, it drives the native
Controls action under an isolated GNOME Wayland seat. No provider login is used.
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
import time
import uuid

from remote_audio_forward import start_fixture_sshd, stop
from spike import Client, eventually
from PIL import Image

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--binary', type=Path, required=True)
parser.add_argument('--gui', type=Path, help='Run the native Controls case in an owned Mutter session')
parser.add_argument('--node', type=Path, required=True)
parser.add_argument('--bundle', type=Path, required=True,
                    help='Unpacked official Kimi Code npm package directory')
parser.add_argument('--evidence', type=Path, required=True)
parser.add_argument('--expect-unsupported', action='store_true',
                    help='Assert refusal and no draft on a historical engine')
parser.add_argument('--ctrl-v', action='store_true', help='Use real Ctrl+V in the managed SSH view')
parser.add_argument('--cancel-on-tab-switch', action='store_true',
                    help='Switch away while the Ctrl+V upload is held')
args = parser.parse_args()
if (args.ctrl_v and not args.gui) or (args.cancel_on_tab_switch and not args.ctrl_v):
    parser.error('--ctrl-v requires --gui, and --cancel-on-tab-switch requires --ctrl-v')
if args.gui and (args.expect_unsupported or not os.environ.get("WAYLAND_DISPLAY", "").startswith("ruwac-")):
    parser.error("--gui requires an owned RUWAC Wayland seat and current binaries")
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

def kimi_command(clipboard_env):
    return [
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

def desktop_case(cleanup, start, rpc):
    from gi.repository import Gio, GLib
    from native_controls_actions import controls_click

    marker = root / 'launch-kimi'
    # Forward only the clipboard settings this launch received after its login
    # shell initialized. The provider still gets a clean, offline environment.
    marker.write_text(
        '#!/usr/bin/python3\nimport os\n'
        f'command = {kimi_command([])!r}\n'
        'clipboard = ["PATH", "XDG_SESSION_TYPE", "RUWAC_KIMI_CLIPBOARD"]\n'
        'extra = [part for key in clipboard if key in os.environ '
        'for part in ["--setenv", key, os.environ[key]]]\n'
        'cut = command.index("--")\n'
        'os.execv(command[0], command[:cut] + extra + command[cut:])\n'
    )
    marker.chmod(0o700)
    wrappers = root / 'bin'
    wrappers.mkdir(mode=0o700)
    (wrappers / 'ruwac').symlink_to(binary)
    ssh_home = root / 'ssh-home'
    ssh_home.mkdir(mode=0o700)
    forced = root / 'forced'
    upload_seen = root / 'upload-seen'
    upload_continue = root / 'upload-continue'
    delay = (
        'case "$SSH_ORIGINAL_COMMAND" in *RUWAC_IMAGE_READY:*)\n'
        f' touch {shlex.quote(str(upload_seen))}\n'
        f' for i in $(seq 1 200); do [ ! -f {shlex.quote(str(upload_continue))} ] || break; sleep .05; done;;\n'
        'esac\n'
    ) if args.cancel_on_tab_switch else ''
    forced.write_text(
        '#!/bin/sh\n'
        f'export HOME={shlex.quote(str(ssh_home))}\n'
        f'export XDG_RUNTIME_DIR={shlex.quote(str(runtime))} RUWAC_SOCKET={shlex.quote(str(sock))}\n'
        f'export PATH={shlex.quote(str(wrappers))}:/usr/bin:/bin\n'
        + delay + 'exec /bin/sh -c "$SSH_ORIGINAL_COMMAND"\n'
    )
    forced.chmod(0o700)
    user, port, identity, known, _ = start_fixture_sshd(
        env, root, cleanup, force_command=forced, permit_tty=True,
    )
    fixture = Path(__file__).resolve().parents[1] / 'fixtures'
    gui_env = dict(os.environ, GSETTINGS_BACKEND='memory', GTK_USE_PORTAL='0', GTK_A11Y='none')
    for key in ('HOME', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME'):
        folder = root / key
        folder.mkdir(mode=0o700)
        gui_env[key] = str(folder)
    inventory = Path(gui_env['XDG_CONFIG_HOME']) / 'RUWAC'
    inventory.mkdir(mode=0o700)
    profile = {
        'id': 'endpoint_' + uuid.uuid4().hex, 'machine_id': 'machine_' + uuid.uuid4().hex,
        'name': 'Generated Kimi endpoint', 'group': 'Fixture', 'protocol': 'SSH',
        'server': f'127.0.0.1:{port}', 'username': user, 'secret_reference': 'generated-unused',
        'favorite': False, 'last_used': 0, 'tags': [],
        'preferences': {'identity_file': str(identity), 'known_hosts': str(known)},
    }
    library = inventory / 'machines.json'
    library.write_text(json.dumps({'schema': 1, 'items': [profile], 'groups': []}))
    library.chmod(0o600)
    local_stage = root / 'desktop-stage'
    local_stage.mkdir(mode=0o700)
    decoy_log = root / 'decoy.bin'
    decoy = rpc('session.create', {'name': 'Inactive receiver',
        'argv': [sys.executable, str(fixture / 'receiver.py'), str(decoy_log)]})
    rpc('pane.wait', {'pane': decoy['pane'], 'contains': 'RUWAC_RECEIVER_READY', 'timeout_ms': 7000})
    start([args.gui.resolve(strict=True), '--new-instance', '--socket', sock,
           '--session', decoy['session'], '--fixture-dir', root, '--staging-dir', local_stage],
          'gui.log', gui_env)
    start([sys.executable, fixture / 'desktop_clipboard.py', root], 'clipboard.log', gui_env)

    sequence = {}
    def command(who, action, **params):
        seq = sequence.get(who, 0) + 1
        sequence[who] = seq
        pending = root / f'{who}-request.tmp'
        pending.write_text(json.dumps(dict(seq=seq, action=action, **params)))
        pending.replace(root / f'{who}-request.json')

        def result():
            try:
                reply = json.loads((root / f'{who}-response.json').read_text())
                return reply['result'] if reply['seq'] == seq else None
            except (OSError, ValueError):
                return None

        return eventually(result, 10)

    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    service = 'org.gnome.Mutter.RemoteDesktop'
    path = bus.call_sync(service, '/org/gnome/Mutter/RemoteDesktop', service, 'CreateSession',
                         None, None, Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]

    def seat(method, argument=None):
        return bus.call_sync(service, path, service+'.Session', method, argument, None,
                             Gio.DBusCallFlags.NONE, 5000, None)

    def key(code, pressed):
        seat('NotifyKeyboardKeycode', GLib.Variant('(ub)', (code, pressed)))

    def focus(who):
        for _ in range(10):
            actual = command('gui', 'inspect')['active'] if who == 'gui' else command('peer', 'input-probe')['active']
            if actual:
                key(194, True)
                key(194, False)
                return
            key(56, True)
            key(15, True)
            key(15, False)
            key(56, False)
            time.sleep(.2)
        raise AssertionError(f'Owned display could not focus {who}')

    seat('Start')
    cleanup.callback(seat, 'Stop')
    seat('NotifyPointerMotionRelative', GLib.Variant('(dd)', (1., 1.)))
    eventually((root / 'peer-ready.json').exists)
    eventually(lambda: command('gui', 'inspect').get('target') == decoy['pane'], 20)
    focus('gui')
    assert command('gui', 'agent-launch-dialog', operation='show')['dialog_visible']
    command('gui', 'host-shortcuts', fields={'agent-launch-agent': 2})
    command('gui', 'host-shortcuts', fields={
        'agent-launch-command': shlex.quote(str(marker)),
        'agent-launch-binary': str(binary), 'agent-launch-socket': str(sock),
    })
    command('gui', 'agent-launch-dialog', operation='open')
    launch = eventually(lambda: next((row for row in command('gui', 'launch-contexts')['entries']
                                      if row['provider'] == 'kimi'), None), 20)
    session = eventually(lambda: next((row for row in rpc('session.list') if row['name'] == 'kimi'),
                                       None), 20)
    pane = rpc('pane.list', {'session': session['id']})[0]['id']

    def capture():
        return rpc('pane.capture', {'pane': pane, 'lines': 100})['text']

    eventually(lambda: 'context:' in capture(), 20)
    assert rpc('agent.probe', {'pane': pane})['native_image_clipboard']
    command('gui', 'tab-select', tab=1)
    eventually(lambda: command('gui', 'inspect', view=1)['target'] == launch['pane'])
    focus('peer')
    command('peer', 'set-png', file=input_path.name)
    focus('gui')
    command('gui', 'focus-view', view=1)
    if args.ctrl_v:
        key(29, True)
        key(47, True)
        key(47, False)
        key(29, False)

        if args.cancel_on_tab_switch:
            eventually(upload_seen.exists, 10)
            key(56, True)
            key(2, True)
            key(2, False)
            key(56, False)
            def switched():
                info = command('gui', 'inspect', view=0)
                return info['selected_tab'] == 0 and info['target'] == decoy['pane']
            eventually(switched, 10)
            upload_continue.touch()
            time.sleep(3)
            assert '[image #' not in capture() and 'No session yet' in capture()
            assert not list((settings/'files').glob('f_*'))
            assert not list((ssh_home/'.cache/ruwac/images').glob('*.png'))
            assert decoy_log.read_bytes() == b''
            receipt = {'PASS': True, 'case': 'NATIVE-KIMI-CTRL-V-SSH-TAB-CANCELLATION',
                       'input_route': 'mutter-ctrl-v-alt-1', 'stalled_ssh_upload': True,
                       'provider_version': release['version'], 'decoy_bytes': 0, 'submitted': False}
            (root/'keyboard-proof.json').write_text(json.dumps(receipt)+'\n')
            print(receipt)
            return

        eventually(lambda: '[image #1 (16×12)]' in capture(), 20)
    else:
        controls_click(command, seat, 'attach-terminal-png')
        assert command('gui', 'remote-image-dialog', operation='inspect')['open']
        denied = command('gui', 'remote-image-dialog', operation='send',
                         socket=str(sock), pane=pane, directory=str(stage), confirm=False)
        assert 'Confirm' in denied['status'] and '[image #1 (' not in capture()
        assert command('gui', 'remote-image-dialog', operation='discover', socket=str(sock), pane='')['clicked']
        eventually(lambda: 'Choose a remote pane' in command('gui', 'remote-image-dialog', operation='inspect')['status'], 20)
        assert not command('gui', 'remote-image-dialog', operation='choose', choice=decoy['pane'])['clicked']
        assert command('gui', 'remote-image-dialog', operation='choose', choice=pane)['clicked']
        command('gui', 'remote-image-dialog', operation='send',
                socket=str(sock), pane=pane, directory=str(stage), confirm=True)
        eventually(lambda: 'PNG attached to the verified remote' in command('gui', 'inspect', view=1)['status'], 25)
    draft = capture()
    assert '[image #1 (16×12)]' in draft and 'No session yet' in draft
    assert decoy_log.read_bytes() == b''
    image_dir = ssh_home / '.cache/ruwac/images' if args.ctrl_v else stage
    staged, = image_dir.glob('*.png')
    assert staged.stat().st_mode & 0o777 == 0o600 and staged.read_bytes() == input_path.read_bytes()
    cached = sum(hashlib.sha256(blob.read_bytes()).hexdigest() == expected
                 for blob in (settings/'files').glob('f_*'))
    assert cached == 1
    receipt = {'PASS': True, 'case': 'NATIVE-KIMI-CTRL-V-ORIGINAL-SSH' if args.ctrl_v else 'NATIVE-KIMI-CONTROLS-SSH',
               'input_route': 'mutter-ctrl-v' if args.ctrl_v else 'mutter-controls-click', 'managed_launch': True,
               'provider_version': release['version'], 'digest': expected, 'cached': cached,
               'decoy_bytes': 0, 'submitted': False}
    evidence_name = 'keyboard-proof.json' if args.ctrl_v else 'controls-proof.json'
    (root / evidence_name).write_text(json.dumps(receipt)+'\n')
    print(receipt)


with ExitStack() as cleanup:
    def start(args, log_name, environment=env):
        log = cleanup.enter_context((root/log_name).open('wb'))
        child = subprocess.Popen([str(x) for x in args], env=environment, stdout=log, stderr=log)
        cleanup.callback(stop, child)
        return child

    def rpc(method, args=None):
        with Client(sock) as c:
            return c.call(method, args)

    remote_env = {key: value for key, value in env.items()
                  if key not in ('DISPLAY', 'WAYLAND_DISPLAY', 'XDG_SESSION_TYPE')}
    start([binary, '--socket', sock, 'serve'], 'daemon.log', remote_env)
    eventually(sock.exists, 5)
    if args.gui:
        desktop_case(cleanup, start, rpc)
        sys.exit(0)
    helper = ''
    if not args.expect_unsupported:
        helper = subprocess.check_output(
            [binary, '--internal-kimi-clipboard-path'], env=env, text=True).strip()
        assert Path(helper, 'wl-paste').resolve() == binary
    clipboard_env = ['--setenv', 'PATH', helper+':/usr/bin:/bin',
                     '--setenv', 'RUWAC_KIMI_CLIPBOARD', '1'] if helper else []
    launch = kimi_command(clipboard_env)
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
