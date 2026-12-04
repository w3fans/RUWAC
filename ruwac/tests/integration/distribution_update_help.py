#!/usr/bin/env python3
"""Verify that read-only or invalid package commands cannot initiate migration."""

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
        helper.write_text('#!/bin/sh\nfor arg do\n'
                          '    if [ "$arg" = --retire-user ]; then printf "Legacy migration requested\\n" >&2; fi\n'
                          'done\nexit 97\n')
        helper.chmod(0o700)
        env = dict(os.environ, PATH=str(cli.parent))

        for flag in ('--help', '-h'):
            result = subprocess.run([cli, 'update', flag], env=env, text=True,
                                    capture_output=True, timeout=5)
            assert result.returncode == 0, (flag, result.stderr)
            assert result.stderr == '', (flag, result.stderr)
            for command in ('check', 'status', 'apply'):
                assert f'ruwac update {command}' in result.stdout, (flag, result.stdout)

        for flag in ('--check', '-c'):
            result = subprocess.run([cli, 'update', flag, '--not-an-option'], env=env,
                                    text=True, capture_output=True, timeout=5)
            assert result.returncode == 1, (flag, result.stderr)
            assert 'usage: ruwac [--host HOST] update check' in result.stderr, result.stderr

        for flags in (('--rollback',), ('--install', '--prefix', str(root))):
            result = subprocess.run([cli, 'update', *flags], env=env, text=True,
                                    capture_output=True, timeout=5)
            assert result.returncode == 1, (flags, result.stderr)
            assert 'Unsupported package update options' in result.stderr, result.stderr

        for flags in ((), ('--install',), ('-i',)):
            result = subprocess.run([cli, 'update', *flags], env=env, text=True,
                                    capture_output=True, timeout=5)
            assert 'Legacy migration requested' in result.stderr, (flags, result.stderr)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', required=True, type=Path)
    verify(parser.parse_args().binary)
    print('Distribution package update help, check aliases and explicit migration PASS')
