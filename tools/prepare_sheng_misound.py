#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate sheng's two private audio prebuilts from OS3.0.303.0.WNXCNXM.

Inputs are vendor/lib64/soundfx/libmisoundfx.so and lib64/libstagefright_foundation.so
from the product's com.android.vndk.v33.apex payload. Only dynamic linkage changes.
"""
import argparse
import hashlib
from pathlib import Path

from sheng_elf_compat import Elf

FOUNDATION_SHA = '8678b917705d7947e4eb581260771ba5fb5c311c7777af677e247b85ba59ed0e'
EFFECT_SHA = 'f4e9cb4e3ed9d89bc5c11caadc04cb2b455aeabc7082de00f488fff29624bb00'
PRIVATE_LIBRARY = 'libsheng_misound_v33.so'


def load(path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f'Unexpected sheng OS3 input: {path}')
    return Elf(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('effect', type=Path)
    parser.add_argument('foundation', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    effect = load(args.effect, EFFECT_SHA)
    foundation = load(args.foundation, FOUNDATION_SHA)
    exports = {name: name.replace('7android', '7shgmi33')
               for _, defined, name in foundation.symbols if defined and '7android' in name}
    # The effect owns its event handler. Its queues, messages and buffers must
    # all use the same vendor ABI even when the audio HAL loaded platform media first.
    imports = [name for _, defined, name in effect.symbols if not defined and name in exports]
    if len(imports) != 13:
        raise ValueError(f'Unexpected VNDK dependency set: {imports}')
    args.out.mkdir(parents=True, exist_ok=True)
    for lib, filename in ((foundation, PRIVATE_LIBRARY), (effect, 'libmisoundfx.so')):
        offset, size = lib.sections['.text'][4:6]
        code = lib.data[offset:offset + size]
        lib.isolate(exports, PRIVATE_LIBRARY)
        if lib.data[offset:offset + size] != code:
            raise ValueError(f'Executable section changed: {filename}')
        lib.write(args.out / filename)


if __name__ == '__main__':
    main()
