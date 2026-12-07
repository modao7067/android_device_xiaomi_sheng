#!/usr/bin/env python3
"""Replay Bluetooth tuning and three endpoint scalars on the archived sheng product DMS guest."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import struct
import subprocess
import tempfile
import time

ARCHIVE = 'usb3-kbuild.hVvpC4HQ/bose-headphone/integration.oFt8MT6k'
DB = 'data/vendor/dolby/dax_sqlite3.db'
PARAMETERS = (104, 105, 108)  # IEQ mode, dialog enable, dialog amount
PINS = {
    DB: '1d6112c0423a11f7802061a32321da6ee31a5e777b2ea31c16fd749d6b47d57b',
    'lib/libdlbdsservice.so': '8ebcb388211456a1650a2b1574fa75b8dbce1bbbd2d54e7a917238d936775441',
    'lib/libhwdap.so': '6574b00b37c369a52323902b2a7cee8d433240cfa026d0930f90e08d8d49fd87',
    'lib/libdapparamstorage.so': '800a3148475fc795c8f6675f422967cfc51c7f75ef5123261639b814d84ff660',
    'lib/vendor.dolby.hardware.dms@2.0-impl.so': '27a8d408ad7a1e24bdd89ca15ff5a5f03d986ad10725d4f1fabe1b186f1216d3',
    'lib/vendor.dolby.hardware.dms@2.0.so': '983265f7e6fc9004b87a62a4f38b64f3e77b54acc3e24c3609e73df33d8d40aa',
    'dms-hal': 'd4842e4167e9af6e0a257c1620e534e0d025cb18715971adce9ac98b10e3bd66',
    'lib/loopback.so': '0f8b02667a10d234bc5c0f9ca9a7923acaa79434bdc10b279ba6a8e382fb9912',
}


# OS3.0.303.0.WNXCNXM sheng vendor libraries, with the 64-bit foundation
# from the matching system_ext com.android.vndk.v33.apex, not system/lib64.
STOCK_DOLBY = {
    'libdlbdsservice.so': 'ed5c4bd93b0fd3e97f8076c6d07ae2e7ca4ea15156b06d5d3e9788a6ebd57324',
    'libhwdap.so': '2c8d8451a76fdcb53845b5368a7d46f5d699530d44aa499edfe64ceb76f11fe7',
}
STOCK_FOUNDATION = '8678b917705d7947e4eb581260771ba5fb5c311c7777af677e247b85ba59ed0e'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def replay(process, profile):
    def rpc(command):
        process.stdin.write(command + '\n')
        process.stdin.flush()
        line = process.stdout.readline()
        require(line.endswith('\n'), f'no reply to {command}')
        return line.rstrip('\n')

    def scalars(port):
        result = []
        for param in PARAMETERS:
            key = (2 << 24) | (param << 16) | ((profile << 4 | port) << 8) | 5
            rc, payload = rpc(f'101 {key} 128').split()
            require(rc == '0', f'port {port}, parameter {param}: {rc}')
            result.append(struct.unpack_from('<i', bytes.fromhex(payload))[0])
        return result

    def snapshot():
        require(rpc('10 0') == str(profile), 'unexpected active profile')  # read only
        return [(rpc(f'4 {p}').strip(), scalars(p)) for p in range(7)]

    def wait_for(predicate):
        deadline = time.monotonic() + 3
        while True:
            state = snapshot()
            if predicate(state):
                return state
            require(time.monotonic() < deadline, f'readback mismatch: {state}')
            time.sleep(0.03)

    def write_scalars(values):
        for param, value in zip(PARAMETERS, values):
            payload = struct.pack('<6i', 2 << 24, 0, profile, 4, param, value)
            require(rpc(f'102 5 {len(payload)} {payload.hex()}') == '0', 'scalar rejected')

    def wait_profile(expected):
        deadline = time.monotonic() + 3
        while rpc('10 0') != str(expected):
            require(time.monotonic() < deadline, 'ordinary profile readback failed')
            time.sleep(0.03)

    wait_profile(0)
    if profile == 3:
        require(rpc('11 3') == '1', 'Custom selection rejected')
        wait_profile(3)
    baseline = snapshot()
    original_name, original_values = baseline[4]
    require(original_name == 'default_bluetooth', baseline)
    require('super_loudness' in rpc('1 4').split(), 'missing Bluetooth tuning')
    tuned = list(baseline)
    tuned[4] = ('super_loudness', original_values)
    require(rpc('14 4 super_loudness') == '1', 'tuning rejected')
    wait_for(lambda state: state == tuned)
    target = [3, 1, 4]  # K90 Loudness headphone fields in raw DMS units
    write_scalars(target)
    partial = wait_for(lambda state: state[4][1] == target)
    expected = list(tuned)
    for port in (3, 4, 5):
        expected[port] = (tuned[port][0], target)
    require(partial == expected and partial != tuned, f'headphone endpoint scope: {partial}')
    write_scalars(original_values)
    wait_for(lambda state: state == tuned)
    require(rpc(f'14 4 {original_name}') == '1', 'restore rejected')
    restored = wait_for(lambda state: state == baseline)
    if profile == 3:
        require(rpc('11 0') == '1', 'initial profile restore rejected')
        wait_profile(0)
    return dict(active_profile=profile, parameters=PARAMETERS, baseline=baseline,
                tuning_only=tuned, with_endpoint_scalars=partial, restored=restored)


def database_rows(path):
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
        return list(db.iterdump())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('diagnostics', type=Path)
    parser.add_argument('--profile', type=int, choices=(0, 3), required=True)
    parser.add_argument('--stock-runtime', type=Path, nargs=2, metavar=('DOLBY_DIR', 'VNDK_FOUNDATION'),
                        help='use the unmodified sheng OS3 DMS and AudioEffect with their factory VNDK runtime')
    args = parser.parse_args()
    archive = args.diagnostics / ARCHIVE
    with tempfile.TemporaryDirectory() as temp:
        guest = Path(temp) / 'guest'
        guest.mkdir()
        for name in ('lib', 'lib64', 'odm', 'usr'):
            shutil.copytree(archive / 'guest' / name, guest / name, symlinks=True)
        shutil.copytree(archive / 'guest/vendor/etc', guest / 'vendor/etc', symlinks=True)
        for name in ('tmp', 'dev', 'proc', 'data/vendor/dolby'):
            (guest / name).mkdir(parents=True)
        for name in ('linker64', 'dms-hal'):
            shutil.copy2(archive / 'guest' / name, guest / name)
        shutil.copy2(archive / 'pre-launch.e72N0omO.db', guest / DB)
        for name, expected in PINS.items():
            require(hashlib.sha256((guest / name).read_bytes()).hexdigest() == expected, name)
        if args.stock_runtime:
            dolby, foundation = args.stock_runtime
            inputs = [(dolby / name, name, digest) for name, digest in STOCK_DOLBY.items()]
            inputs.append((foundation, 'libstagefright_foundation.so', STOCK_FOUNDATION))
            for source, name, expected in inputs:
                require(hashlib.sha256(source.read_bytes()).hexdigest() == expected, f'wrong OS3 library: {name}')
                shutil.copyfile(source, guest / 'lib' / name)
        command = ['timeout', '30', 'chroot', guest, '/usr/bin/qemu-aarch64', '-E',
                   'LD_LIBRARY_PATH=/lib', '-E', 'LD_PRELOAD=/lib/loopback.so', '/linker64', '/dms-hal']
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
            try:
                result = replay(process, args.profile)
                # The original controller persists profile changes on a worker.
                original_rows = database_rows(archive / 'pre-launch.e72N0omO.db')
                deadline = time.monotonic() + 5
                while database_rows(guest / DB) != original_rows:
                    require(time.monotonic() < deadline, 'database restore timed out')
                    time.sleep(0.05)
            finally:
                process.stdin.close()
            require(process.wait() == 0, 'guest exit')
        require(database_rows(guest / DB) == original_rows, 'database changed after exit')
        result['runtime'] = 'sheng-os3-vndk33' if args.stock_runtime else 'sheng-product'
        result['database_dump_restored'] = True
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
