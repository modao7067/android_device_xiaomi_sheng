#!/usr/bin/env python3
"""Build the fixed speaker profile from explicitly declared, hash-checked inputs."""
import argparse
import hashlib
from pathlib import Path

SCALAR_HASH = '63a2cbddb3ae69154fdc23391dd12aefad9844ce0fd69b2f16cc75dd86bff983'
# Symbol, original filename, byte count consumed by the original wrapper's fread.
TABLES = (
    ('lph', 'lph_config.prm', 82280),
    ('tws', 'tws_config.prm', 24678),
    ('sur', 'sur_config.prm', 5120),
    ('teh', 'teh_config.prm', 19200),
    ('reb', 'reb_config.prm', 345408),
    ('hrtf', 'hvs_hrtf_config.prm', 921608),
    ('er', 'hvs_er_config.prm', 1474560),
    ('hvs_reb', 'hvs_reb_config.prm', 143360),
)


def verified(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f'{path}: SHA-256 mismatch')
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=('tables', 'core'))
    parser.add_argument('output', type=Path)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('inputs', nargs='+', type=Path)
    args = parser.parse_args()
    hashes = {name: digest for digest, name in
              (line.split() for line in args.manifest.read_text().splitlines())}
    inputs = {path.name: path for path in args.inputs}
    if args.kind == 'core':
        name = 'libhisten_z.so'
        if set(inputs) != {name}:
            parser.error('expected the original core')
        args.output.write_bytes(verified(inputs[name], hashes['lib/' + name]))
        return
    if set(inputs) != {'scene-music.scalar', *(name for _, name, _ in TABLES)}:
        parser.error('expected the captured scalar and all eight original PRMs')
    scalar = verified(inputs['scene-music.scalar'], SCALAR_HASH)
    arrays = [('scene', scalar)]
    for symbol, name, size in TABLES:
        data = verified(inputs[name], hashes['etc/audio/sws/' + name])
        if len(data) < size:
            raise ValueError(f'{name}: needs {size} bytes')
        arrays.append((symbol, data[:size]))
    # Standalone assembler: no undeclared .incbin dependencies outside sbox.
    with args.output.open('w', encoding='ascii', newline='\n') as asm:
        asm.write('.section .rodata\n')
        for symbol, data in arrays:
            asm.write(f'.balign 16\n.hidden {symbol}\n.global {symbol}\n{symbol}:\n')
            for start in range(0, len(data), 32):
                octets = ','.join(hex(x) for x in data[start:start + 32])
                asm.write(f'.byte {octets}\n')
        asm.write('.section .note.GNU-stack,"",%progbits\n')


if __name__ == '__main__':
    main()
