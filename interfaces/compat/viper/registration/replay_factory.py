#!/usr/bin/env python3
"""Exercise sheng's Android effects factory with the two ViPER product libraries."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from merge_registry import merge


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('commands', type=Path, help='validated speaker build directory')
    cli.add_argument('runtime', type=Path, help='staged system/bin/linker64 and system/lib64')
    cli.add_argument('product', type=Path, help='target/product/sheng of the factory build')
    cli.add_argument('registry', type=Path, help='complete base or merged XML')
    cli.add_argument('cure', type=Path, help='validated headphone module ELF')
    args = cli.parse_args()
    registry = merge(args.registry.read_bytes())
    if merge(registry) != registry:
        raise RuntimeError('non-idempotent registry')

    with tempfile.TemporaryDirectory(prefix='sheng-cure-factory-', dir='/tmp') as tmp:
        guest = Path(tmp)
        def install(src, dst):
            target = guest / dst.lstrip('/')
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copy2(src, target)

        cmd = json.loads((args.commands / 'platform-command.json').read_text())
        cmd[next(i for i, arg in enumerate(cmd) if arg.endswith('/platform-replay.cpp'))] = str(
            Path(__file__).with_name('factory_probe.cpp').resolve())
        cmd.insert(1, '-Iframeworks/av/media/libeffects/factory/include')
        cmd[cmd.index('-o') + 1] = str(guest / 'probe')
        subprocess.run(cmd, check=True)
        install(args.runtime / 'system/bin/linker64', 'system/bin/linker64')
        for lib in ('libc', 'libc++', 'libdl', 'liblog', 'libm'):
            path = f'system/lib64/{lib}.so'
            install(args.runtime / path, path)
        install(args.product / 'system/lib64/bootstrap/libdl_android.so', 'system/lib64/libdl_android.so')
        for lib in ('libeffects', 'libeffectsconfig', 'libbase', 'libcutils', 'libmedia_helper',
                    'libtinyxml2', 'libutils'):
            path = f'vendor/lib64/{lib}.so'
            install(args.product / path, path)
        install(args.product / 'system/lib64/libvndksupport.so', 'system/lib64/libvndksupport.so')
        fx = 'odm/lib64/soundfx/'
        install(args.commands / fx / 'libsheng_viper_re.so', fx + 'libsheng_viper_re.so')
        for path in ('vendor/etc/audio_effects.xml', 'vendor/etc/audio/sku_kalama/audio_effects.xml'):
            target = guest / path
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(registry)
            schema = 'hardware/interfaces/audio/effect/7.0/xml/audio_effects_conf.xsd'
            subprocess.run(['xmllint', '--noout', '--schema', schema, target], check=True)

        qemu = shutil.which('qemu-aarch64')
        if not qemu:
            raise RuntimeError('qemu-aarch64 required')
        install(qemu, 'qemu')
        deps = subprocess.run(['ldd', qemu], text=True, capture_output=True)
        if deps.returncode and 'not a dynamic executable' not in deps.stdout + deps.stderr:
            raise RuntimeError(deps.stdout + deps.stderr)
        for lib in re.findall(r'(/[^ \t()\n]+)', deps.stdout):
            install(lib, lib)
        # With -L alone the host QEMU may resolve Android faccessat against the host root.
        # Switch root and drop uid before executing the guest linker. No /dev or /proc mount.
        guest.chmod(0o755)
        run = ['chroot', '--userspec=65534:65534', guest, '/qemu', '-E',
               'LD_LIBRARY_PATH=/vendor/lib64:/system/lib64', '/system/bin/linker64', '/probe']
        print('Registered UUID with Cure ELF absent:', flush=True)
        subprocess.run([*run, 'speaker-only'], check=True)
        install(args.cure, fx + 'libsheng_viper_cure.so')
        print('Registered UUID with Cure ELF installed:', flush=True)
        subprocess.run(run, check=True)
        for path in ('vendor/etc/audio_effects.xml', fx + 'libsheng_viper_cure.so',
                     fx + 'libsheng_viper_re.so', 'vendor/lib64/libeffects.so'):
            print(hashlib.sha256((guest / path).read_bytes()).hexdigest(), path)


if __name__ == '__main__':
    main()
