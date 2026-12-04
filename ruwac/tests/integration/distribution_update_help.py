#!/usr/bin/env python3
"""Verify that package update help cannot invoke the per-user updater."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def verify(binary):
    with tempfile.TemporaryDirectory(prefix='ruwac-update-help-') as name:
        root = Path(name)
        marker = root / 'share/ruwac/rpm-installation.json'
        marker.parent.mkdir(parents=True)
        marker.write_text('{"kind":"distribution"}\n')
        cli = root / 'bin/ruwac'
        cli.parent.mkdir()
        shutil.copy2(binary, cli)
        helper = cli.with_name('python3')
        helper.write_text('#!/bin/sh\nprintf "Unexpected update helper invocation\\n" >&2\nexit 97\n')
        helper.chmod(0o700)
        env = dict(os.environ, PATH=str(cli.parent))

        for flag in ('--help', '-h'):
            result = subprocess.run([cli, 'update', flag], env=env, text=True,
                                    capture_output=True, timeout=5)
            assert result.returncode == 0, (flag, result.stderr)
            assert result.stderr == '', (flag, result.stderr)
            for command in ('check', 'status', 'apply'):
                assert f'ruwac update {command}' in result.stdout, (flag, result.stdout)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', required=True, type=Path)
    verify(parser.parse_args().binary)
    print('Distribution package update help PASS')
