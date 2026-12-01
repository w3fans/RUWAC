#!/usr/bin/env python3
"""Execute the exact generated COPR shell with disposable package-manager stubs."""
from pathlib import Path
import os
import pwd
import re
import subprocess
import tempfile

source = (Path(__file__).parents[2] / 'desktop/src/agent_launch.rs').read_text()
script = re.search(r'format!\(\s*r#"(.*?)"#,', source, re.S).group(1)
script = script.replace('{{', '{').replace('}}', '}')
project = re.search(r'COPR_PROJECT: &str = "([^"]+)"', source).group(1)
owner, name = project.split('/')
repo = f'copr:copr.fedorainfracloud.org:{owner}:{name}'
legacy = 'copr:copr.fedorainfracloud.org:zvegelj:ruwac'
assert project == 'zvegelj/apps'
script = script.replace('{owner}', owner).replace('{name}', name).replace('{copr}', project)


def case(status, repos=f'fedora\nupdates\n{repo}', marker=True, distro='fedora', sudo=0, repo_status=0, timer=1, desktop=True, protected=False):
    with tempfile.TemporaryDirectory(prefix='ruwac-copr-contract-') as tmp:
        root = Path(tmp)
        (root / 'os-release').write_text('ID=' + distro + '\n')
        if marker:
            (root / 'marker').write_text('{"kind":"distribution"}')
        package_state = root / 'packages.toml'
        package_state.write_text('')
        package_state.chmod(0o000 if protected else 0o644)
        credentials = {}
        if protected and os.geteuid() == 0:
            # Fedora's hosted container runs as root. Exercise file permissions
            # under an unprivileged user without touching the actual RPM state.
            user = pwd.getpwnam('nobody')
            root.chmod(0o755)
            log = root / 'calls'
            log.touch()
            os.chown(log, user.pw_uid, user.pw_gid)
            credentials = {'user': user.pw_uid, 'group': user.pw_gid, 'extra_groups': []}
        bodies = {
            'dnf': f'case "$*" in *repolist*) printf "%s\\n" "{repos}"; exit {repo_status};; *check-upgrade*) echo query-diagnostic >&2; exit {status};; esac',
            'rpm': f'exit {0 if desktop else 1}',
            'systemctl': f'exit {timer}',
            'sudo': f'''if [ {sudo} -eq 0 ] && [ "$4" = check-upgrade ]; then exec "$@"; fi
exit {sudo}''',
        }
        for name, body in bodies.items():
            path = root / name
            path.write_text(f'#!/bin/sh\necho "{name} $*" >> "{root}/calls"\n{body}\n')
            path.chmod(0o755)
        generated = script.replace('/etc/os-release', str(root / 'os-release')).replace('/usr/share/ruwac/rpm-installation.json', str(root / 'marker'))
        generated = generated.replace('/usr/lib/sysimage/libdnf5', str(root))
        result = subprocess.run(['bash', '-c', generated + '\ncopr_ruwac'],
                                env={**os.environ, 'PATH': f'{root}:/usr/bin:/bin'},
                                capture_output=True, text=True, **credentials)
        calls = (root / 'calls').read_text() if (root / 'calls').exists() else ''
        assert 'daemon.stop' not in generated and 'pkill' not in generated
        return result, calls


for status in (0, 100, 1, 2, 127):
    result, calls = case(status)
    assert result.returncode == (0 if status in (0, 100) else 2), (status, result)
    assert ('sudo dnf' in calls) == (status == 100), calls
    assert 'skip_if_unavailable=0' in calls
    assert 'query-diagnostic' in result.stderr
    if status == 100:
        assert 'ruwac ruwac-desktop' in calls
        assert '--repo=fedora --repo=updates' in calls
result, calls = case(100, f'rawhide\nthird-party\n{repo}')
assert result.returncode == 0 and '--repo=rawhide' in calls
assert '--repo=fedora' not in calls and '--repo=third-party' not in calls
assert case(0, 'third-party')[0].returncode == 2
assert case(0, repo_status=1)[0].returncode == 2
assert case(0, distro='ubuntu')[0].returncode == 1
assert case(100, sudo=1)[0].returncode == 2
assert case(0, marker=False)[0].returncode == 2
result, calls = case(100, f'fedora\nupdates\n{legacy}', timer=0)
assert result.returncode == 0, result
assert calls.index(f'copr enable {project}') < calls.index('check-upgrade'), calls
assert f'{repo}.metadata_expire=300' in calls and f'--repo={legacy}' not in calls
result, calls = case(100, f'fedora\nupdates\n{repo}\n{legacy}', timer=0)
assert result.returncode == 0 and 'check-upgrade' in calls and 'copr enable' not in calls
result, calls = case(100, timer=0)
assert result.returncode == 0 and 'check-upgrade' not in calls and 'sudo' not in calls
result, calls = case(100, f'fedora\n{legacy}', sudo=1)
assert result.returncode == 2 and 'check-upgrade' not in calls
for status in (0, 100, 1):
    result, calls = case(status, protected=True)
    query = next(line for line in calls.splitlines() if line.startswith('sudo ') and 'check-upgrade' in line)
    assert query.endswith('ruwac ruwac-desktop') and f'--repo={repo}' in query and 'skip_if_unavailable=0' in query
    assert result.returncode == (0 if status in (0, 100) else 2), result
    assert ('sudo dnf -y --refresh upgrade' in calls) == (status == 100), calls
result, calls = case(0, protected=True, sudo=1)
assert result.returncode == 2 and 'sudo dnf -y --refresh upgrade' not in calls
result, calls = case(0, desktop=False)
assert result.returncode == 0 and 'ruwac-desktop' not in next(line for line in calls.splitlines() if 'check-upgrade' in line)
print('PASS: COPR exit codes, strict queries, authorization, protected package state, repo migration, Rawhide and installed package selection')
