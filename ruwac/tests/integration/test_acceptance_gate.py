#!/usr/bin/env python3
"""Publication refuses missing gates, changed artifacts, evidence and staged source."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('acceptance', ROOT / 'scripts/acceptance-gate.py')
a = importlib.util.module_from_spec(spec); spec.loader.exec_module(a)


class PublicationGate(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=os.environ.get('RUWAC_TEST_RUN_ROOT'))
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.root = self.base/'build'; self.root.mkdir()
        (self.root/'ruwac/desktop').mkdir(parents=True)
        (self.root/'README.md').write_text('Generated fixture\n')
        (self.root/'ruwac/Cargo.toml').write_text('[workspace.package]\nversion="9.0.1"\n')
        (self.root/'ruwac/desktop/Cargo.toml').write_text('[package]\nversion="9.0.1"\n')
        (self.root/'engineering').mkdir()
        (self.root/'engineering/policy.json').write_text('{"checks": {}}\n')
        (self.root/'target/release').mkdir(parents=True)
        for name in ['ruwac','ruwac-desktop']:
            (self.root/'target/release'/name).write_bytes(b'generated artifact '+name.encode())
        self.proof = self.root/'evidence.json'; self.proof.write_text('{"generated":true}\n')
        private = self.base/'build-private'; private.mkdir(mode=0o700)
        self.receipt = private/'acceptance.json'
        self.data = dict(schema=1,status='PASS',version='9.0.1',source=a.sources(self.root),
            binaries={n:a.digest(self.root/'target/release'/n)for n in ['ruwac','ruwac-desktop']},
            gates=[dict(name=n,status='PASS',evidence=[dict(path=str(self.proof),sha256=a.digest(self.proof))])for n in sorted(a.REQUIRED)])

    def write(self):
        self.receipt.write_text(json.dumps(self.data)); self.receipt.chmod(0o600)

    def register_png_contract(self):
        manifest = {'LOCAL-PNG': {'observations': {'path_count': 1, 'submitted': False}}}
        policy = self.root/'engineering/policy.json'
        specification = json.loads((ROOT/'engineering/policy.json').read_text())
        native = specification['checks']['native-paste']
        policy.write_text(json.dumps({'checks': {'native-paste': {
            'release_gate': 'png-attachment', 'required_cases': manifest,
            'argv': native['argv'], 'seconds': native['seconds'],
        }}}))
        verifier = self.root/'engineering/verify.py'
        verifier.write_bytes((ROOT/'engineering/verify.py').read_bytes())
        driver = self.root/'target/release/examples/files-fixture'
        driver.parent.mkdir()
        driver.write_bytes(b'generated SSH fixture executable identity')
        self.data['binaries']['examples/files-fixture'] = a.digest(driver)
        self.data['source'] = a.sources(self.root)
        return policy, verifier, manifest

    def record_png_case(self, policy, verifier, manifest, rows, *, replacement_driver=None, wrong_log=False,
                        execution_metadata=None):
        if execution_metadata is None:
            execution_metadata = {'seconds': 1.5, 'error': None}
        path = self.root/'native-case-results.json'
        observations = self.root/'native-observations.json'
        environment = self.root/'native-environment.json'
        log = self.root/'native-paste.log'
        log.write_text('Generated native keyboard fixture\n')
        target = self.root/'target/release'
        template = json.loads(policy.read_text())['checks']['native-paste']['argv']
        command = [arg.format(python=sys.executable, binary=target/'ruwac', desktop=target/'ruwac-desktop',
                              driver=replacement_driver or target/'examples/files-fixture',
                              evidence=self.root/'fixture/native-paste') for arg in template]
        observations.write_text(json.dumps(rows))
        environment.write_text(json.dumps(dict(operating_system='fedora', os_version='45',
            compositor='mutter fixture', gtk='4 fixture', input='generated keyboard events')))
        path.write_text(json.dumps(dict(PASS=True,
            artifacts={'binary': self.data['binaries']['ruwac'],
                       'desktop': self.data['binaries']['ruwac-desktop'],
                       'driver': self.data['binaries']['examples/files-fixture']},
            source_snapshot_sha256=hashlib.sha256(json.dumps(self.data['source'], sort_keys=True).encode()).hexdigest(),
            policy_sha256=a.digest(policy), verifier_sha256=a.digest(verifier),
            checks={'native-paste': dict(state='PASS', exit=0, command=command,
                **execution_metadata,
                log_sha256=a.digest(self.proof if wrong_log else log),
                cases_sha256=a.digest(observations), case_manifest_sha256=hashlib.sha256(
                    json.dumps(manifest, sort_keys=True).encode()).hexdigest())})))
        gate = next(row for row in self.data['gates'] if row['name'] == 'png-attachment')
        gate['case_checks'] = { 'native-paste': {
            role: dict(path=str(file), sha256=a.digest(file))
            for role, file in [('result', path), ('cases', observations), ('environment', environment)]
        }}
        gate['evidence'] = [dict(path=str(self.proof), sha256=a.digest(self.proof)),
                            dict(path=str(log), sha256=a.digest(log)),
                            *gate['case_checks']['native-paste'].values()]
        self.write()

    def test_green_release_requires_individual_named_cases(self):
        policy, verifier, manifest = self.register_png_contract()
        self.write()
        with self.assertRaisesRegex(ValueError, 'Missing required release testcase'):
            a.validate(self.root, self.receipt)
        self.record_png_case(policy, verifier, manifest, [])
        with self.assertRaisesRegex(ValueError, 'Required release testcases failed: LOCAL-PNG'):
            a.validate(self.root, self.receipt)

    def test_green_release_rechecks_observations_and_rejects_green_forgery(self):
        policy, verifier, manifest = self.register_png_contract()
        good = {'id': 'LOCAL-PNG', 'status': 'PASS', 'observations': {'path_count': 1, 'submitted': False}}
        self.record_png_case(policy, verifier, manifest, [good])
        self.assertEqual(a.validate(self.root, self.receipt)['status'], 'PASS')
        self.record_png_case(policy, verifier, manifest, [good, good])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            a.validate(self.root, self.receipt)
        good['observations']['submitted'] = True
        self.record_png_case(policy, verifier, manifest, [good])
        with self.assertRaisesRegex(ValueError, 'Required release testcases failed: LOCAL-PNG'):
            a.validate(self.root, self.receipt)

    def test_native_release_binds_exact_driver_and_archived_log(self):
        policy, verifier, manifest = self.register_png_contract()
        good = {'id': 'LOCAL-PNG', 'status': 'PASS', 'observations': {'path_count': 1, 'submitted': False}}
        self.record_png_case(policy, verifier, manifest, [good])
        self.assertEqual(a.validate(self.root, self.receipt)['status'], 'PASS')
        for substitutions, explanation in (
            ({'replacement_driver': self.root/'unrelated-driver'}, 'command differs for native-paste'),
            ({'wrong_log': True}, 'log differs for native-paste'),
        ):
            with self.subTest(substitutions=substitutions):
                self.record_png_case(policy, verifier, manifest, [good], **substitutions)
                with self.assertRaisesRegex(ValueError, explanation):
                    a.validate(self.root, self.receipt)

    def test_native_bound_is_mandatory_even_with_valid_digests_and_observations(self):
        policy, verifier, manifest = self.register_png_contract()
        good = {'id': 'LOCAL-PNG', 'status': 'PASS', 'observations': {'path_count': 1, 'submitted': False}}
        maximum = json.loads(policy.read_text())['checks']['native-paste']['seconds']
        self.record_png_case(policy, verifier, manifest, [good],
                             execution_metadata={'seconds': maximum, 'error': None})
        self.assertEqual(a.validate(self.root, self.receipt)['status'], 'PASS')
        for metadata in (
            {'error': None}, {'seconds': 1.5}, {'seconds': True, 'error': None},
            {'seconds': 0, 'error': None}, {'seconds': -1, 'error': None},
            {'seconds': '1.5', 'error': None}, {'seconds': maximum + 0.001, 'error': None},
            {'seconds': 1.5, 'error': 'TimeoutExpired'},
            {'seconds': 1.5, 'error': None, 'case_error': 'Missing case evidence'},
        ):
            with self.subTest(metadata=metadata):
                self.record_png_case(policy, verifier, manifest, [good], execution_metadata=metadata)
                with self.assertRaisesRegex(ValueError, 'Release testcase execution differs for native-paste'):
                    a.validate(self.root, self.receipt)

    def test_headless_timeout_cannot_be_reported_as_pass(self):
        result, files = self.record_terminal_persistence()
        self.write_terminal_persistence(result, files)
        self.assertEqual(a.validate(self.root, self.receipt)['status'], 'PASS')
        result['checks']['pty']['error'] = 'TimeoutExpired'
        self.write_terminal_persistence(result, files)
        with self.assertRaisesRegex(ValueError, 'Release testcase execution differs for pty'):
            a.validate(self.root, self.receipt)

    def record_terminal_persistence(self):
        specification = json.loads((ROOT/'engineering/policy.json').read_text())
        checks = {name: specification['checks'][name] for name in ('pty', 'recovery', 'focus')}
        for check in checks.values():
            self.assertEqual(check['release_gate'], 'terminal-pty')
            self.assertEqual(check['release_profile'], 'headless')
        policy = self.root/'engineering/policy.json'
        policy.write_text(json.dumps({'checks': checks}))
        verifier = self.root/'engineering/verify.py'
        verifier.write_bytes((ROOT/'engineering/verify.py').read_bytes())
        self.data['source'] = a.sources(self.root)
        result_path = self.root/'terminal-results.json'
        result = dict(PASS=True, artifacts={'binary': self.data['binaries']['ruwac']},
            environment=dict(platform='Linux-fixture', machine='x86_64', python='3.14'),
            source_snapshot_sha256=hashlib.sha256(json.dumps(self.data['source'], sort_keys=True).encode()).hexdigest(),
            verifier_sha256=a.digest(verifier), policy_sha256=a.digest(policy), checks={})
        files = {}
        for name, check in checks.items():
            observations = self.root/check['case_evidence']
            observations.write_text(json.dumps([
                dict(id=case, status='PASS', observations=expectation['observations'])
                for case, expectation in check['required_cases'].items()
            ]))
            log = self.root/f'{name}.log'
            log.write_text(f'Generated {name} fixture\n')
            command = [arg.format(python=sys.executable, binary=self.root/'target/release/ruwac',
                       evidence=self.root/'fixture'/name) for arg in check['argv']]
            result['checks'][name] = dict(state='PASS', exit=0, command=command, seconds=1.5, error=None,
                cases_sha256=a.digest(observations), log_sha256=a.digest(log),
                case_manifest_sha256=hashlib.sha256(
                    json.dumps(check['required_cases'], sort_keys=True).encode()).hexdigest())
            files[name] = {'result': result_path, 'cases': observations, 'log': log}
        return result, files

    def write_terminal_persistence(self, result, files):
        gate = next(row for row in self.data['gates'] if row['name'] == 'terminal-pty')
        gate['case_checks'] = {}
        gate['evidence'] = [dict(path=str(self.proof), sha256=a.digest(self.proof))]
        for name, paths in files.items():
            paths['result'].write_text(json.dumps(result))
            gate['case_checks'][name] = {
                role: dict(path=str(path), sha256=a.digest(path)) for role, path in paths.items()
            }
            gate['evidence'].extend(gate['case_checks'][name].values())
        self.write()

    def test_named_headless_release_binds_exact_commands_and_logs(self):
        result, files = self.record_terminal_persistence()
        self.write_terminal_persistence(result, files)
        self.assertEqual(a.validate(self.root, self.receipt)['status'], 'PASS')
        command = result['checks']['pty']['command']
        original = command[1]
        command[1] = 'ruwac/tests/integration/paste.py'
        self.write_terminal_persistence(result, files)
        with self.assertRaisesRegex(ValueError, 'command differs for pty'):
            a.validate(self.root, self.receipt)
        command[1] = original
        files['recovery']['log'].write_text('Different log')
        self.write_terminal_persistence(result, files)
        with self.assertRaisesRegex(ValueError, 'log differs for recovery'):
            a.validate(self.root, self.receipt)
        result['checks']['recovery']['log_sha256'] = a.digest(files['recovery']['log'])
        environment = result['environment']
        result['environment'] = dict(environment, platform='Darwin-fixture')
        self.write_terminal_persistence(result, files)
        with self.assertRaisesRegex(ValueError, 'Missing Linux release testcase environment for pty'):
            a.validate(self.root, self.receipt)
        result['environment'] = environment
        result['artifacts']['binary'] = self.data['binaries']['ruwac-desktop']
        self.write_terminal_persistence(result, files)
        with self.assertRaisesRegex(ValueError, 'artifact differs for pty'):
            a.validate(self.root, self.receipt)

    def test_named_headless_release_requires_each_check_and_valid_observations(self):
        result, files = self.record_terminal_persistence()
        self.write_terminal_persistence(result, {'pty': files['pty']})
        with self.assertRaisesRegex(ValueError, 'Missing required release testcase evidence for recovery'):
            a.validate(self.root, self.receipt)
        observations = files['recovery']['cases']
        rows = json.loads(observations.read_text())
        for status in ('PASS', 'SKIPPED'):
            with self.subTest(status=status):
                rows[0].update(status=status, scope='generated receipt')
                rows[0]['observations']['processes_not_resurrected'] = False
                observations.write_text(json.dumps(rows))
                result['checks']['recovery']['cases_sha256'] = a.digest(observations)
                self.write_terminal_persistence(result, files)
                with self.assertRaisesRegex(ValueError, 'Required release testcases failed: DAEMON-SIGKILL-RECOVERY'):
                    a.validate(self.root, self.receipt)

    def test_focus_gate_rejects_retargeting_with_valid_receipt_digests(self):
        result, files = self.record_terminal_persistence()
        observations = files['focus']['cases']
        rows = json.loads(observations.read_text())
        routed = next(row for row in rows if row['id'] == 'FOCUS-PANE-INPUT-AND-PROJECTIONS')
        routed['observations']['pane_a_hex'], routed['observations']['pane_b_hex'] = (
            routed['observations']['pane_b_hex'], routed['observations']['pane_a_hex'])
        observations.write_text(json.dumps(rows))
        result['checks']['focus']['cases_sha256'] = a.digest(observations)
        self.write_terminal_persistence(result, files)
        with self.assertRaisesRegex(ValueError, 'Required release testcases failed: FOCUS-PANE-INPUT-AND-PROJECTIONS'):
            a.validate(self.root, self.receipt)

    def test_exact_artifacts_and_required_proofs_accept_optional_external_block(self):
        self.data['gates'].append(dict(name='physical-wayland-input',status='BLOCKED'))
        self.write()
        self.assertEqual(a.validate(self.root,self.receipt)['status'],'PASS')

    def test_missing_or_unexecuted_required_gate_is_never_publication_success(self):
        for state in ['NOT RUN','BLOCKED','FAIL','PASS (preflight)',True]:
            with self.subTest(state=state):
                self.data['gates'][0]['status']=state; self.write()
                with self.assertRaisesRegex(ValueError,'have not passed'):a.validate(self.root,self.receipt)
        self.data['gates'].pop(0);self.write()
        with self.assertRaisesRegex(ValueError,'have not passed'):a.validate(self.root,self.receipt)

    def test_changed_source_or_binary_refuses_the_same_old_receipt(self):
        self.write();path=self.root/'README.md';before=path.read_bytes();path.write_text('changed')
        with self.assertRaisesRegex(ValueError,'Source changed'):a.validate(self.root,self.receipt)
        path.write_bytes(before);(self.root/'target/release/ruwac').write_text('different binary')
        with self.assertRaisesRegex(ValueError,'binary changed'):a.validate(self.root,self.receipt)

    def test_wrong_version_and_duplicate_gate_refuse(self):
        self.data['version']='9.0.2';self.write()
        with self.assertRaisesRegex(ValueError,'versions differ'):a.validate(self.root,self.receipt)
        self.data['version']='9.0.1';self.data['gates'].append(self.data['gates'][0]);self.write()
        with self.assertRaisesRegex(ValueError,'duplicated'):a.validate(self.root,self.receipt)

    def test_changed_missing_or_symlinked_evidence_refuses(self):
        self.write();before=self.proof.read_bytes();self.proof.write_text('changed evidence')
        with self.assertRaisesRegex(ValueError,'evidence changed'):a.validate(self.root,self.receipt)
        self.proof.write_bytes(before)
        link=self.root/'proof-link';link.symlink_to(self.proof)
        self.data['gates'][0]['evidence'][0]['path']=str(link);self.write()
        with self.assertRaisesRegex(ValueError,'without symlinks'):a.validate(self.root,self.receipt)
        self.data['gates'][0]['evidence']=[];self.write()
        with self.assertRaisesRegex(ValueError,'evidence is missing'):a.validate(self.root,self.receipt)

    def test_later_staged_edit_cannot_bypass_frozen_source(self):
        subprocess.run(['git','init','-q',str(self.root)],check=True)
        subprocess.run(['git','-C',str(self.root),'add','README.md','ruwac/Cargo.toml','ruwac/desktop/Cargo.toml','engineering/policy.json'],check=True)
        self.write();self.assertEqual(a.validate(self.root,self.receipt,staged=True)['status'],'PASS')
        (self.root/'README.md').write_text('working tree tested later, index remains older\n')
        self.data['source']=a.sources(self.root);self.write()
        with self.assertRaisesRegex(ValueError,'Staged source differs'):a.validate(self.root,self.receipt,staged=True)


if __name__=='__main__':unittest.main()
