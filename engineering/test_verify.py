"""Deterministic acceptance and rejection tests for the public verifier."""
from pathlib import Path
import copy
import json
import socket
import subprocess
import tempfile
import unittest

from verify import check_case_results, median_regressions, policy_check, run_suite, unique_json_object

ROOT = Path(__file__).resolve().parents[1]


class Verification(unittest.TestCase):
    def test_mandatory_case_compares_observation_to_trusted_value(self):
        required = {'PNG': {'observations': {'path_count': 1, 'submitted': False}}}
        record = {'id': 'PNG', 'status': 'PASS',
                  'observations': {'path_count': 1, 'submitted': False}}
        self.assertTrue(check_case_results(required, [record])['PNG']['satisfied'])
        record['observations']['path_count'] = True
        self.assertFalse(check_case_results(required, [record])['PNG']['satisfied'])
        record['observations']['path_count'] = 1
        record['observations']['submitted'] = True
        outcome = check_case_results(required, [record])['PNG']
        self.assertFalse(outcome['satisfied'])
        self.assertEqual(outcome['status'], 'FAIL')

    def test_mandatory_case_refuses_omission_duplicate_and_skip(self):
        required = {'PNG': {'observations': {'path_count': 1}}}
        self.assertEqual(check_case_results(required, [])['PNG'],
                         {'status': 'NOT_RUN', 'satisfied': False})
        for status in ('FAIL', 'BLOCKED', 'SKIPPED', 'NOT_APPLICABLE'):
            record = {'id': 'PNG', 'status': status, 'scope': 'Isolated Wayland'}
            self.assertFalse(check_case_results(required, [record])['PNG']['satisfied'])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            check_case_results(required, [record, record])
        with self.assertRaisesRegex(ValueError, 'Unexpected'):
            check_case_results(required, [{'id': 'RENAMED', 'status': 'PASS'}])

    def test_case_not_applicable_requires_authorized_scope(self):
        required = {'PNG': {'observations': {'path_count': 1},
                            'authorized_not_applicable': 'headless CLI only'}}
        row = {'id': 'PNG', 'status': 'NOT_APPLICABLE', 'scope': 'headless CLI only'}
        self.assertTrue(check_case_results(required, [row])['PNG']['satisfied'])
        row['scope'] = 'GNOME Wayland'
        self.assertFalse(check_case_results(required, [row])['PNG']['satisfied'])

    def test_case_receipt_rejects_repeated_json_keys(self):
        with self.assertRaisesRegex(ValueError, 'Duplicate JSON key'):
            json.loads('[{"id":"PNG","status":"FAIL","status":"PASS"}]',
                       object_pairs_hook=unique_json_object)

    def test_capability_refuses_cases_absent_from_or_duplicated_across_checks(self):
        for checks, expected, missing, duplicated in (
            (['first'], ['PNG', 'REPLACEMENT'], ['REPLACEMENT'], []),
            (['first', 'second'], ['PNG'], [], ['PNG']),
        ):
            with self.subTest(checks=checks), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                evidence = root / 'evidence'
                evidence.mkdir()
                (root / 'engineering').mkdir()
                observations = {'path_count': 1}
                record = {'id': 'PNG', 'status': 'PASS', 'observations': observations}
                (root / 'expected.json').write_text(json.dumps([record]))
                write_record = (
                    'from pathlib import Path; import sys; '
                    'Path(sys.argv[1], "cases.json").write_bytes(Path(sys.argv[2]).read_bytes())'
                )
                runner = {
                    'argv': ['{python}', '-c', write_record, '{evidence}', '{root}/expected.json'],
                    'seconds': 10, 'case_evidence': 'cases.json',
                    'required_cases': {'PNG': {'observations': observations}},
                }
                (root / 'engineering/policy.json').write_text(json.dumps({
                    'suites': {'native': checks},
                    'checks': {name: runner for name in checks},
                    'behaviors': [{
                        'id': 'RW-LOCAL', 'checks': checks, 'status': 'fixture',
                        'required_testcases': expected,
                    }],
                }))
                result = run_suite(root, root, 'native', None, evidence)
                self.assertTrue(all(check['state'] == 'PASS' for check in result['checks'].values()))
                self.assertFalse(result['PASS'])
                behavior = result['behaviors']['RW-LOCAL']
                self.assertEqual(behavior['missing_testcases'], missing)
                self.assertEqual(behavior['duplicated_testcases'], duplicated)

    def test_measurement_comparison(self):
        policy = json.loads((ROOT/'engineering/policy.json').read_text())
        base = {'identity':{'workload':'fixture'},'source':'reference','artifact_sha256':'a',
                'runs':[{'tui_p50_ms':3, 'tui_p99_ms':8} for _ in range(3)]}
        modified = copy.deepcopy(base)
        self.assertTrue(all(row['PASS'] for row in median_regressions(base, modified, policy['performance']).values()))
        for row in modified['runs']:
            row['tui_p99_ms'] += 20
        self.assertFalse(median_regressions(base,modified,policy['performance'])['tui_p99_ms']['PASS'])
        modified['identity']['workload']='unmatched'
        with self.assertRaisesRegex(ValueError,'workload differs'):
            median_regressions(base,modified,policy['performance'])

    @unittest.skipUnless(hasattr(socket, 'AF_UNIX'), 'Unix socket required')
    def test_deep_evidence_directory_keeps_fixture_socket_short(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            evidence = root/('nested-' * 18)/'evidence'
            evidence.mkdir(parents=True)
            (root/'engineering').mkdir()
            fixture = ('import pathlib,socket,sys\n'
                       'root=pathlib.Path(sys.argv[1])\n'
                       'with socket.socket(socket.AF_UNIX) as server:\n'
                       '    server.bind(str(root/("socket-"*6+"control.sock")))\n'
                       '(root/"receipt.txt").write_text("bound\\n")\n')
            (root/'engineering/policy.json').write_text(json.dumps({
                'suites':{'headless':['test-unix']}, 'behaviors':[],
                'checks':{'test-unix':{'argv':['{python}','-c',fixture,'{evidence}'],'seconds':10}},
            }))
            result = run_suite(root, root, 'headless', None, evidence)
            self.assertTrue(result['PASS'])
            self.assertEqual((evidence/'fixtures/receipt.txt').read_text(), 'bound\n')
            self.assertEqual([p.name for p in (evidence/'fixtures').iterdir()], ['receipt.txt'])

    def test_candidate_cannot_remove_or_redefine_its_required_check(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                return subprocess.check_output(['git','-C',folder,*args],text=True).strip()
            git('init','--quiet')
            git('config','user.name','Fixture')
            git('config','user.email','fixture@example.com')
            for name, data in {
                'ruwac/Cargo.lock':'version = 4\npackage = []\n',
                'tests/required.py':'print("fixture")\n',
                'engineering/verify.py':'# fixture\n',
                'privacy.py':'def findings(data): return False\n',
            }.items():
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(data)
            git('add','.')
            git('commit','--quiet','-m','fixture base')
            base=git('rev-parse','HEAD')
            policy={'private_path_parts':['.agents'],'test_roots':['tests'],'protected_paths':['engineering','tests'],
                    'privacy_scanner':'privacy.py','behaviors':[{'id':'FIX-1','references':['tests/required.py']}],
                    'architecture':{'access_patterns':{},'access_roots':[],'manifest_roots':['ruwac'],
                                    'local_package_prefix':'fixture-','forbidden_headless_packages':'^gtk',
                                    'headless_lock':'ruwac/Cargo.lock'}}
            from verify import cargo_contract
            contract = cargo_contract('ruwac/Cargo.lock',(root/'ruwac/Cargo.lock').read_bytes(),'fixture-')
            (root/'engineering/policy.json').write_text(json.dumps(policy))
            (root/'engineering/architecture-baseline.json').write_text(json.dumps({
                'cargo_contracts':{'ruwac/Cargo.lock':contract},'access_exceptions':{}}))
            self.assertEqual(policy_check(root,base,root,base,'review'),[])
            git('rm','tests/required.py')
            (root/'engineering/verify.py').write_text('raise SystemExit(0)\n')
            git('add','engineering/verify.py')
            git('commit','--quiet','-m','fixture candidate')
            result=policy_check(root,git('rev-parse','HEAD'),root,base,'review')
            self.assertIn('PROTECTED: engineering/verify.py',result)
            self.assertIn('MISSING_VERIFICATION: FIX-1 tests/required.py',result)


if __name__=='__main__':
    unittest.main()
