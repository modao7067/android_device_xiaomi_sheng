#!/usr/bin/env python3
"""Replay the sheng 2026-12-07 speaker archives. Never opens an effect or a device.

Exit 0 = active DAP read verified, 2 = disabled DAP window, 1 = invalid evidence.
The policy and AudioFlinger sections are successive observations, not atomic.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

WINDOW = 'c7b5123bdd90f93f182fb0d2b2133355c0566591fad96f397a63f0b5cd394e66'
IMPL = '9d4921da-8225-4f29-aefa-39537a04bcaa'
TYPE = '46d279d9-9be7-453d-9d7c-ef937f675587'


def one(pattern, text):
    found = re.findall(pattern, text, re.MULTILINE)
    if len(found) != 1:
        raise ValueError(f'expected one match for {pattern!r}, got {len(found)}')
    return found[0]


def replay(raw):
    if hashlib.sha256(raw).hexdigest() != WINDOW:
        raise ValueError('not the reviewed speaker window; do not combine dumps from other sessions')
    text = raw.decode().replace('\r\n', '\n')
    policy = one(r'^START_POLICY\n([\s\S]+?)^START_FLINGER$', text)
    flinger = one(r'^START_FLINGER\n([\s\S]+?)^START_MIXER$', text)
    result = speaker_observation(policy, flinger)
    return dict(result, archive_sha256=WINDOW, active_profile=None, dms_endpoint=None,
                restore_verified=False,
                decision='BLOCKED: historical framework route only; no same-context DMS baseline')


def media_client(policy, mix, io, device):
    output = one(rf'^  \d+\. Port ID: {mix}; I/O handle: {io}; IOProfile ([\s\S]+?)(?=^  \d+\. Port ID:|^ Inputs)', policy)
    one(rf'^ +Devices: \{{{device}, @:[^;}}]*\}}$', output)
    port, session, uid = one(r'^ +id 1: Port ID: (\d+); Session ID: (\d+); uid (\d+); State: Active\n'
                             r'[^\n]*\n +Attributes: \{ Content type: AUDIO_CONTENT_TYPE_MUSIC Usage: AUDIO_USAGE_MEDIA ', output)
    return dict(track_port=int(port), track_session=int(session), uid=int(uid))


def speaker_observation(policy, flinger):
    effect, io, session, enabled = one(
        r'Effect ID: (\d+); Attached to I/O handle: (\d+); Session: (\d+);\n'
        r' +Music Effect\? yes; "DAP_offload"; (Enabled|Disabled); Active$', policy)
    mix, sink = one(rf'\[src  1\] Mix Port ID: (\d+); I/O handle: {io};\n'
                    r' +\[sink 1\] Device Port ID: (\d+); \{AUDIO_DEVICE_OUT_SPEAKER, @:\}$', policy)
    client = media_client(policy, mix, io, 'AUDIO_DEVICE_OUT_SPEAKER')
    thread = one(rf'^Output thread [^\n]+\n  I/O handle: {io}\n  Standby: no\n([\s\S]+?)(?=^Output thread|^[-] Output thread)', flinger)
    one(r'^  Output devices: 0x2 \(AUDIO_DEVICE_OUT_SPEAKER\)$', thread)
    block = one(rf'^\s*Effect ID {effect}:\n([\s\S]+?)^\s*Effect ID {effect} HAL dump:', thread)
    one(rf'- UUID: {IMPL}\n\s*- TYPE: {TYPE}$', block)
    fx_session, flag = one(r'Session State Registered Internal Enabled Suspended:\n\s*(\d+) +\d+ +y +n +([yn]) +n$', block)
    if int(fx_session) != int(session) or (flag == 'y') != (enabled == 'Enabled'):
        raise ValueError('policy and flinger disagree about DAP')
    owner = one(r'^\s*(\d+) +10 +yes +yes +\d+ +\d+$', block)
    one(rf'^ +{owner} +\d+ +org\.lineageos\.sheng\.dolby$', flinger)
    return dict(io=int(io), mix_port=int(mix), speaker_device_port=int(sink),
                **client, dap_session=int(session), dap_effect_id=int(effect),
                dap_impl=IMPL, dap_type=TYPE, dap_enabled=(flag == 'y'), controller_pid=int(owner))


# Reviewed together. Never join policy, flinger and getter output from different runs.
DAP_READ = {
    'policy-before.txt': '22894f0150eb3b22af8e58c562f4e314f8a38c3a2c535708069887409e80afb9',
    'policy-after.txt': 'ce871a41a2940a2ffb5c58866d643a72dbac936276c459636688568813723bf3',
    'flinger.txt': 'b48eed1d72f7b1885f649657dfd6d11bb48d940aba8ec302b120224e34c4e161',
    'profile.txt': 'd42208777f979ff33b05be65f38d07cb969240366fa16cba13c86961bf6c72dc',
    'a2dp-policy.txt': 'c9c34acddba2eb9c7eacca13c8fdb0f125b6a92769fc4d8ebefae30b092b809a',
    'a2dp-profile.txt': 'd42208777f979ff33b05be65f38d07cb969240366fa16cba13c86961bf6c72dc',
    'build-review.json': '49ee12081087190de703be77e00d2922d01f2d6d1672f3a20d46999b88cd7b5a',
}


def replay_read(directory):
    texts = {}
    for name, digest in DAP_READ.items():
        raw = (directory / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f'unreviewed DAP read evidence in {name}')
        texts[name] = raw.decode().replace('\r\n', '\n')
    jar = (directory / 'sheng-dolby-profile-probe.jar').read_bytes()
    jar_hash = hashlib.sha256(jar).hexdigest()
    if jar_hash != json.loads(texts['build-review.json'])['jar_sha256']:
        raise ValueError('probe JAR differs from build review')
    before = speaker_observation(texts['policy-before.txt'], texts['flinger.txt'])
    after = speaker_observation(texts['policy-after.txt'], texts['flinger.txt'])
    if before != after or not before['dap_enabled']:
        raise ValueError('active DAP and framework speaker route required around GET')
    reply = texts['profile.txt']
    profile, effect = one(r'^BEFORE profile=(\d+) enabled=true control=false effect_id=(\d+)$', reply)
    if int(effect) != before['dap_effect_id']:
        raise ValueError('GET and flinger effect IDs differ')
    parameters = {}
    for param, count in ((104, 1), (105, 1), (106, 1), (108, 1), (110, 20)):
        values = json.loads(one(rf'^PARAM profile={profile} id={param} value=(\[[^\n]*\])$', reply))
        if len(values) != count or any(type(value) is not int for value in values):
            raise ValueError(f'invalid DMS reply for {param}')
        parameters[str(param)] = values
    # Independent route observation, not a second half of a SET/restore trial.
    bt = texts['a2dp-policy.txt']
    bt_io = one(rf'Effect ID: {effect}; Attached to I/O handle: (\d+); Session: 0;\n'
                r' +Music Effect\? yes; "DAP_offload"; Enabled; Active$', bt)
    bt_mix, bt_sink = one(rf'\[src  1\] Mix Port ID: (\d+); I/O handle: {bt_io};\n'
                  r' +\[sink 1\] Device Port ID: (\d+); \{AUDIO_DEVICE_OUT_BLUETOOTH_A2DP,', bt)
    comparison = dict(**media_client(bt, bt_mix, bt_io, 'AUDIO_DEVICE_OUT_BLUETOOTH_A2DP'),
                      dap_effect_id=int(effect), io=int(bt_io), mix_port=int(bt_mix), device_port=int(bt_sink),
                      identical_get_output=(texts['a2dp-profile.txt'] == reply))
    return dict(before, a2dp_comparison=comparison, active_profile=int(profile), shell_has_control=False, parameters=parameters,
                evidence_sha256=DAP_READ, probe_jar_sha256=jar_hash, dms_endpoint=None,
                speaker_only_write_verified=False, cross_endpoint_write_verified=False,
                restore_verified=False, decision='PASS: archived active DAP profile read')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('window', type=Path, help='misound window.txt or bose-dap-read-20261207-001014 directory')
    args = parser.parse_args()
    try:
        result = replay_read(args.window) if args.window.is_dir() else replay(args.window.read_bytes())
        print(json.dumps(result, indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')
    raise SystemExit(0 if result['dap_enabled'] else 2)
