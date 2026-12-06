#!/usr/bin/env python3
"""Verify the archived sheng classic speaker port trials using local files only."""
import argparse
import hashlib
import json
from pathlib import Path

from replay_dap_window import media_client, one

PARAMS = (104, 105, 108)
PORT_SNAPSHOT = 'df9dd006c9f181124c56056dceb9e59732244b27ec7446143254dac09be719b3'
HASHES = {
    'ports.txt': PORT_SNAPSHOT,
    'classic-after-release.txt': PORT_SNAPSHOT,
    'classic.txt': 'dda81410ea2461c6dd6591d6cd1a839e5ccbcb336e371c77319dc970d113b683',
    'classic-policy-before.txt': '4e461a9dc8c1f7c9f4cd3951b8129d87e44fe0fa42d97581caa902b6d08808c2',
    'classic-policy-after.txt': 'bc3c3f55a0c3b2376a9c774be810e049b3a9f186631f31b3ef61d458af66ff3c',
    'classic-build.json': 'b3f3879e1f7c71c3b3e63bb3cabf7d92cf2dee1a8ed554a12e12d8f18e924a02',
    'trial-after-release.txt': PORT_SNAPSHOT,
    'trial.txt': 'caff76c39a36ae84ad0ad79c585b2344a31855848078b0cc5f447f6f916d70da',
    'trial-policy-before.txt': '1e97ef9b1ee2aef21dd6a3cd21f950e5c870a002444315fee7b64d918b538bfe',
    'trial-policy-after.txt': '7db9c84bf0047b9d20b97bd393f54f1defb338d25afbf2d7d51ca19098b9c4b3',
    'build-review.json': 'bf73e03d3e5ec3143b8319cb3e9a8f926ecc2ba9670a61e9dd993e8809eff4da',
    'trial-build.json': '33f1e3fc1fbdc8ed4a7e7ff8fca3bfdadc23c368c359dadc665b221ca2593a2b',
}


def route(policy, effect):
    io = one(rf'Effect ID: {effect}; Attached to I/O handle: (\d+); Session: 0;\n'
             r' +Music Effect\? yes; "DAP_offload"; Enabled; Active$', policy)
    mix, sink = one(rf'\[src  1\] Mix Port ID: (\d+); I/O handle: {io};\n'
                    r' +\[sink 1\] Device Port ID: (\d+); \{AUDIO_DEVICE_OUT_SPEAKER, @:\}$', policy)
    return dict(io=int(io), speaker_device_port=int(sink), **media_client(policy, mix, io, 'AUDIO_DEVICE_OUT_SPEAKER'))


def port_values(snapshot, effect):
    one(rf'^BEFORE profile=0 enabled=true control=false effect_id={effect}$', snapshot)
    return [[int(one(rf'^PORT profile=0 port={port} param={param} value=(-?\d+)$', snapshot))
             for param in PARAMS] for port in range(7)]


def check_matrices(log, prefix, baseline, speaker):
    applied = [row.copy() for row in baseline]
    applied[0] = speaker
    for stage, expected in [('BASE', baseline), ('APPLIED', applied), ('RESTORED', baseline)]:
        if json.loads(one(rf'^{prefix}{stage}=(.+)$', log)) != expected:
            raise ValueError(f'{prefix}{stage} matrix differs from expected values')


def verify_trial(text, run):
    log = text[f'{run}.txt']
    effect = one(r'^BEFORE profile=0 enabled=true control=true effect_id=(\d+)$', log)
    before = route(text[f'{run}-policy-before.txt'], effect)
    if before != route(text[f'{run}-policy-after.txt'], effect):
        raise ValueError('DAP speaker route or media session changed')
    baseline = port_values(text['ports.txt'], effect)
    if baseline[0] != [0, 1, 4]:
        raise ValueError('unexpected speaker starting values')
    cases = [('Default-reference', 0, baseline, [0, 1, 3])]
    if run == 'classic':
        music = [[2, 0, 6] for _ in range(7)]
        cases.extend([('Bass_Boost', 2, music, [2, 1, 3]), ('Clear_Voice', 2, music, [0, 1, 5])])
    programs = {}
    for name, profile, matrix, target in cases:
        check_matrices(log, name + ' ' if run == 'classic' else '', matrix, target)
        programs[name] = dict(profile=profile, speaker_before=matrix[0], speaker_applied=target,
                              speaker_restored=matrix[0])
    if port_values(text[f'{run}-after-release.txt'], effect) != baseline:
        raise ValueError('profile 0 port readback after release differs from baseline')
    return dict(programs=programs, dap_effect_id=int(effect), **before, opcode=2, dms_port=0,
                monitored_parameters=PARAMS, monitored_ports=list(range(7)), post_release_profile=0)


def replay(directory):
    text = {}
    for name, digest in HASHES.items():
        raw = (directory / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f'unreviewed trial evidence in {name}')
        text[name] = raw.decode().replace('\r\n', '\n')
    for receipt, jar in [('build-review.json', 'sheng-dolby-profile-probe.jar'), ('trial-build.json', 'trial.jar'),
                         ('classic-build.json', 'classic.jar')]:
        if hashlib.sha256((directory / jar).read_bytes()).hexdigest() != json.loads(text[receipt])['jar_sha256']:
            raise ValueError(f'{jar} identity differs from build receipt')
    return {run: verify_trial(text, run) for run in ('trial', 'classic')}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    try:
        print(json.dumps(replay(parser.parse_args().directory), indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')
