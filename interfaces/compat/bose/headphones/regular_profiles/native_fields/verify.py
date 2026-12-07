#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay only parameter 107 and ordinary profiles 0/2 in a private arm64 guest."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import struct
import subprocess
import tempfile
import time

SRC = Path(__file__).resolve().parent
PLATFORM = next(p for p in SRC.parents if (p / 'bionic/libc/include').is_dir())
PORTS = ('internal_speaker', 'hdmi', 'miracast', 'headphone', 'bluetooth', 'usb', 'other')
ENDPOINTS = ('speaker', 'other', 'other', 'headphone', 'headphone', 'headphone', 'other')
STOCK = {
    'libdlbdsservice.so': 'ed5c4bd93b0fd3e97f8076c6d07ae2e7ca4ea15156b06d5d3e9788a6ebd57324',
    'libdapparamstorage.so': '800a3148475fc795c8f6675f422967cfc51c7f75ef5123261639b814d84ff660',
    'libhwdap.so': '2c8d8451a76fdcb53845b5368a7d46f5d699530d44aa499edfe64ceb76f11fe7',
    'vendor.dolby.hardware.dms@2.0-impl.so': '27a8d408ad7a1e24bdd89ca15ff5a5f03d986ad10725d4f1fabe1b186f1216d3',
    'vendor.dolby.hardware.dms@2.0.so': '983265f7e6fc9004b87a62a4f38b64f3e77b54acc3e24c3609e73df33d8d40aa',
}
SEED_HASH = 'a9a5fabfc42062d1ac524b9ab43af347cefd4fa54656d803bc3d2a6e7b2a8a9f'


def equal(actual, expected):
    if actual != expected:
        raise ValueError(f'expected {expected!r}, observed {actual!r}')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def static_map(path):
    data = path.read_bytes()

    def name(table, index):
        offset, = struct.unpack_from('<Q', data, table + 8 * index)
        return data[offset:data.index(0, offset)].decode()

    equal(tuple(name(0x6de10, i) for i in range(7)), PORTS)
    # ParameterAdapter ctor 0x62068 assembles slots 100..116 on the stack.
    # Each offset below addresses its internal Parameter (strategy object +16).
    # For 104 the field is loaded separately from the dynamic preset count.
    offsets = [None, 0x205c8, 0x205c8, 0x20628, 0x20520, 0x20758, 0x20738,
               0x20548, 0x20778, 0x207a8, 0x20768, 0x20648, 0x205d8, 0x205b8,
               0x206a8, 0x206d8, 0x207e8]
    slots = {i: struct.unpack_from('<i', data, offset)[0] if offset else None
             for i, offset in enumerate(offsets, 100)}
    equal(list(slots.values()), [None, 91, 91, 99, 42, 27, 30, 39, 25, 26, 29, 12, 77, 32, 70, 69, 97])
    equal(struct.unpack_from('<4i', data, 0x20540), (0, 16, 39, 1))
    fields = {i: name(0x6d0c0, i) for i in (39, 96, 97)}
    equal(list(fields.values()), ['ieq_amount', 'volmax_boost', 'volume_leveler_amount'])
    return dict(model_names=fields, adapter_primary_fields=slots, port_names=PORTS)


def dump(path):
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as conn:
        return '\n'.join(conn.iterdump())


def prepare(guest, archive, stock):
    for part in ('usr', 'lib', 'lib64', 'odm'):
        shutil.copytree(archive / 'guest' / part, guest / part, symlinks=True)
    shutil.copytree(archive / 'guest/vendor/etc/dolby', guest / 'vendor/etc/dolby')
    for part in ('dev', 'proc', 'data/vendor/dolby'):
        (guest / part).mkdir(parents=True)
    shutil.copy2(archive / 'guest/linker64', guest / 'linker64')
    shutil.copy2(stock / 'vendor.dolby.hardware.dms@2.0-service', guest / 'dms-hal')
    (guest / 'dms-hal').chmod(0o755)
    for lib in STOCK:
        shutil.copyfile(stock / lib, guest / 'lib' / lib)
    foundation = PLATFORM / 'prebuilts/vndk/v33/arm64/arch-arm64-armv8-a/shared/vndk-core/libstagefright_foundation.so'
    shutil.copyfile(foundation, guest / 'lib' / foundation.name)
    checks = {'lib/' + lib: digest for lib, digest in STOCK.items()}
    checks.update({
        'dms-hal': 'd4842e4167e9af6e0a257c1620e534e0d025cb18715971adce9ac98b10e3bd66',
        'lib/loopback.so': '0f8b02667a10d234bc5c0f9ca9a7923acaa79434bdc10b279ba6a8e382fb9912',
        'lib/libstagefright_foundation.so': 'c4aaaa55779085a39cf5d569e836bf3bc312e619098accb05026019185f68d7a',
        'odm/etc/dolby/dax-default.xml': 'd799ae1bf1020ad9c710b30e6af36e401c4abffae7b46df5b04bae88f3392a43',
        'vendor/etc/dolby/dax-default.xml': '7c1c8e15a20214761f21f6c339ab3c9990566443de3864cf341ca1ace8d9543f',
    })
    for file, digest in checks.items():
        equal(sha(guest / file), digest)
    return checks


def read_model(guest, runner, db):
    clang = PLATFORM / 'prebuilts/clang/host/linux-x86/clang-r596125'
    libc = PLATFORM / 'bionic/libc'
    subprocess.run([clang / 'bin/clang++', '-target', 'aarch64-linux-android35', f'--sysroot={PLATFORM}/bionic', '-nostdlib', '-nostdinc++',
                    '-isystem', clang / 'include/c++/v1', '-isystem', libc / 'include',
                    '-isystem', libc / 'kernel/uapi/asm-arm64', '-isystem', libc / 'kernel/uapi',
                    '-isystem', libc / 'kernel/android/uapi', '-std=c++17', '-fno-exceptions', '-fno-rtti',
                    '-fPIE', '-pie', '-fno-stack-protector', '-fuse-ld=lld', '-Wl,--allow-shlib-undefined',
                    SRC / 'read_model.cpp', '-L', guest / 'lib', '-ldlbdsservice', '-lc++', '-lc',
                    '-o', guest / 'model'], check=True)
    lines = subprocess.check_output(runner + ['/linker64', '/model'], text=True).splitlines()
    equal(len(lines), 3)
    result = []
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as conn:
        for port, line in zip((0, 1, 3), lines):
            p, row, ieq, boost = map(int, line.split())
            equal(p, port)
            expected = conn.execute('SELECT _id, ieq_amount, volmax_boost FROM profile_endpoints '
                                    "WHERE profile_id='2' AND custom_name='custom' AND endpoint=?",
                                    (ENDPOINTS[p],)).fetchall()
            equal(expected, [(row, str(ieq), str(boost))])
            result.append(dict(port=p, endpoint=ENDPOINTS[p], row=row, ieq_amount=ieq, volmax_boost=boost))
    return result


def trial(proc, db, model):
    def rpc(command):
        proc.stdin.write(command + '\n')
        proc.stdin.flush()
        return proc.stdout.readline().strip()

    def matrix(profile):
        result = []
        for port in range(7):
            key = (2 << 24) | (107 << 16) | (profile << 12) | (port << 8) | 5
            status, payload = rpc(f'101 {key} 128').split()
            equal(status, '0')
            result.append(struct.unpack_from('<i', bytes.fromhex(payload))[0])
        return result

    def wait_for(read, expected):
        end = time.monotonic() + 3
        while (observed := read()) != expected:
            if time.monotonic() >= end:
                equal(observed, expected)
            time.sleep(0.03)
        return observed

    def profile(target):
        equal(rpc(f'11 {target}'), '1')
        wait_for(lambda: rpc('10 0'), str(target))

    equal(rpc('10 0'), '0')
    base = matrix(2)
    rows = {entry['endpoint']: entry for entry in model}
    equal(base, [rows[group]['ieq_amount'] for group in ENDPOINTS])
    control = matrix(0)
    profile(2)
    results = []
    for port, target in [(4, 7), (3, 9), (5, base[5]), (0, 7), (0, base[0]), (1, 7), (1, base[1])]:
        payload = struct.pack('<6i', 2 << 24, 0, 2, port, 107, target)
        equal(rpc(f'102 5 24 {payload.hex()}'), '0')
        expected = [target if group == ENDPOINTS[port] else original for group, original in zip(ENDPOINTS, base)]
        observed = wait_for(lambda: matrix(2), expected)
        equal(matrix(0), control)
        equal(rpc('10 0'), '2')
        with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as conn:
            stored = conn.execute('SELECT ieq_amount FROM profile_endpoints WHERE _id=?',
                                  (rows[ENDPOINTS[port]]['row'],)).fetchone()[0]
        results.append(dict(write_port=port, write_value=target, music_readback=observed,
                            dynamic_readback=control, sqlite_ieq_at_readback=int(stored)))
    equal(matrix(2), base)
    profile(0)
    equal(matrix(2), base)
    equal(matrix(0), control)
    return results


def replay(diag):
    archive = diag / 'usb3-kbuild.hVvpC4HQ/bose-headphone/integration.oFt8MT6k'
    seed = archive / 'stock.db'
    equal(sha(seed), SEED_HASH)
    with tempfile.TemporaryDirectory(dir=SRC, prefix='.guest-') as tmp:
        guest = Path(tmp)
        inputs = prepare(guest, archive, diag / 'sheng-os3-dms.lGQQnsjy')
        static = static_map(guest / 'lib/libdlbdsservice.so')
        db = guest / 'data/vendor/dolby/dax_sqlite3.db'
        shutil.copyfile(seed, db)
        runner = ['timeout', '35', 'chroot', guest, '/usr/bin/qemu-aarch64', '-E', 'LD_LIBRARY_PATH=/lib']
        try:
            model = read_model(guest, runner, db)
            equal(sha(db), SEED_HASH)
            command = runner + ['-E', 'LD_PRELOAD=/lib/loopback.so', '/linker64', '/dms-hal']
            loaded = subprocess.check_output(command[:-1] + ['--list', command[-1]], text=True)
            for lib in [*STOCK, 'libstagefright_foundation.so', 'loopback.so']:
                if f' => /lib/{lib} (' not in loaded:
                    raise ValueError(f'missing from guest loader list: {lib}\n{loaded}')
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
                try:
                    stages = trial(proc, db, model)
                finally:
                    proc.stdin.close()
                equal(proc.wait(), 0)
            equal(dump(db), dump(seed))
            logical_hash = hashlib.sha256(dump(db).encode()).hexdigest()
            after_api = sha(db)
        finally:
            # No guest process is running. Restore the private image even on a failed check.
            for suffix in ('-journal', '-shm', '-wal'):
                Path(str(db) + suffix).unlink(missing_ok=True)
            shutil.copyfile(seed, db)
            equal(sha(db), SEED_HASH)
            equal(sha(seed), SEED_HASH)
        return dict(inputs=inputs, static=static, music_model=model, stages=stages,
                    active_profile=[0, 2, 0], restored_sql_dump_sha256=logical_hash,
                    after_api_db_sha256=after_api, restored_private_db_sha256=sha(db), archive_sha256=sha(seed))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('diagnostics', type=Path)
    print(json.dumps(replay(parser.parse_args().diagnostics.resolve()), indent=2))
