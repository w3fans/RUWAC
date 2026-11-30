"""Deterministic acceptance and rejection tests for the public verifier."""
from pathlib import Path
import copy
import json
import socket
import subprocess
import tempfile
import unittest

from verify import median_regressions, policy_check, run_suite

ROOT = Path(__file__).resolve().parents[1]


class Verification(unittest.TestCase):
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
