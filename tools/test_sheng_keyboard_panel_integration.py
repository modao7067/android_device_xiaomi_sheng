#!/usr/bin/env python3
"""Verify the native sheng keyboard sources and reject a corrupted sleep command."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(argv, cwd, env=None):
    result = subprocess.run(list(map(str, argv)), cwd=cwd, env=env,
                            capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f'{argv}:\n{result.stdout}{result.stderr}')
    return result.stdout.strip()


def verify(source, project):
    contract = project / 'scripts/android_source_contract.py'
    pins = runpy.run_path(str(contract))['EXPECTED']
    panel = 'k618/sheng-ports/keyboard/sheng_nanosic_panel.h'
    caps = 'k618/sheng-ports/keyboard/sheng_nanosic_caps.h'
    for name in (panel, caps, 'k618/sheng-ports/keyboard/sheng_nanosic.c'):
        assert name in pins, name
    with tempfile.TemporaryDirectory(prefix='sheng-keyboard-panel-') as temporary:
        build = Path(temporary)
        for name, expected in pins.items():
            assert sha(source / name) == expected, name
            target = build / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, target)
        env = dict(os.environ, BUILD_ROOT=str(build), PYTHONDONTWRITEBYTECODE='1')
        command = [sys.executable, str(contract)]
        success = run(command, project, env)
        header = build / panel
        data = header.read_bytes()
        assert b'0x5d' in data
        header.write_bytes(data.replace(b'0x5d', b'0x5c', 1))
        rejected = subprocess.run(command, cwd=project, env=env, capture_output=True)
        assert rejected.returncode != 0 and panel.encode() in rejected.stderr
        assert sha(source / panel) == pins[panel]
    return dict(passed=True, final_source_sha256=pins, incorrect_sleep_command_rejected=True,
                production_source_contract_output=success, original_sources_unchanged=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', required=True, type=Path, help='Prepared root containing k618')
    parser.add_argument('--project-root', required=True, type=Path, help='Native sheng kernel project')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    result = verify(args.source_root.resolve(), args.project_root.resolve())
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({key: value for key, value in result.items() if key != 'final_source_sha256'}, indent=2))
