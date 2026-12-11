#!/usr/bin/env python3
"""Run project-defined deterministic checks from an independently chosen policy tree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import runpy
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], timeout=60)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def paths(root, tree):
    # Disable git attributes/textconv, rename inference and external diff commands.
    return {name.decode() for name in git(root, 'ls-tree', '-rz', '--name-only', tree).split(b'\0') if name}


def object_data(root, tree, name):
    return git(root, 'show', f'{tree}:{name}')


def covered(name, prefixes):
    return any(name == prefix or name.startswith(prefix.rstrip('/') + '/') for prefix in prefixes)


def cargo_contract(name, data, package_prefix):
    manifest = tomllib.loads(data.decode())
    if name.endswith('/Cargo.lock'):
        for package in manifest['package']:
            if package['name'].startswith(package_prefix) and 'source' not in package:
                package.pop('version', None)
    else:
        manifest.get('workspace', {}).get('package', {}).pop('version', None)
        manifest.get('package', {}).pop('version', None)
    return sha(json.dumps(manifest, sort_keys=True, default=str).encode())


def source_access(root, tree, files, architecture):
    rules = {name: re.compile(expression) for name, expression in architecture['access_patterns'].items()}
    counts = {}
    for file in sorted(files):
        if file.endswith('.rs') and covered(file, architecture['access_roots']) and '/vendor/' not in file:
            source = object_data(root, tree, file).decode()
            for name, pattern in rules.items():
                if count := len(pattern.findall(source)):
                    counts[f'{name}:{file}'] = count
    return counts


def policy_check(root, candidate, policy_root, base, mode):
    contract = json.loads((policy_root/'engineering/policy.json').read_text())
    baseline = json.loads((policy_root/'engineering/architecture-baseline.json').read_text())
    files = paths(root, candidate)
    architecture = contract['architecture']
    errors = []
    changed = set()
    if mode == 'review':
        changed = {name.decode() for name in git(root, 'diff', '--no-ext-diff', '--no-renames',
                    '--name-only', '-z', base, candidate, '--').split(b'\0') if name}
        base_files = paths(root, base)
        for name in sorted(changed):
            new_test = name not in base_files and name in files and covered(name, contract['test_roots'])
            if not new_test and (covered(name, contract['protected_paths']) or
                                 Path(name).name in ('Cargo.toml', 'Cargo.lock')):
                errors.append(f'PROTECTED: {name}')
        trusted_scan = git(root, 'show', f"{base}:{contract['privacy_scanner']}")
        namespace = {}
        exec(compile(trusted_scan, contract['privacy_scanner'], 'exec'), namespace)
        for name in sorted(changed & files):
            if namespace['findings'](name) or namespace['findings'](object_data(root, candidate, name)):
                errors.append('PRIVATE_CONTENT: candidate blob failed public policy')
                break
    for feature in contract['behaviors']:
        for reference in feature['references']:
            if reference not in files:
                errors.append(f"MISSING_VERIFICATION: {feature['id']} {reference}")
    manifests = {name: cargo_contract(name, object_data(root, candidate, name), architecture['local_package_prefix']) for name in files
                 if covered(name, architecture['manifest_roots']) and Path(name).name in ('Cargo.toml', 'Cargo.lock')
                 and '/vendor/' not in name}
    for name in sorted(set(manifests) | set(baseline['cargo_contracts'])):
        if manifests.get(name) != baseline['cargo_contracts'].get(name):
            errors.append(f'DEPENDENCY_OR_BOUNDARY: {name}')
    headless = tomllib.loads(object_data(root, candidate, architecture['headless_lock']).decode())
    for item in headless['package']:
        if re.match(contract['architecture']['forbidden_headless_packages'], item['name']):
            errors.append(f'HEADLESS_PLATFORM_COUPLING: {item["name"]}')
    for key, count in source_access(root, candidate, files, contract['architecture']).items():
        if count > baseline['access_exceptions'].get(key, 0):
            errors.append(f'NEW_DIRECT_ACCESS: {key}')
    # Candidate publication is checked with the trusted scanner and staged bytes.
    forbidden = set(contract['private_path_parts'])
    if any(forbidden.intersection(Path(name).parts) for name in files):
        errors.append('PRIVATE_PATH: candidate inventory contains private material')
    configuration = git(root, 'ls-tree', '-rz', candidate).split(b'\0')
    if any(entry.startswith((b'120000 ', b'160000 ')) for entry in configuration):
        errors.append('SOURCE_MODE: symbolic links and submodules require separate review')
    return errors


def median_regressions(reference, candidate, limits):
    """Compare independent repeats of the same workload and environment."""
    for label, report in (('reference', reference), ('candidate', candidate)):
        if not report.get('identity') or not report.get('source') or not report.get('artifact_sha256'):
            raise ValueError(f'{label} has no source, environment or artifact identity')
        if len(report['runs']) < 3:
            raise ValueError(f'{label} requires at least three independent repeats')
    if reference['identity'] != candidate['identity']:
        raise ValueError('benchmark environment or workload differs')
    results = {}
    for metric, limit in limits.items():
        samples = [[row[metric] for row in report['runs']] for report in (reference, candidate)]
        if any(type(value) not in (float, int) or not 0 < value < float('inf')
               for group in samples for value in group):
            raise ValueError(f'invalid measurement for {metric}')
        old, new = map(statistics.median, samples)
        boundary = old + max(limit['absolute'], old * limit['fraction'])
        results[metric] = {'reference': old, 'candidate': new, 'maximum': boundary, 'PASS': new <= boundary}
    return results


def run_suite(root, policy, suite, binary, evidence, *, desktop=None, driver=None):
    """Execute only commands defined by policy. Use an unprivileged test host."""
    spec = json.loads((policy/'engineering/policy.json').read_text())
    checks = spec['suites'][suite]
    if not any('{evidence}' in arg for name in checks for arg in spec['checks'][name]['argv']):
        return run_checks(root, spec, checks, binary, evidence, evidence, desktop, driver)

    # Some PTY fixtures bind Unix sockets below their output directory.
    # Their socket paths must fit even when the caller archives evidence deeply.
    scratch = Path(os.environ.get('RUWAC_VERIFICATION_TMP', '/tmp')).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='rw-', dir=scratch) as directory:
        fixture = Path(directory)
        outcome = run_checks(root, spec, checks, binary, evidence, fixture, desktop, driver)
        shutil.copytree(fixture, evidence/'fixtures', ignore=non_evidence_files)
        return outcome


def non_evidence_files(directory, names):
    paths = (Path(directory)/name for name in names)
    return [path.name for path in paths
            if path.is_symlink() or not (path.is_file() or path.is_dir())]


def unique_json_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f'Duplicate JSON key in case receipt: {key}')
        obj[key] = value
    return obj


def check_case_results(requirements, records):
    """Compare executed cases and their observed values with the trusted manifest."""
    if not isinstance(requirements, dict) or not requirements:
        raise ValueError('Case requirements must be a nonempty mapping')
    if not isinstance(records, list) or any(not isinstance(row, dict) for row in records):
        raise ValueError('Case receipt must contain a list of results')
    ids = [row.get('id') for row in records]
    if any(not isinstance(case, str) for case in ids) or len(ids) != len(set(ids)):
        raise ValueError('Case receipt contains invalid or duplicate identifiers')
    unexpected = set(ids) - requirements.keys()
    if unexpected:
        raise ValueError('Unexpected cases: ' + ', '.join(sorted(unexpected)))
    by_id = dict(zip(ids, records))
    results = {}
    states = {'PASS', 'FAIL', 'NOT_RUN', 'BLOCKED', 'SKIPPED', 'NOT_APPLICABLE'}
    for case, requirement in requirements.items():
        row = by_id.get(case, {})
        status = row.get('status', 'NOT_RUN')
        if not isinstance(status, str) or status not in states:
            raise ValueError(f'Invalid status for {case}')
        if status in {'SKIPPED', 'NOT_APPLICABLE'} and not str(row.get('scope') or '').strip():
            raise ValueError(f'Missing scope for {case}')
        observed = row.get('observations')
        expected = requirement['observations']
        if not isinstance(expected, dict) or not expected:
            raise ValueError(f'Missing trusted observations for {case}')
        # Compare JSON encodings so Boolean and integer observations are distinct.
        matches = isinstance(observed, dict) and all(
            key in observed and json.dumps(observed[key], sort_keys=True) == json.dumps(value, sort_keys=True)
            for key, value in expected.items()
        ) and all(
            isinstance(observed.get(left), str) and bool(observed[left])
            and observed[left] == observed.get(right)
            and (not left.endswith('_sha256') or re.fullmatch(r'[0-9a-f]{64}', observed[left]))
            for left, right in requirement.get('matching_observations', [])
        )
        satisfied = (status == 'PASS' and matches) or (
            status == 'NOT_APPLICABLE'
            and row.get('scope') == requirement.get('authorized_not_applicable')
        )
        results[case] = {'status': 'FAIL' if status == 'PASS' and not satisfied else status,
                         'satisfied': satisfied}
        if observed is not None:
            results[case]['observations'] = observed
        if 'scope' in row:
            results[case]['scope'] = row['scope']
    return results


def register_markdown(specification):
    lines = ['# RUWAC protected feature register', '']
    fields = (
        ('platforms', 'Platforms'), ('components', 'Source components'),
        ('checks', 'Current verification'), ('required_testcases', 'Required testcases'),
        ('related_features', 'Related feature contracts'),
        ('references', 'Evidence and contracts'), ('historical_evidence', 'Historical evidence'),
        ('failure_behavior', 'Failure and cancellation'), ('status', 'Qualification'),
        ('limitations', 'Known limitations'), ('decision_reference', 'Approved decisions'),
    )
    for feature in specification['behaviors']:
        lines.extend([f"## {feature['id']} {feature.get('name', '')}".rstrip(), '', feature['behavior'], ''])
        for key, label in fields:
            value = feature.get(key)
            if isinstance(value, list):
                value = ', '.join(value)
            lines.append(f"- **{label}** — {value or 'Pending reconciliation'}")
        lines.append('')
    return '\n'.join(lines).rstrip()


def run_checks(root, spec, checks, binary, evidence, fixture, desktop, driver):
    runs = {}
    for name in checks:
        test = spec['checks'][name]
        test_fixture = fixture
        if 'case_evidence' in test:
            test_fixture = fixture/name
            test_fixture.mkdir(mode=0o700)
        argv = [part.format(binary=binary or '', desktop=desktop or '', driver=driver or '',
                            python=sys.executable, evidence=test_fixture, root=root)
                for part in test['argv']]
        started = time.monotonic()
        log = evidence/f'{name}.log'
        result = None
        reason = None
        with log.open('xb') as stream:
            try:
                result = subprocess.run(argv, cwd=root, stdout=stream, stderr=subprocess.STDOUT,
                                        timeout=test['seconds'], check=False).returncode
            except (OSError, subprocess.TimeoutExpired) as error:
                reason = type(error).__name__
        runs[name] = {'state': 'PASS' if result == 0 else 'FAIL', 'exit': result, 'error': reason,
                      'seconds': round(time.monotonic() - started, 3), 'log_sha256': sha(log.read_bytes()),
                      'command': argv}
        if 'case_evidence' in test:
            case_file = test_fixture/test['case_evidence']
            try:
                if case_file.is_symlink() or not case_file.resolve(strict=True).is_relative_to(test_fixture):
                    raise ValueError('Case evidence must belong to this execution')
                if not case_file.is_file() or case_file.stat().st_size > 1024 * 1024:
                    raise ValueError('Case evidence must be a bounded regular file')
                contents = case_file.read_bytes()
                manifest = test['required_cases']
                records = json.loads(contents, object_pairs_hook=unique_json_object)
                cases = check_case_results(manifest, records)
                runs[name].update(cases=cases, cases_sha256=sha(contents),
                                  case_manifest_sha256=sha(json.dumps(manifest, sort_keys=True).encode()))
                if any(not row['satisfied'] for row in cases.values()):
                    runs[name]['state'] = 'FAIL'
            except (OSError, ValueError, KeyError, TypeError) as error:
                runs[name].update(state='FAIL', case_error=str(error))
        print(f"{name} {runs[name]['state']}")
    capabilities = {}
    mandatory_pass = True
    for item in spec['behaviors']:
        required = item['checks']
        seen = [runs.get(name, {}).get('state') for name in required]
        state = 'FAIL' if 'FAIL' in seen else 'PASS' if seen and all(s == 'PASS' for s in seen) else 'NOT_RUN'
        contract = item.get('required_testcases', [])
        outcome = {'verification': state, 'acceptance_scope': item['status']}
        if contract:
            reported = [
                case for name in required
                for case in runs.get(name, {}).get('cases', {})
            ]
            missing = sorted(set(contract) - set(reported))
            duplicates = sorted({case for case in contract if reported.count(case) > 1})
            if duplicates:
                outcome['verification'] = 'FAIL'
            elif missing and state == 'PASS':
                outcome['verification'] = 'NOT_RUN'
            outcome['missing_testcases'] = missing
            outcome['duplicated_testcases'] = duplicates
            if required and all(name in runs for name in required):
                mandatory_pass = mandatory_pass and outcome['verification'] == 'PASS'
        capabilities[item['id']] = outcome
    return {'checks': runs, 'behaviors': capabilities,
            'PASS': bool(runs) and mandatory_pass and all(value['state']=='PASS' for value in runs.values())}



def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=Path.cwd())
    p.add_argument('--policy', type=Path, default=Path(__file__).resolve().parents[1])
    actions = p.add_subparsers(dest='action', required=True)
    check = actions.add_parser('check')
    check.add_argument('--candidate', default='HEAD')
    check.add_argument('--base', required=True)
    check.add_argument('--report', type=Path)
    check.add_argument('--mode', choices=('review', 'integrated'), default='review')
    suite = actions.add_parser('run')
    suite.add_argument('suite')
    suite.add_argument('--binary', type=Path)
    suite.add_argument('--desktop', type=Path)
    suite.add_argument('--driver', type=Path)
    suite.add_argument('--bind-release-source', action='store_true',
                       help='Bind the actual stamped source snapshot before and after the suite')
    suite.add_argument('--binary-source', help='Full Git commit bound to the binary, when different from the test checkout')
    suite.add_argument('--evidence', type=Path, required=True)
    actions.add_parser('register', help='Render the feature register from the policy')
    perf = actions.add_parser('performance')
    perf.add_argument('reference', type=Path)
    perf.add_argument('candidate', type=Path)
    perf.add_argument('--report', type=Path)
    a = p.parse_args()
    root, policy = a.root.resolve(), a.policy.resolve()
    if a.action == 'register':
        print(register_markdown(json.loads((policy/'engineering/policy.json').read_text())))
        return 0
    if a.action == 'check':
        base, candidate = [git(root, 'rev-parse', '--verify', rev+'^{commit}').decode().strip()
                           for rev in (a.base, a.candidate)]
        # An independent verifier is meaningful only when its reviewed policy bytes
        # are bound to the selected base commit.
        for filename in ('verify.py', 'policy.json', 'architecture-baseline.json'):
            name = 'engineering/'+filename
            if (policy/name).read_bytes() != object_data(root, base, name):
                raise ValueError(f'Verifier differs from trusted base: {name}')
        if subprocess.run(['git','-C',str(root),'merge-base','--is-ancestor',base,candidate],
                          check=False,timeout=25).returncode:
            raise ValueError('Trusted base is not an ancestor of the candidate')
        errors = policy_check(root, candidate, policy, base, a.mode)
        outcome = {'PASS': not errors, 'candidate': candidate, 'verifier': base, 'errors': errors}
    elif a.action == 'run':
        evidence = a.evidence.resolve()
        if evidence == root or root in evidence.parents:
            raise ValueError('Keep evidence outside the source tree')
        specification = json.loads((policy/'engineering/policy.json').read_text())
        if a.suite not in specification['suites']:
            p.error('Unknown suite: '+a.suite)
        arguments = [arg for name in specification['suites'][a.suite]
                     for arg in specification['checks'][name]['argv']]
        artifacts = {}
        for role in ('binary', 'desktop', 'driver'):
            path = getattr(a, role)
            if path:
                artifacts[role] = path.resolve(strict=True)
            elif any('{' + role + '}' in argument for argument in arguments):
                p.error('This suite requires --' + role)
        evidence.mkdir(mode=0o700)
        binary = artifacts.get('binary')
        before = {role: sha(path.read_bytes()) for role, path in artifacts.items()}
        source = {'commit': git(root,'rev-parse','HEAD').decode().strip(),
                  'dirty': bool(git(root,'status','--porcelain','--untracked-files=normal'))}
        source_tree = git(root,'rev-parse',source['commit']+'^{tree}').decode().strip()
        if a.bind_release_source:
            source_inventory = runpy.run_path(str(root/'scripts/acceptance-gate.py'))['sources']
            snapshot = source_inventory(root)
        outcome = run_suite(root, policy, a.suite, binary, evidence,
                            desktop=artifacts.get('desktop'), driver=artifacts.get('driver'))
        binary_source = git(root,'rev-parse','--verify',a.binary_source+'^{commit}').decode().strip() if a.binary_source else None
        policy_source = {
            'commit': git(policy, 'rev-parse', 'HEAD').decode().strip(),
            'tree': git(policy, 'rev-parse', 'HEAD^{tree}').decode().strip(),
        }
        outcome.update(source=source, source_tree=source_tree, binary_source=binary_source,
                       policy_source=policy_source,
                       verifier_sha256=sha(Path(__file__).read_bytes()),
                       policy_sha256=sha((policy/'engineering/policy.json').read_bytes()),
                       environment={'platform': platform.platform(),'machine':platform.machine(),
                                    'python':platform.python_version()}, artifact_sha256=before.get('binary'), artifacts=before)
        if a.bind_release_source:
            outcome['source_snapshot_sha256'] = sha(json.dumps(snapshot, sort_keys=True).encode())
            if snapshot != source_inventory(root):
                outcome.update(PASS=False, error='Stamped source changed during verification')
        if any(before[role] != sha(path.read_bytes()) for role, path in artifacts.items()):
            outcome.update(PASS=False, error='Artifact changed during verification')
        (evidence/'results.json').write_text(json.dumps(outcome, indent=2)+'\n')
    else:
        data = json.loads((policy/'engineering/policy.json').read_text())
        reference, candidate = [json.loads(path.read_text()) for path in (a.reference, a.candidate)]
        metrics = median_regressions(reference,candidate,data['performance'])
        outcome = {'PASS': all(row['PASS'] for row in metrics.values()), 'metrics': metrics,
                   'environment_and_workload': reference['identity'],
                   'input_sha256': {'reference':sha(a.reference.read_bytes()),'candidate':sha(a.candidate.read_bytes())},
                   'verifier_sha256':sha(Path(__file__).read_bytes())}
    if getattr(a,'report',None):
        a.report.write_text(json.dumps(outcome,indent=2)+'\n')
    print(json.dumps(outcome,sort_keys=True))
    return int(not outcome['PASS'])


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f'Engineering verification failed: {error}')
