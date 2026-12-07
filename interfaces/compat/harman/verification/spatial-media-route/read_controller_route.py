#!/usr/bin/env python3
"""Read the Bluetooth controller dump and connection log from a single sheng run."""
import argparse
import json
import re
from pathlib import Path


def one(pattern, text):
    values = set(re.findall(pattern, text, re.MULTILINE))
    if len(values) != 1:
        raise ValueError(f'Expected one distinct match for {pattern!r}, got {len(values)}')
    return values.pop()


def inspect(text):
    first_log = re.search(r'^\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} +\d+ +\d+ [VDIWEF] ', text, re.M)
    if not first_log:
        raise ValueError('Missing timestamped Bluetooth log')
    dump, log = text[:first_log.start()], text[first_log.start():]
    event = r'^\d\d-\d\d \d\d:\d\d:\d\d\.\d{{3}} +{} +\d+ I bluetooth-a2dp-aidl: [^\n]*?'
    controller = int(one(r'^\s*a2dp_offload_v2_support: ([01])\s*$', dump))
    codec = one(r'^\s*mCodecConfig: \{codecName:([^,]+),', dump)
    endpoint = one(r'^\s*Active: [^:\s]+(?::[^:\s]+){5}: (.+?)\s*$', dump)
    pid, route = one(event.format(r'(\d+)') + r'GetProviderInfo: (a2dp hw offload v2 is not supported by the controller, not going to load the ProviderInfo|successfully loaded provider info|a2dp offload codec extensibility is enabled, but the provider info is empty)\s*$', log)
    legacy = one(event.format(re.escape(pid)) + r'UpdateOffloadingCapabilities: (enabled|disabled) offloading capability=AudioCapabilities\{a2dpCapabilities: CodecCapabilities\{codecType: VENDOR,', log)
    if controller == 0 and route == 'successfully loaded provider info':
        raise ValueError('Controller dump conflicts with the provider log')
    return {'endpoint': endpoint, 'negotiated_codec': codec, 'controller_v2': bool(controller),
            'provider_info': route, 'legacy_vendor_offload': legacy, 'bluetooth_pid': int(pid)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path)
    args = parser.parse_args()
    print(json.dumps(inspect(args.capture.read_text()), indent=2))
