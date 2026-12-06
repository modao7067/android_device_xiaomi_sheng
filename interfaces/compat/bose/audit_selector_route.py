#!/usr/bin/env python3
"""Replay myron service switch tables and the sheng legacy SET_PARAM boundary."""
import argparse
import hashlib
import json
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

SHENG = Path(__file__).resolve().parents[3]
INPUTS = {
    'MiSound.apk': 'f312d20f7cffb4c318209775e2fb4858db018653ca53a93815b015fb7f43ed6d',
    'miui-framework.jar.stock': '5a9167d66ae845eb9131d1397c5d9a644a52493241d2d8cefeadaab7bd51cf22',
    'miui-services.jar.stock': '31b8be3e13ce7234e61a18fbaa809c3119cc46c8a3364870c3cb6b29827ca9f1',
    'libmisoundfx_aosp_aidl_ext.so.stock': '6aba68e6247cde89663bbd848c4b48163b0531c379a3da3045e7a80cbb691612',
    'audio_effects_config.json': 'cd873f82c5d5f8f339bb2455c63c7c37e64fbb24959b912f4f5c28ad06c8b25b',
    'audio_effects_config.xml': 'f3e99620e83540b805ca80832bc0981e74ed4a0674a58ee7cde4b0e55505a407',
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def checked_bytes(path, digest):
    data = path.read_bytes()
    check(hashlib.sha256(data).hexdigest() == digest, f'{path}: SHA-256 mismatch')
    return data


def word(data, offset):
    return struct.unpack_from('<I', data, offset)[0]


def profile_switch(dex, switch, effect_type):
    # Dalvik branch offsets count 16-bit code units from the switch opcode.
    check(dex[switch] == 0x2b, 'expected packed-switch')
    table = switch + 2 * struct.unpack_from('<i', dex, switch + 2)[0]
    signature, count, first = struct.unpack_from('<HHi', dex, table)
    check(signature == 0x100, 'invalid packed-switch table')
    index = effect_type - first
    target = switch + 6
    if 0 <= index < count:
        target = switch + 2 * struct.unpack_from('<i', dex, table + 8 + 4 * index)[0]
    check(dex[target] == 0x12 and dex[target + 1] & 15 == 0, 'expected const/4 v0')
    return dex[target + 1] >> 4


def effect_uuid(xml, name):
    return xml.find(f'.//{{*}}effects/{{*}}effect[@name="{name}"]').attrib['uuid']


def selector_calls(apk):
    # DEX offsets in t.m.V0. Check the resource load, token field and call in each
    # activation branch. L.a.p/q hold the reflected tokens.
    with ZipFile(apk) as archive:
        dex = archive.read('classes.dex')
    calls = {}
    for name, resource, field_pc, call_pc, field_id in [
        ('classic', 0x7f120029, 0x400a86, 0x400a8a, 0x315),
        ('balance', 0x7f120027, 0x400aa2, 0x400aa6, 0x316),
    ]:
        resource_pc = 0x400a34 if name == 'classic' else 0x400a42
        check(word(dex, resource_pc + 2) == resource, 'selector resource mismatch')
        check(dex[field_pc:field_pc + 4] == struct.pack('<HH', 0x0462, field_id), 'token field mismatch')
        check(dex[call_pc:call_pc + 6] == bytes.fromhex('6e30 4b04 4302'), 'activation call mismatch')
        check(dex[0x400a7c:0x400a7e] == bytes.fromhex('1212'), 'active flag mismatch')
        calls[name] = {'resource': hex(resource), 'bridge_field': hex(field_id), 'active': True}
    return calls


def replay(report):
    inputs = {name: checked_bytes(report / name, digest) for name, digest in INPUTS.items()}
    with ZipFile(report / 'miui-services.jar.stock') as jar:
        services = jar.read('classes.dex')
    with ZipFile(report / 'miui-framework.jar.stock') as jar:
        framework = jar.read('classes.dex')
    check(framework[0x152ece:0x152ed2] == bytes.fromhex('1300 1f00'), 'MiSound key changed')
    config = json.loads(Path(__file__).with_name('selector.json').read_text())
    donor_xml = ET.fromstring(inputs['audio_effects_config.xml'])
    sheng_xml = ET.parse(SHENG / 'configs/audio/sku_kalama/audio_effects.xml')
    uuids = {}
    for choice, donor_effect in [('bose_effect_classic', 'dap_hw'), ('bose_effect_balance', 'misoundfx')]:
        row = config['selectors'][choice]
        uuids[choice] = effect_uuid(donor_xml, donor_effect)
        check(uuids[choice] == effect_uuid(sheng_xml, row['target_effect']) == row['implementation_uuid'], choice)
    cases = {}
    for mode in range(5):
        dolby = profile_switch(services, 0x2a1a2c, mode)
        misound = profile_switch(services, 0x28b524, mode)
        check(dolby == misound == [0, 1, 0, 2, 0][mode], f'unexpected mapping for mode {mode}')
        cases[mode] = {'dolby_helper': dolby, 'misound_profile': misound}
    native = inputs['libmisoundfx_aosp_aidl_ext.so.stock']
    entry = 0x5d9f8 + 4 * struct.unpack_from('<H', native, 0x1cca8 + (31 - 2) * 2)[0]
    check(entry == 0x5df70, 'K90 parameter 31 dispatch changed')
    sheng = checked_bytes(SHENG / 'interfaces/compat/misound/libmisoundfx.so',
                          '5856ef78d8207d575ea7c59dc470f61a248ae3f150ebce910f58d8a5d53789bd')
    check(0xba48 + 4 * sheng[0x72d0 + 5] == 0xbb0c, 'unexpected sheng SET_PARAM handler')
    check(word(sheng, 0xbb38) == 0x51000508 and word(sheng, 0xbb40) == 0x540015e8,
          'unexpected sheng key range check')
    maximum = 1 + ((word(sheng, 0xbb3c) >> 10) & 0xfff)
    check(maximum == 27 and word(sheng, 0xbe00) == 0x2a1f03e0, 'unexpected sheng fallback')
    policy = json.loads(inputs['audio_effects_config.json'])
    return {'selector_call_sites': selector_calls(report / 'MiSound.apk'),
            'effect_uuids': uuids, 'super_effect_type_cases': cases,
            'policy_flags': policy['scenario_volume_flag'],
            'donor_app_profiles': {k: v['dolby_profile'] for k, v in policy['app_profiles'].items()},
            'myron_native_case_31': hex(entry), 'sheng_set_param_max_dispatch_key': maximum,
            'sheng_key_31': 'zero return without dispatch on valid legacy SET_PARAM packet'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.report), indent=2))
