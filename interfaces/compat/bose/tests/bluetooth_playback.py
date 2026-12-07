#!/usr/bin/env python3
"""Verify sheng A2DP playback from BoseReadback AudioEffect snapshots and audio policy."""
import argparse
import json
import re
import subprocess
from pathlib import Path

from replay_dap_window import media_client, one

BASS, VOICE, DEFAULT = '低音增强', '清晰人声', '默认'
MODES = (BASS, VOICE, DEFAULT)
PARAMS = (104, 105, 108)
PORTS = range(7)
HEADPHONES = (3, 4, 5)
OBSERVER_SHA256 = 'f368495cf1720949e20cf5767679acd9704397ee8300a3755da3fc4342bb6b1e'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def snapshot(text):
    lines = text.splitlines()
    profile, enabled, effect = one(r'^BEFORE profile=(\d+) enabled=(true|false) control=false effect_id=(\d+)$', text)
    # Require exactly one reading per cell, including an explicitly empty OTHER tuning.
    require(len(lines) == 2 + len(PORTS) * (len(PARAMS) + 2), 'incomplete or duplicate AudioEffect readings')
    controls = [[int(one(rf'^PORT profile={profile} port={port} param={param} value=(-?\d+)$', text))
                 for param in PARAMS] for port in PORTS]
    endpoints = [list(map(int, one(rf'^ENDPOINT {p} (-?\d+) (-?\d+)$', text))) for p in PORTS]
    tunings = [one(rf'^TUNING {p}[ \t]*([A-Za-z0-9_]*)[ \t]*$', text) for p in PORTS]
    gains = json.loads(one(r'^GEQ (\[[^\n]+\])$', text))
    require(len(gains) == 20 and all(type(v) is int for v in gains), 'expected 20 GEQ gains')
    return dict(profile=int(profile), effect=int(effect), enabled=enabled == 'true', controls=controls,
                endpoints=endpoints, tunings=tunings, geq=gains)


def playback(policy, state):
    status = 'Enabled' if state['enabled'] else 'Disabled'
    io = one(rf"Effect ID: {state['effect']}; Attached to I/O handle: (\d+); Session: 0;\n"
             rf' +Music Effect\? yes; "DAP_offload"; {status}; Active$', policy)
    mix, sink, device, address = one(rf'\[src  1\] Mix Port ID: (\d+); I/O handle: {io};\n'
                                     r' +\[sink 1\] Device Port ID: (\d+); \{(AUDIO_DEVICE_OUT_BLUETOOTH_A2DP(?:_HEADPHONES)?), @:([^;}]+)\}$', policy)
    client = media_client(policy, mix, io, device)
    one(rf"^ +id 1: Port ID: {client['track_port']}; Session ID: {client['track_session']}; uid {client['uid']}; State: Active\n"
        r'[^\n]*\n[^\n]*\n +Stream: (3); Flags: [^\n]*InternalMute: No$', policy)
    return dict(**client, io=int(io), mix_port=int(mix), sink=int(sink), address=address, dap=state['effect'])


def check_program(mode, state, base):
    require(state['enabled'] and state['effect'] == base['effect'], f'{mode}: DAP not active or changed')
    if mode == DEFAULT:
        names = base['tunings'].copy()
        names[4] = 'default_bluetooth'
        require(state == dict(base, enabled=True, tunings=names), 'Default did not restore seven-port settings')
        return
    profile, name, hp_values, intensity = ((9, 'super_bass', [2, 1, 3], 7) if mode == BASS
                                          else (10, 'super_loudness', [3, 1, 4], 9))
    names = base['tunings'].copy()
    names[4] = name
    require(state['profile'] == profile and state['tunings'] == names, f'{mode}: profile or tuning mismatch')
    require(state['geq'] == [0] * 20, f'{mode}: GEQ mismatch')
    for port in PORTS:
        controls = hp_values if port in HEADPHONES else [2, 0, 6]
        amount = intensity if port in HEADPHONES else (9 if port == 0 else 6)
        require(state['controls'][port] == controls and state['endpoints'][port] == [1, amount],
                f'{mode}: controls or IEQ enable/amount mismatch on port {port}')


def replay(folder):
    def read(name):
        return (folder / name).read_text(encoding='utf-8-sig')

    base = snapshot(read('before-headphone.txt'))
    require(0 <= base['profile'] <= 8, 'expected ordinary baseline profile')
    route = playback(read('before-policy.txt'), base)
    stages = {}
    for mode in MODES:
        state = snapshot(read(mode + '-ports.txt'))
        for suffix in ('-before.txt', '-policy.txt'):
            require(playback(read(mode + suffix), state) == route, f'{mode}: session, effect or A2DP route changed')
        check_program(mode, state, base)
        stages[mode] = state
    require(snapshot(read('released-headphone.txt')) == base, 'release did not restore the complete baseline')
    return dict(playback=route, dms_port=4, stages=stages, released=base)


def capture(args):
    """The operator selects programs in the product UI. All device commands are reads."""
    jar = args.observer
    require(re.fullmatch(r'/data/local/tmp/[A-Za-z0-9_./-]+\.jar', jar), 'expected a staged observer jar path')

    def shell(*cmd):
        return subprocess.check_output([args.adb, '-s', args.serial, 'shell', *cmd], text=True,
                                       encoding='utf-8', timeout=30).rstrip('\n') + '\n'

    require(shell('getprop', 'ro.product.device').strip() == 'sheng', 'expected sheng')
    require(shell('sha256sum', jar).split()[0] == OBSERVER_SHA256, 'unexpected BoseReadback jar')
    args.folder.mkdir(parents=True, exist_ok=False)

    def record(name, *cmd):
        (args.folder / name).write_text(shell(*cmd), encoding='utf-8')

    observer = (f'CLASSPATH={jar}', 'app_process', '/system/bin', 'BoseReadback', 'tunings')
    policy = ('dumpsys', 'media.audio_policy')
    input('播放音乐并保持 A2DP 耳机连接，在原音效下按回车采集基线。')
    record('before-policy.txt', *policy)
    record('before-headphone.txt', *observer)
    for mode in MODES:
        input(f'在产品选择器选 Bose「{mode}」，待界面稳定后按回车。')
        record(mode + '-before.txt', *policy)
        record(mode + '-ports.txt', *observer)
        record(mode + '-policy.txt', *policy)
    input('恢复测试前的音效，按回车采集释放状态。')
    record('released-headphone.txt', *observer)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    archive = actions.add_parser('archive', help='replay the directory containing before-headphone.txt')
    archive.add_argument('folder', type=Path)
    live = actions.add_parser('capture', help='observe product UI selections on an explicitly selected device')
    live.add_argument('folder', type=Path, help='new capture directory')
    live.add_argument('--serial', required=True)
    live.add_argument('--observer', required=True, help='device path to the release BoseReadback.jar')
    live.add_argument('--adb', default='adb')
    args = parser.parse_args()
    if args.action == 'capture':
        capture(args)
    print(json.dumps(replay(args.folder), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
