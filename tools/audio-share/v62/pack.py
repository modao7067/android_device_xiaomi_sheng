#!/usr/bin/env python3
"""Export the reviewed sheng integration from immutable device-tree objects."""
import argparse
import hashlib
import io
import subprocess
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = 'd04479ab57a82ca336095a68cb58524cca525cbc'
TARGET = '2470328dce1b433aca37566d0ff5c92681202da5'
# Only production integration, plus the generator needed to obtain Bose data.
PATHS = '''Android.mk BoardConfig.mk custom_sheng.mk device.mk
configs/audio/bluetooth_qti_audio_policy_configuration.xml configs/audio/harman
configs/audio/sku_kalama/audio_effects.xml configs/audio/sku_kalama/audio_policy_configuration.xml
dolby/ShengDolby/AndroidManifest.xml dolby/ShengDolby/privapp-permissions-org.lineageos.sheng.dolby.xml
dolby/ShengDolby/res dolby/ShengDolby/src
interfaces/compat/bose/headphones/Android.bp interfaces/compat/bose/headphones/export_programs.py
interfaces/compat/bose/headphones/make_fixture.py interfaces/compat/bose/headphones/test_program_data.py
interfaces/compat/bose/headphones/test_migration.py interfaces/compat/bose/headphones/import_programs.c interfaces/compat/bose/headphones/sheng-bose-import.rc
interfaces/compat/dolby/Android.bp interfaces/compat/dolby/v33
interfaces/compat/histen/headphones/bridge/effect.c
interfaces/compat/oppospatial/Android.bp interfaces/compat/oppospatial/aeli/aeli.h
interfaces/compat/oppospatial/aeli/dry.cpp interfaces/compat/oppospatial/aeli/dry.h
interfaces/compat/oppospatial/aeli/effect.c interfaces/compat/oppospatial/pcm_stream.c
interfaces/compat/oppospatial/pcm_stream.h interfaces/compat/oppospatial/headphones/Android.bp
interfaces/compat/oppospatial/headphones/headphones.c interfaces/compat/oppospatial/headphones/headphones.h
interfaces/compat/oppospatial/headphones/inputs.sha256
interfaces/compat/viper/Android.bp interfaces/compat/viper/cure-product.mk
interfaces/compat/viper/headphones/effect.cpp interfaces/compat/viper/headphones/endpoint.h
interfaces/compat/viper/headphones/exports.map interfaces/compat/viper/headphones/product_checks.h
properties/system_ext.prop sepolicy/system_ext/private/property_contexts sepolicy/vendor/file_contexts
tools/postprocess_vendor.py'''.split()
LOCAL_INPUTS = ['interfaces/compat/bose/headphones/programs.sql',
                'interfaces/compat/oppospatial/headphones/assets/HP_MUSIC_BLUETOOTH.bin']


def git(*args):
    return subprocess.check_output(['git', '-C', ROOT, *args])


def checksums(entries):
    return ''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n'
                   for name, data in sorted(entries.items())).encode()


def build():
    flags = ['--no-ext-diff', '--no-textconv', '--no-renames', '--no-color']
    names = git('diff', *flags, '--name-only', BASE, TARGET, '--', *PATHS).decode().splitlines()
    entries = {n: (HERE / n).read_bytes() for n in ['README.zh-CN.md', 'installed.sha256', 'release.json']}
    entries['audio.patch'] = git('diff', *flags, '--binary', '--full-index', '--src-prefix=a/',
                                 '--dst-prefix=b/', BASE, TARGET, '--', *names)
    entries['source.sha256'] = checksums({p: git('show', f'{TARGET}:{p}') for p in names + LOCAL_INPUTS})
    entries['SHA256SUMS'] = checksums(entries)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, data in sorted(entries.items()):
            member = zipfile.ZipInfo(name, (2026, 12, 7, 0, 0, 0))
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            archive.writestr(member, data, zipfile.ZIP_DEFLATED, compresslevel=9)
    return buffer.getvalue()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('new_zip', type=Path)
    args = parser.parse_args()
    payload = build()
    with args.new_zip.open('xb') as output:
        output.write(payload)
