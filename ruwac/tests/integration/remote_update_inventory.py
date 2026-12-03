#!/usr/bin/env python3
"""Verify update status and readable engine inventory use the selected SSH endpoint."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


def run(binary):
    with tempfile.TemporaryDirectory(prefix="ruwac-update-inventory-") as directory:
        root = Path(directory)
        helper = root / "ssh"
        helper.write_text("""#!/usr/bin/python3
import json
import shlex
import sys
assert sys.argv[-2] == 'configured-fixture'
command = shlex.split(sys.argv[-1])
assert command[0] == '/usr/bin/ruwac'
if command[1:] == ['update', 'apply']:
    assert '-tt' in sys.argv
    assert 'StrictHostKeyChecking=yes' in sys.argv and 'ForwardAgent=no' in sys.argv
    print('Fixture package update completed')
    sys.exit(1 if __import__('os').environ.get('FIXTURE_UPDATE_FAIL') else 0)
if command[1:] == ['update', 'check', '--json']:
    assert '-T' in sys.argv and '-tt' not in sys.argv
    assert 'StrictHostKeyChecking=yes' in sys.argv and 'ForwardAgent=no' in sys.argv
    assert not __import__('os').environ.get('FIXTURE_OLD_CLI')
    name = 'other-package' if __import__('os').environ.get('FIXTURE_BAD_CHECK') else 'ruwac'
    print(json.dumps({'version': 0, 'result': {'packages': {name: '42.0.1-1.fc45'}}}))
    sys.exit(0)
if command[1:] == ['update', 'status', '--json']:
    result = {'installed_rpm': '42.0.0-1.fc45', 'automatic': False}
    if not __import__('os').environ.get('FIXTURE_OLD_CLI'):
        result['manual_apply'] = True
        result['manual_check'] = True
else:
    assert command[1:] == ['engine', 'status', '--json']
    machine = {'installed_rpm': '42.0.0-1.fc45', 'route_for_new_sessions': '/fixture/engine.sock',
               'engines': [{'version': '42.0.0', 'pid': 113, 'sessions': 2, 'attached_clients': 3,
                            'live_terminals': 2, 'ended_terminals': 0, 'socket': '/fixture/engine.sock'}]}
    result = {'installed_cli': '42.0.0', 'running': True, 'machine': machine}
print(json.dumps({'version': 0, 'result': result}))
""")
        helper.chmod(0o700)
        env = {**os.environ, "PATH": f"{root}:/usr/bin:/bin", "XDG_RUNTIME_DIR": str(root)}
        env.pop("RUWAC_SOCKET", None)
        env.pop("SSH_AUTH_SOCK", None)
        command = [binary, "--host", "configured-fixture", "--remote-binary", "/usr/bin/ruwac"]
        report = subprocess.check_output(
            [*command, "update", "status", "--json"], env=env, text=True, timeout=10,
        )
        assert json.loads(report)["result"]["installed_rpm"] == "42.0.0-1.fc45", report
        summary = subprocess.check_output(
            [*command, "engine", "show"], env=env, text=True, timeout=10,
        )
        for field in ("42.0.0", "2 session(s)", "3 client(s)", "pid 113", "/fixture/engine.sock"):
            assert field in summary, summary
        applied = subprocess.check_output(
            [*command, "update", "apply"], env=env, text=True, timeout=10,
        )
        assert applied.strip() == "Fixture package update completed", applied
        refused = subprocess.run(
            [*command, "update", "apply"], env={**env, "FIXTURE_UPDATE_FAIL": "1"},
            text=True, capture_output=True, timeout=10,
        )
        assert refused.returncode != 0 and "remote package update did not complete" in refused.stderr
        old = subprocess.run(
            [*command, "update", "apply"], env={**env, "FIXTURE_OLD_CLI": "1"},
            text=True, capture_output=True, timeout=10,
        )
        assert old.returncode != 0 and not old.stdout
        assert "does not support manual Fedora package updates" in old.stderr
        checked = subprocess.check_output(
            [*command, "update", "check"], env=env, text=True, timeout=10,
        )
        assert "ruwac 42.0.1-1.fc45" in checked, checked
        for flag, diagnostic in (
            ("FIXTURE_OLD_CLI", "does not support a read-only Fedora package check"),
            ("FIXTURE_BAD_CHECK", "Invalid Fedora package result"),
        ):
            check = subprocess.run([*command, "update", "check", "--json"],
                                   env={**env, flag: "1"}, capture_output=True, text=True, timeout=10)
            assert check.returncode != 0 and not check.stdout and diagnostic in check.stderr, check
        print("Remote update inventory, check and apply PASS with a generated SSH command fixture")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    run(parser.parse_args().binary.resolve())
