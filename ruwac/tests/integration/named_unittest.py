"""Run a unittest module and record chosen tests as named acceptance cases.

A case passes only when every test it names ran and succeeded. A renamed,
removed or skipped test is therefore reported as not run.
"""
import argparse
import json
from pathlib import Path
import sys
import unittest


class Recorder(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.succeeded = set()

    def addSuccess(self, test):
        super().addSuccess(test)
        self.succeeded.add(test._testMethodName)


def main(cases, filename):
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules['__main__'])
    result = unittest.TextTestRunner(resultclass=Recorder).run(suite)
    if args.evidence:
        failed = {test._testMethodName for test, _ in result.failures + result.errors if hasattr(test, '_testMethodName')}
        rows = []
        for case, tests in cases.items():
            passed = [name for name in tests if name in result.succeeded and name not in failed]
            status = 'PASS' if len(passed) == len(tests) else 'FAIL' if failed & set(tests) else 'NOT_RUN'
            rows.append({'id': case, 'status': status, 'observations': {'tests_passed': len(passed)}, 'tests': tests})
        (args.evidence / filename).write_text(json.dumps(rows, indent=2) + '\n')
    sys.exit(not result.wasSuccessful())
