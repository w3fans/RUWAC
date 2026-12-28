#!/usr/bin/env python3
"""Run the protected native clipboard fixtures in a fresh Wayland session."""
import argparse
import json
import os
import platform
from pathlib import Path
import select
import stat
import subprocess
import sys
import tempfile

from spike import eventually


def run_fixtures(args, evidence, env):
    release = platform.freedesktop_os_release()
    runtime = {
        'operating_system': release['ID'],
        'os_version': release.get('VERSION_ID'),
        'kernel': platform.release(),
        'compositor': subprocess.check_output(['mutter', '--version'], env=env, text=True).strip(),
        'gtk': subprocess.check_output(['pkg-config', '--modversion', 'gtk4'], env=env, text=True).strip(),
        'input': 'Mutter RemoteDesktop keyboard and pointer events on an isolated Wayland socket',
    }
    (evidence / 'native-environment.json').write_text(json.dumps(runtime, indent=2) + '\n')
    fixtures = Path(__file__).parent
    identities = [
        ('ssh', 'ssh_image_paste.py', ['--driver', str(args.driver), '--launch-context', 'ssh', '--controls-attach']),
        ('control-keys', 'native_control_keys.py', []),
        ('ssh-keys-direct', 'native_control_keys.py', ['--transport', 'direct-ssh']),
        ('ssh-keys-nested', 'native_control_keys.py', ['--transport', 'nested-ssh']),
        ('nested-primary', 'native_nested_clipboard.py', ['--delayed-primary-only']),
        ('cross-ssh-primary', 'native_nested_clipboard.py', ['--cross-ssh-primary']),
        ('word-selection', 'native_word_selection.py', ['--clipboard-preferences']),
        ('selection-history', 'selection_history.py', ['--plain-shell', '--edge', 'outside', '--external-unicode-primary']),
        ('kimi-selection', 'native_nested_clipboard.py', ['--kimi-node-selection']),
        ('managed-kimi-attach', 'kimi_image_attachment.py', ['--generated-provider', '--ctrl-v']),
        ('managed-kimi-cancel', 'kimi_image_attachment.py',
         ['--generated-provider', '--ctrl-v', '--cancel-on-tab-switch']),
        ('managed-kimi-controls', 'kimi_image_attachment.py', ['--generated-provider']),
        ('rdp-copy-trust', 'native_rdp_copy_trust.py', []),
        ('nonbreaking-history', 'selection_history.py', ['--plain-shell', '--nonbreaking-space']),
    ]
    identities.extend(
        (f'{agent}-{mode}', 'native_local_ctrl_v.py',
         ['--engine', str(args.binary), '--agent', agent, '--mode', mode]
         + ['--controls-attach']
         + (['--configured-paste'] if (agent, mode) == ('claude', 'direct') else [])
         + (['--replace-foreground'] if (agent, mode) == ('codex', 'direct') else []))
        for agent in ('codex', 'claude') for mode in ('direct', 'nested')
    )
    identities.extend(
        (f'kimi-{mode}', 'native_local_ctrl_v.py',
         ['--engine', str(args.binary), '--agent', 'kimi', '--mode', mode, '--controls-attach'])
        for mode in ('direct', 'nested')
    )
    if args.nested_clipboard:
        identities = [
            ('osc52-consent', 'native_nested_clipboard.py', ['--osc52-only']),
            ('application-selection', 'native_program_selection.py', []),
        ]
    if args.machine_search:
        identities = [('machine-search', 'native_machine_filters.py', [])]
    if args.web_preview:
        library = evidence / 'web-loopback.so'
        subprocess.run(['gcc', '-shared', '-fPIC', '-O2', '-o', str(library),
                        str(fixtures.parent / 'fixtures/web_loopback.c'), '-ldl'], check=True, timeout=30)
        identities = [('web-preview', 'web_ssh_preview.py', ['--translation-lib', str(library)])]
    cases = []
    case_file = evidence / 'native-cases.json'
    case_file.write_text('[]\n')
    for name, script, options in identities:
        print(f'Running native clipboard fixture {name}', flush=True)
        output = evidence / name
        output.mkdir(mode=0o700)
        process = subprocess.run(
            [sys.executable, '-E', '-B', str(fixtures / script), '--binary', str(args.binary),
             '--gui', str(args.gui), '--evidence', str(output), *options],
            env=env, check=False,
        )
        receipts = list(output.glob('*/acceptance.json'))
        if (output / 'acceptance.json').is_file():
            receipts.append(output / 'acceptance.json')
        if len(receipts) != 1:
            process.check_returncode()
            raise RuntimeError(f'Expected one native receipt for {name}')
        receipt = json.loads(receipts[0].read_text())
        for case in receipt['keyboard_cases' if args.machine_search else 'cases']:
            # Each agent run checks these, while one run supplies the
            # ordinary terminal and explicit text contract evidence.
            if (
                args.nested_clipboard or args.machine_search or args.web_preview
                or name in ('ssh', 'control-keys', 'ssh-keys-direct', 'ssh-keys-nested', 'nested-primary', 'cross-ssh-primary', 'word-selection', 'selection-history', 'kimi-selection', 'rdp-copy-trust', 'nonbreaking-history', 'codex-direct')
                or name.startswith('managed-kimi-')
                or case['id'].startswith(('LOCAL-PNG-', 'LOCAL-TEXT-CTRL-V-', 'CONTROLS-PNG-'))
                or case['id'] == 'NATIVE-CONFIGURED-PASTE'
            ):
                cases.append(case)
        case_file.write_text(json.dumps(cases, indent=2) + '\n')
        process.check_returncode()
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('binary', 'gui', 'driver', 'evidence'):
        parser.add_argument('--' + name, type=Path, required=True)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--nested-clipboard', action='store_true')
    scope.add_argument('--machine-search', action='store_true')
    scope.add_argument('--web-preview', action='store_true')
    args = parser.parse_args()

    evidence = args.evidence.resolve(strict=True)
    if os.environ.get('RUWAC_TEST_MUTTER_INPUT') == '1':
        scope = Path(os.environ['RUWAC_TEST_RUN_ROOT']).resolve(strict=True)
        runtime = Path(os.environ['XDG_RUNTIME_DIR']).resolve(strict=True)
        bus = os.environ.get('DBUS_SESSION_BUS_ADDRESS', '')
        if (scope == runtime or not runtime.is_relative_to(scope)
            or runtime.stat().st_uid != os.getuid() or stat.S_IMODE(runtime.stat().st_mode) != 0o700
            or os.environ.get('WAYLAND_DISPLAY') != 'ruwac-test'
            or not (runtime / 'ruwac-test').is_socket()
            or not bus or f'/run/user/{os.getuid()}/bus' in bus):
            raise RuntimeError('Expected the registered owned Wayland fixture')
        return run_fixtures(args, evidence, os.environ.copy())

    # Nested image delivery binds a Unix socket below the desktop runtime.
    # Keep it independent of the potentially deep archive path.
    scratch = Path(os.environ.get('RUWAC_VERIFICATION_TMP', '/tmp')).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='rwp-', dir=scratch) as runtime:
        return run_owned_compositor(args, evidence, Path(runtime))


def run_owned_compositor(args, evidence, runtime):
    env = os.environ.copy()
    for name in ('DISPLAY', 'WAYLAND_DISPLAY', 'DBUS_SESSION_BUS_ADDRESS'):
        env.pop(name, None)
    env.update(XDG_RUNTIME_DIR=str(runtime), WAYLAND_DISPLAY='ruwac-test',
               GDK_BACKEND='wayland', GSETTINGS_BACKEND='memory', GIO_USE_VFS='local',
               GTK_A11Y='none', GTK_USE_PORTAL='0', LIBGL_ALWAYS_SOFTWARE='1',
               RUWAC_TEST_MUTTER_INPUT='1')
    for name in ('CONFIG', 'DATA', 'CACHE', 'STATE'):
        private = runtime / name.lower()
        private.mkdir(mode=0o700)
        env['XDG_' + name + '_HOME'] = str(private)

    # Keep desktop service activation outside the fixture. The input API is
    # exported by the compositor itself on this private bus.
    config = runtime / 'bus.conf'
    config.write_text('''<busconfig>
<type>session</type>
<listen>unix:tmpdir=/tmp</listen>
<auth>EXTERNAL</auth>
<policy context="default">
  <allow send_destination="*"/>
  <allow receive_sender="*"/>
  <allow own="*"/>
</policy>
</busconfig>
''')

    def stop(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

    log_path = evidence / 'mutter.log'
    with log_path.open('w') as log:
        bus = subprocess.Popen(
            ['dbus-daemon', '--nofork', '--print-address=1', '--config-file=' + str(config),
             '--address=unix:path=' + str(runtime / 'bus')],
            env=env, stdout=subprocess.PIPE, stderr=log, text=True,
        )
        try:
            if not select.select([bus.stdout], [], [], 5)[0]:
                raise RuntimeError('Owned D-Bus session did not start')
            address = bus.stdout.readline().strip()
            if not address.startswith('unix:path='):
                raise RuntimeError('Owned D-Bus session did not provide a Unix address')
            env['DBUS_SESSION_BUS_ADDRESS'] = address
            compositor = subprocess.Popen(
                ['mutter', '--headless', '--wayland', '--no-x11', '--virtual-monitor', '1280x800',
                 '--wayland-display', env['WAYLAND_DISPLAY']],
                env=env, stdout=log, stderr=subprocess.STDOUT,
            )
            try:
                def wait_for_display():
                    if compositor.poll() is not None:
                        raise RuntimeError(f'Owned compositor exited. See {log_path}')
                    return (runtime / env['WAYLAND_DISPLAY']).is_socket()

                eventually(wait_for_display, 20)
                return run_fixtures(args, evidence, env)
            finally:
                stop(compositor)
        finally:
            stop(bus)


if __name__ == '__main__':
    raise SystemExit(main())
