#!/usr/bin/env python3
"""Check the active music route, LHDCv5 encoder counters and a single MiSound enable."""
import argparse
import json
import re
from pathlib import Path


def one(pattern, text):
    values = re.findall(pattern, text, re.MULTILINE)
    if len(values) != 1:
        raise ValueError(f'Expected one match for {pattern}, got {len(values)}')
    return values[0]


def encoder(text):
    one(r'^\s*mCodecConfig: \{codecName:LHDCv5,[^\n]*mSampleRate:0x2\(48000\)[^\n]*'
        r'mBitsPerSample:0x2\(24\)[^\n]*mChannelMode:0x2\(STEREO\)', text)
    # Other codec implementations print the same counter labels in this dump.
    counts = one(r'^\s*PCM read counts \(expected/actual\)\s*:\s*(\d+) / (\d+)\s*\n'
                 r'\s*PCM read bytes \(expected/actual\)\s*:\s*(\d+) / (\d+)\s*\n'
                 r'\s*LHDC saved transmit queue length\s*:', text)
    return dict(reads=int(counts[1]), pcm_bytes=int(counts[3]))


def route(text, state):
    mix, io, block = one(r'^  \d+\. Port ID: (\d+); I/O handle: (\d+); IOProfile name:a2dp spatial output;'
                         r'([^\n]*AUDIO_OUTPUT_FLAG_SPATIALIZER[\s\S]*?)(?=^  \d+\. Port ID:|^ Inputs)', text)
    session, uid = one(r'^ +\d+\. Port ID: \d+; Session ID: (\d+); uid (\d+); State: Active\s*\n'
                       r'[^\n]*\n[^\n]*AUDIO_USAGE_MEDIA', block)
    sink = one(rf'\[src  1\] Mix Port ID: {mix}; I/O handle: {io};\s+\[sink 1\] Device Port ID: (\d+); '
               r'\{AUDIO_DEVICE_OUT_BLUETOOTH_A2DP,', text)
    effect = one(rf'Effect ID: (\d+); Attached to I/O handle: {io}; Session: 0;\s+'
                 rf'Music Effect\? yes; "MiSound"; {state}; Active', text)
    return dict(session=int(session), uid=int(uid), io=int(io), sink=int(sink), effect=int(effect))


def verify(directory):
    def read(name):
        return (directory / name).read_text(encoding='utf-8-sig')

    playback = route(read('policy-at-start.txt'), 'Disabled')
    if any(route(read(name), 'Enabled') != playback for name in ('before-policy.txt', 'after-policy.txt')):
        raise ValueError('Music or effect changed endpoint during observation')
    first, last = (encoder(read(f'encoder-{i}.txt')) for i in (1, 2))
    delta = {key: last[key] - first[key] for key in first}
    if min(delta.values()) <= 0:
        raise ValueError('Software encoder did not advance')
    log = read('hal.log')
    start = read('switch-time.txt').strip()
    enabled = [m for m in re.finditer(r'^(\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}) +(\d+) +(\d+) '
               r'D MiSoundQdspGefDriver: setEffectModuleEnabled\(\): enable 1, device_id: 128, sample_rate: 48000$', log, re.M)
               if m[1] >= start]
    if not enabled:
        raise ValueError('Missing MiSound enable following the UI switch')
    event = enabled[0]
    if 'SetUp: session_type=A2DP_SOFTWARE_ENCODING_DATAPATH' not in log[:event.start()]:
        raise ValueError('Missing Bluetooth software session setup')
    thread = '\n'.join(line for line in log[event.start():].splitlines()
                       if re.match(rf'^[\d: .-]+ +{event[2]} +{event[3]} ', line))
    failure = 'Failed to enable/disable Misound module in real time'
    live, marker, _ = thread.partition(failure)
    if not marker or live.count('Failed to set global parameter 4, status -22') != 4 or live.count('and PAL Device ID 8') != 4:
        raise ValueError('Different real-time write outcome')
    return dict(playback=playback, codec='LHDCv5', transport='A2DP_SOFTWARE_ENCODING_DATAPATH',
                encoder_before=first, encoder_after=last, delta=delta, enable_time=event[1],
                live_write_status=[-22]*4, scene_6_tested=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    print(json.dumps(verify(parser.parse_args().directory), indent=2))
