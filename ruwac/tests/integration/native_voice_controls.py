#!/usr/bin/env python3
"""Exercise GTK audio consent with generated agent programs.

The default mode substitutes the SSH and audio children. With
--private-runtime the fixture launches an actual loopback OpenSSH server,
agent PTYs, and virtual audio graphs. Mount that scratch directory over the
account home and /run/user/UID in an isolated namespace with no audio devices.
"""
import argparse
import contextlib
import hashlib
import json
import os
import pwd
from pathlib import Path
import re
import runpy
import shlex
import signal
import subprocess
import sys

from local_voice_audio import start_fixture_desktop, tone_test
from remote_audio_forward import start_fixture_sshd
from spike import Client, eventually


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--gui', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--backend', choices=('x11', 'wayland'), default='x11',
                        help='Use Xvfb or an isolated Wayland desktop')
    parser.add_argument('--mutter-seat', action='store_true',
                        help='Create a virtual input seat on the disposable Mutter compositor')
    parser.add_argument('--private-runtime', type=Path,
                        help='Also exercise real SSH and generated sound over the selected route')
    args = parser.parse_args()
    root = args.evidence.resolve()
    assert root == Path(os.environ['RUWAC_TEST_RUN_ROOT']).resolve()
    assert os.environ.get('WAYLAND_DISPLAY', '').startswith('ruwac-')
    runtime = Path(os.environ['XDG_RUNTIME_DIR']).resolve()
    assert runtime.parent == root
    # Register accessibility on the test bus without involving the user's
    # compositor, services or accessibility session.
    address = os.environ['DBUS_SESSION_BUS_ADDRESS']
    assert address.startswith('unix:path=') and '/run/user/' not in address
    if args.backend == 'x11':
        assert os.environ.get('RUWAC_VOICE_TEST_X11') == '1'
        assert re.fullmatch(r':\d+', os.environ['DISPLAY'])
    else:
        assert (runtime / os.environ['WAYLAND_DISPLAY']).is_socket()
    os.environ.update(GTK_A11Y='atspi', AT_SPI_BUS_ADDRESS=address, GDK_BACKEND=args.backend)
    import pyatspi
    from gi.repository import Gio, GLib

    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    if args.mutter_seat:
        assert args.backend == 'wayland' and os.environ.get('RUWAC_TEST_MUTTER_INPUT') == '1'
    env = {**os.environ, 'GSK_RENDERER': 'cairo', 'SHELL': '/bin/bash'}
    events = root / 'voice-events.jsonl'
    if not args.private_runtime:
        wrappers = root / 'bin'
        wrappers.mkdir(mode=0o700)
        env['PATH'] = str(wrappers) + os.pathsep + env['PATH']
        helpers = {
            'ssh': '''
import shlex, time
args = shlex.split(shlex.split(sys.argv[-1])[-1])
voice = args[9] if len(args) == 10 else None
record({'event': 'launch', 'agent': args[5], 'voice': voice, 'pid': os.getpid()})
print('generated SSH terminal', flush=True)
while True:
    time.sleep(1)
''',
            'python3': '''
if len(sys.argv) != 8 or sys.argv[1:3] != ['-I', '-c'] or 'def open_forward(' not in sys.argv[3]:
    os.execv('/usr/bin/python3', ['/usr/bin/python3', *sys.argv[1:]])
voice, executable, token, pid = sys.argv[4:]
assert token.startswith('transport_') and os.path.samefile(executable, GUI)
missing = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'simulate-missing-audio-tools')
if os.path.exists(missing):
    os.unlink(missing)
    sys.exit(2)
record({'event': 'start', 'voice': voice, 'pid': int(pid)})
print('READY', flush=True)
assert sys.stdin.buffer.read() == b''
record({'event': 'stop', 'voice': voice})
''',
        }
        for name, body in helpers.items():
            path = wrappers / name
            path.write_text(
                '#!/usr/bin/python3\nimport json, os, sys\n'
                f'GUI = {str(args.gui.resolve())!r}\n'
                f'def record(event):\n    with open({str(events)!r}, "a") as out:\n'
                '        out.write(json.dumps(event) + "\\n")\n' + body
            )
            path.chmod(0o700)

    inventory = Path(env['XDG_CONFIG_HOME']) / 'RUWAC/machines.json'
    inventory.parent.mkdir(mode=0o700, parents=True)
    profile = {
        'id': 'endpoint_' + '1' * 32, 'machine_id': 'machine_' + '2' * 32, 'name': 'Generated',
        'group': 'Fixture', 'protocol': 'SSH', 'server': '127.0.0.1:22',
        'username': 'fixture', 'secret_reference': '', 'favorite': False, 'last_used': 0,
        'tags': [], 'preferences': {'agent_install_missing': False, 'ruwac_install_missing': False},
    }
    sock = runtime / 'control.sock'
    fixture = root / 'fixture'
    fixture.mkdir(mode=0o700)
    seq = 0

    def request(action, **params):
        nonlocal seq
        seq += 1
        pending = fixture / 'request.tmp'
        pending.write_text(json.dumps({'seq': seq, 'action': action, **params}))
        pending.replace(fixture / 'gui-request.json')

        def response():
            answer = json.loads((fixture / 'gui-response.json').read_text())
            return (answer['result'],) if answer['seq'] == seq else None

        return eventually(response, 8)[0]

    def names(parent, name, role):
        if parent.name == name and parent.getRole() == role:
            return parent
        for child in parent:
            found = names(child, name, role)
            if found:
                return found
        return None

    def widget(name, role, timeout=5):
        try:
            return eventually(lambda: names(pyatspi.Registry.getDesktop(0), name, role), timeout)
        except AssertionError as error:
            raise AssertionError(f'GTK control not found: {name}') from error

    def press(name, role=pyatspi.ROLE_PUSH_BUTTON):
        assert widget(name, role).queryAction().doAction(0), name

    def trace():
        return [json.loads(row) for row in events.read_text().splitlines()] if events.exists() else []

    def begin(agent):
        assert request('agent-launch-dialog', operation='show')['dialog_visible']
        widget('Open', pyatspi.ROLE_PUSH_BUTTON)
        request('host-shortcuts', fields={'agent-launch-agent': agent})
        return widget('Enable audio controls in a separate agent session', pyatspi.ROLE_CHECK_BOX)

    def focus_x11(title):
        if args.backend == 'x11':
            subprocess.run(['xdotool', 'search', '--sync', '--onlyvisible', '--name', title, 'windowfocus'],
                           env=env, check=True, timeout=3)

    def start_sharing(launch):
        before = len(trace())
        press('Share microphone and speakers')
        try:
            widget('Microphone and speakers shared', pyatspi.ROLE_LABEL, 24)
        except AssertionError as error:
            raise AssertionError(f'Audio sharing did not start. Events: {trace()}') from error
        if args.private_runtime:
            assert launch['target'].is_symlink()
        else:
            assert trace()[before:] == [{'event': 'start', 'voice': launch['voice'], 'pid': launch['pid']}]

    def expect_stop(launch, before):
        if args.private_runtime:
            eventually(lambda: not (audio_runtime / 'ruwac-voice' / launch['voice']).exists(), 12)
            eventually(lambda: not launch['target'].is_symlink(), 12)
        else:
            eventually(lambda: len(trace()) > before)
            assert trace()[before:] == [{'event': 'stop', 'voice': launch['voice']}]

    media = {}
    remote_agents = {}
    with contextlib.ExitStack() as cleanup:
        if args.mutter_seat:
            interface = 'org.gnome.Mutter.RemoteDesktop'
            (seat_path,) = bus.call_sync(
                interface, '/org/gnome/Mutter/RemoteDesktop', interface, 'CreateSession',
                None, None, Gio.DBusCallFlags.NONE, 5000, None,
            ).unpack()

            def seat(method, parameters=None):
                bus.call_sync(interface, seat_path, interface + '.Session', method,
                              parameters, None, Gio.DBusCallFlags.NONE, 5000, None)

            seat('Start')
            cleanup.callback(seat, 'Stop')
            # Give headless Mutter a pointer and a keyboard before it maps
            # any windows, as the normal desktop does when a user logs in.
            seat('NotifyPointerMotionRelative', GLib.Variant('(dd)', (1., 1.)))
            key_f24 = 194  # Linux input code. No binding in the disposable compositor.
            for pressed in (True, False):
                seat('NotifyKeyboardKeycode', GLib.Variant('(ub)', (key_f24, pressed)))

        def start(argv, name):
            log = cleanup.enter_context((root / (name + '.log')).open('wb'))
            child = subprocess.Popen(argv, env=env, stdout=log, stderr=log)

            def stop():
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait(timeout=3)

            cleanup.callback(stop)
            return child

        if args.private_runtime:
            audio_runtime = Path(f'/run/user/{os.getuid()}')
            fixture_home = Path(pwd.getpwuid(os.getuid()).pw_dir)
            isolated = args.private_runtime.resolve()
            assert root in isolated.parents and isolated.samefile(audio_runtime)
            assert isolated.samefile(fixture_home), 'The owner home must be hidden in this fixture'
            pulse = audio_runtime / 'pulse/native'
            assert pulse.parent.is_dir() and not pulse.exists()
            bridge = runpy.run_path(str(Path(__file__).resolve().parents[3] / 'scripts/voice-audio.py'))
            audio_log = cleanup.enter_context((root / 'audio.log').open('wb'))
            desktop_runtime = audio_runtime / 'generated-audio'
            desktop_runtime.mkdir(mode=0o700)
            desktop, _, _ = start_fixture_desktop(bridge, desktop_runtime, cleanup, audio_log)
            os.link(desktop_runtime / 'desktop/pulse', pulse)
            cleanup.callback(pulse.unlink)
            # Fedora's unprivileged sshd cannot write a login record for
            # its PTY. The fixture allocates one for the attached agent and
            # leaves the audio control channel byte-exact.
            remote_entry = root / 'remote-entry.py'
            remote_entry.write_text('''
import os, pty, shlex
remote = os.environ['SSH_ORIGINAL_COMMAND']
argv = ['/bin/bash', '-c', remote]
if shlex.split(remote)[:2] == ['bash', '-lc']:
    raise SystemExit(os.waitstatus_to_exitcode(pty.spawn(argv)))
os.execv(argv[0], argv)
''')
            wrappers = root / 'real-ssh-bin'
            wrappers.mkdir(mode=0o700)
            openssh = wrappers / 'ssh'
            openssh.write_text('''#!/usr/bin/python3
import os, sys
args = sys.argv[1:]
if '-tt' in args:
    args = ['-T', *(word for word in args if word != '-tt')]
if '-F' not in args:
    # The disposable peer has its own identity and known-hosts file.
    args = ['-F', '/dev/null', *args]
os.execv('/usr/bin/ssh', ['/usr/bin/ssh', *args])
''')
            openssh.chmod(0o700)
            env['PATH'] = str(wrappers) + os.pathsep + env['PATH']
            user, port, identity, known, _ = start_fixture_sshd(
                env, root, cleanup, auth_root=fixture_home,
                force_command=shlex.join([sys.executable, str(remote_entry)]),
            )
            profile.update(server=f'127.0.0.1:{port}', username=user)
            profile['preferences'].update(identity_file=str(identity), known_hosts=str(known))
            remote_socket = runtime / 'remote.sock'
            start([args.binary, '--socket', remote_socket, 'serve'], 'remote-daemon')
            eventually(remote_socket.is_socket)
            standin = root / 'agent.py'
            standin.write_text("""
import json, os, sys, time
from pathlib import Path
out = Path(sys.argv[1])
pending = out.with_suffix('.tmp')
pending.write_text(json.dumps({'pid': os.getpid(), 'server': os.environ['PULSE_SERVER']}))
pending.replace(out)
while True:
    time.sleep(1)
""")
        inventory.write_text(json.dumps({'schema': 1, 'items': [profile], 'groups': []}))
        inventory.chmod(0o600)
        registry = start(['/usr/libexec/at-spi2-registryd'], 'accessibility-registry')
        def registry_ready():
            return bus.call_sync(
                'org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'NameHasOwner',
                GLib.Variant('(s)', ('org.a11y.atspi.Registry',)), None,
                Gio.DBusCallFlags.NONE, 1000, None,
            ).unpack()[0]

        eventually(registry_ready)
        assert registry.poll() is None
        start([args.binary, '--socket', sock, 'serve'], 'daemon')
        eventually(sock.is_socket)
        with Client(sock) as client:
            original = client.call('session.create', {'name': 'Original', 'argv': ['/usr/bin/sleep', '120']})
        gui = start([args.gui, '--new-instance', '--socket', sock, '--show-machines',
                     '--fixture-dir', fixture, '--session', original['session']], 'desktop')
        eventually(lambda: request('inspect').get('target'), 15)
        assert not begin(2).getState().contains(pyatspi.STATE_SENSITIVE), 'Kimi accepts voice opt-in'
        request('agent-launch-dialog', operation='cancel')
        for index, agent in enumerate(('codex', 'claude')):
            before_launch = len(trace())
            toggle = begin(index)
            assert toggle.getState().contains(pyatspi.STATE_SENSITIVE)
            assert not toggle.getState().contains(pyatspi.STATE_CHECKED)
            if args.private_runtime:
                report = root / (agent + '.json')
                request('host-shortcuts', fields={
                    'agent-launch-binary': str(args.binary),
                    'agent-launch-socket': str(remote_socket),
                    'agent-launch-command': shlex.join([sys.executable, str(standin), str(report)]),
                })
            request('agent-launch-dialog', operation='set-audio', active=True)
            eventually(lambda: toggle.getState().contains(pyatspi.STATE_CHECKED))
            press('Open')
            if args.private_runtime:
                try:
                    generated = eventually(lambda: json.loads(report.read_text()), 18)
                except AssertionError:
                    with Client(sock) as client:
                        for session in client.call('session.list'):
                            if session['name'] != 'Remote agent':
                                continue
                            for pane in client.call('pane.list', {'session': session['id']}):
                                output = client.call('pane.capture', {'pane': pane['id'], 'limit': 30})
                                print(output['text'].strip(), flush=True)
                    raise
                address = generated['server']
                match = re.fullmatch(r'unix:/tmp/ruwac-(voice_[0-9a-f]{32})/pulse', address)
                assert match, 'The remote agent did not receive a private audio endpoint'
                isolated = {'pid': generated['pid'], 'voice': match[1], 'target': Path(address[5:])}
                assert not isolated['target'].is_symlink(), 'Sharing began on launch'
                remote_agents[agent] = isolated
            else:
                eventually(lambda: len(trace()) > before_launch)
                isolated, = trace()[before_launch:]
                assert isolated['agent'] == agent and re.fullmatch('voice_[0-9a-f]{32}', isolated['voice'])
                assert len(trace()) == before_launch + 1, 'Sharing began on launch'
            eventually(lambda: request('inspect', view=1).get('target'))
            focus_x11('^RUWAC [0-9]')
            eventually(lambda: request('inspect', view=1)['active'])
            assert request('inspect', view=1)['display'] == {
                'wayland': 'GdkWaylandDisplay', 'x11': 'GdkX11Display',
            }[args.backend]
            if index == 1:
                result = request('mixed-join', view=1, tab=0)
                assert 'error' not in result, result
            request('focus-view', view=1)
            start_tab = request('inspect', view=1)['selected_tab']
            widget('While shared, the microphone stays on between turns.', pyatspi.ROLE_LABEL)
            if index == 0:
                if not args.private_runtime:
                    (root / 'simulate-missing-audio-tools').touch()
                    press('Share microphone and speakers')
                    widget('Install the local PipeWire, WirePlumber and PulseAudio tools to share audio.',
                           pyatspi.ROLE_LABEL)
                    assert len(trace()) == before_launch + 1

                start_sharing(isolated)
                before_loss = len(trace())
                witness_title = 'Generated voice focus witness'
                witness_code = """
import gi
import sys
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, GLib
window = Gtk.Window(title=sys.argv[1], default_width=360, default_height=240)
window.present()
GLib.MainLoop().run()
"""
                witness = start(['/usr/bin/env', 'GTK_A11Y=none', sys.executable,
                                 '-c', witness_code, witness_title], 'focus-witness')
                try:
                    focus_x11('^' + witness_title + '$')
                    eventually(lambda: not request('inspect', view=1)['active'])
                    assert witness.poll() is None
                    expect_stop(isolated, before_loss)
                finally:
                    witness.terminate()
                    witness.wait(timeout=4)
                focus_x11('^RUWAC [0-9]')
                eventually(lambda: request('inspect', view=1)['active'])
                request('focus-view', view=1)
                widget('Audio sharing stopped', pyatspi.ROLE_LABEL)
                if args.private_runtime:
                    assert not isolated['target'].is_symlink()
                else:
                    assert len(trace()) == before_loss + 1, 'Focus return restarted sharing'

            start_sharing(isolated)
            if index == 1:
                # The two GTK focus changes happen in the same main-loop
                # dispatch. A periodic snapshot cannot observe the loss.
                before_roundtrip = len(trace())
                assert request('voice-focus-roundtrip', view=1, other=0)['switched']
                expect_stop(isolated, before_roundtrip)
                widget('Audio sharing stopped', pyatspi.ROLE_LABEL)
                start_sharing(isolated)
            if args.private_runtime:
                remote_audio = dict(desktop, PULSE_SERVER='unix:' + str(isolated['target']))
                if agent == 'claude':
                    # Closing Codex's local tab keeps its remote process alive.
                    # Its configured socket must still reject audio while Claude
                    # has a live microphone on the very same SSH host.
                    codex = remote_agents['codex']
                    os.kill(codex['pid'], 0)
                    assert codex['target'] != isolated['target']
                    codex_audio = dict(desktop, PULSE_SERVER='unix:' + str(codex['target']))
                    denied = subprocess.run(['pactl', 'info'], env=codex_audio,
                                            capture_output=True, timeout=4)
                    assert denied.returncode != 0 and not denied.stdout, 'Codex retained access to audio'
                media[agent] = {
                    'microphone': tone_test(bridge, desktop_runtime, cleanup, audio_log, agent + '-mic',
                                            desktop, remote_audio, 'fixture_mic', 'ruwac_voice_mic', (719, 883)),
                    'speaker': tone_test(bridge, desktop_runtime, cleanup, audio_log, agent + '-speaker',
                                          remote_audio, desktop, 'ruwac_voice_speaker',
                                          'fixture_speaker.monitor', (997, 1117)),
                }
            before_switch = len(trace())
            request('switch', view=0)
            switched = request('inspect', view=0)
            assert (start_tab == switched['selected_tab']) == (index == 1)
            expect_stop(isolated, before_switch)
            with Client(sock) as client:
                assert client.call('pane.list', {'session': original['session']})[0]['pid'] == original['pid']
            assert gui.poll() is None
            if args.private_runtime:
                with Client(remote_socket) as client:
                    sessions = client.call('session.list')
                    session = next(item for item in sessions if item['name'] == f'{agent}-{isolated["voice"]}')
                    pane, = client.call('pane.list', {'session': session['id']})
                    assert not pane['ended']
                os.kill(isolated['pid'], 0)
            if index == 0:
                request('close-tab', tab=1)

        if args.private_runtime:
            # Close only the frontend. The local SSH connection and remote
            # pane survive and the new desktop must ask for audio consent.
            local_pane = request('inspect', view=1)['target']
            assert request('workspace-close')['closing']
            assert gui.wait(timeout=10) == 0
            for stale in ('gui-request.json', 'gui-response.json'):
                (fixture / stale).unlink(missing_ok=True)
            seq = 0
            restored = start([args.gui, '--new-instance', '--socket', sock,
                              '--fixture-dir', fixture], 'restored-desktop')

            def restored_view():
                for index in range(2):
                    if request('inspect', view=index).get('target') == local_pane:
                        return (index,)
                return None

            index = eventually(restored_view, 15)[0]
            request('focus-view', view=index)
            assert not isolated['target'].is_symlink()
            focus_x11('^RUWAC [0-9]')
            eventually(lambda: request('inspect', view=index)['active'])
            assert restored.poll() is None
            start_sharing(isolated)
            remote_audio = dict(desktop, PULSE_SERVER='unix:' + str(isolated['target']))
            media['restored'] = tone_test(bridge, desktop_runtime, cleanup, audio_log, 'restored-mic',
                                          desktop, remote_audio, 'fixture_mic', 'ruwac_voice_mic',
                                          (773, 947))
            entries = request('launch-contexts')['entries']
            original = next(entry for entry in entries if entry['pane'] == local_pane)
            with Client(sock) as client:
                connection = next(item for item in client.call(
                    'pane.list', {'session': original['session']},
                ) if item['id'] == local_pane)
            proc = Path('/proc') / str(connection['pid'])
            assert (proc / 'exe').resolve().name == 'ssh'
            assert (proc / 'cgroup').read_bytes() == Path('/proc/self/cgroup').read_bytes()
            os.kill(connection['pid'], signal.SIGTERM)
            expect_stop(isolated, 0)
            widget('Recreate', pyatspi.ROLE_PUSH_BUTTON)
            press('Recreate')

            def replacement():
                return next((entry for entry in request('launch-contexts')['entries']
                             if entry['provider'] == original['provider'] and entry not in entries), None)

            renewed = eventually(replacement, 15)
            with Client(sock) as client:
                client.call('pane.wait', {
                    'pane': renewed['pane'], 'contains': 'Reattaching to persistent claude session',
                    'timeout_ms': 10000,
                })
            local_pane = renewed['pane']
            index = eventually(restored_view, 15)[0]
            request('focus-view', view=index)
            assert not isolated['target'].is_symlink()
            start_sharing(isolated)
            media['reconnected'] = tone_test(bridge, desktop_runtime, cleanup, audio_log,
                                             'reconnected-mic', desktop, remote_audio,
                                             'fixture_mic', 'ruwac_voice_mic', (787, 953))
            assert request('workspace-close')['closing']
            assert restored.wait(timeout=10) == 0
            expect_stop(isolated, 0)
            with Client(remote_socket) as client:
                live, = client.call('pane.list', {'session': session['id']})
                assert live == pane and not live['ended']
            os.kill(isolated['pid'], 0)

    def digest(path):
        with path.open('rb') as binary:
            return hashlib.file_digest(binary, 'sha256').hexdigest()

    result = {
        'PASS': True, 'agents': ['codex', 'claude'], 'starts_muted': True,
        'stops_on_tab_switch': True, 'stops_on_split_focus_change': True,
        'stops_on_same_dispatch_focus_roundtrip': True,
        'stops_on_window_deactivation': True, 'focus_return_stays_muted': True,
        'original_pane_preserved': True,
        'gui_sha256': digest(args.gui),
        'test_sha256': digest(Path(__file__)),
        'mutter_virtual_seat': args.mutter_seat,
        'scope': (f'Isolated {args.backend} GTK, real OpenSSH and PipeWire with generated agents'
                  if args.private_runtime else f'Isolated {args.backend} GTK with generated SSH and audio children'),
        'generated_audio': media,
        'ssh_agent_pty': 'fixture-owned' if args.private_runtime else 'simulated SSH child',
    }
    if args.private_runtime:
        result['inactive_agent_cannot_connect_during_another_share'] = True
        result['restore_requires_fresh_consent_for_the_same_remote_pane'] = True
        result['reconnect_requires_fresh_consent_for_the_same_remote_pane'] = True
    else:
        result['missing_audio_tools_actionable'] = True
    (root / 'acceptance.json').write_text(json.dumps(result, indent=2) + '\n')


if __name__ == '__main__':
    main()
