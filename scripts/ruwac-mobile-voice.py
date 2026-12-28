#!/usr/bin/env python3
"""Fedora entry point for the private RUWAC mobile voice adapter."""

import os
from pathlib import Path
import sys


def main():
    arguments = sys.argv[1:]
    if not {"--engine", "--ruwac", "--reviewed-target"}.issubset(arguments):
        sys.exit("A reviewed engine and foreground are required")
    root = Path(__file__).resolve().parent
    os.execv(sys.executable, [
        sys.executable, "-I", str(root / "linux-voice-pcm-host.py"),
        str(root / "remote-agent.py"), str(root / "voice-audio.py"), *arguments,
    ])


if __name__ == "__main__":
    main()
