#!/usr/bin/env python3
"""Prepare the vendor audio clients with a private OS3 VNDK 33 foundation for validation."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / 'tools'))
from sheng_elf_compat import Elf

VNDK = '8678b917705d7947e4eb581260771ba5fb5c311c7777af677e247b85ba59ed0e'
CLIENTS = {
    'libdlbdsservice.so': '8ebcb388211456a1650a2b1574fa75b8dbce1bbbd2d54e7a917238d936775441',
    'libhwdap.so': '6574b00b37c369a52323902b2a7cee8d433240cfa026d0930f90e08d8d49fd87',
    'libdlbpreg.so': 'cb8daa179c62583db86cfcab4564691b232c781a9d6de7a9b0f1ae6df5e9d418',
    'libdlbvol.so': '2bf25ae56fc5d92948d28b5ae5105adc6bae1f142ddaac4927ca4da3f8c80a15',
}
ORIGINAL = 'libstagefright_foundation.so'
VIDEO = 'libshgdolby_foundation.so'
AUDIO = 'libsheng_audio_vndk33.so'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def isolate(source, expected, rename, old_name, target):
    elf = Elf(source)
    pristine = bytes(elf.data)
    if sha(pristine) != expected:
        raise ValueError(f'Unexpected source: {source}')
    dynamic = elf.sections['.dynamic']
    names = [elf.string(index) for tag, index in struct.iter_unpack(
        '<QQ', pristine[dynamic[4]:dynamic[4] + dynamic[5]]) if tag in (1, 14)]
    if names.count(old_name) != 1 or AUDIO in names:
        raise ValueError(f'Unexpected dependencies or SONAME: {source}')
    elf.isolate(rename, AUDIO, source_soname=old_name)
    # Preserve all machine code, relocations, headers and non-linkage data, including
    # the existing sheng DAP matrix handling. Only symbol lookup metadata may differ.
    spans = sorted(elf.sections[name][4:6] for name in ('.dynstr', '.gnu.hash'))
    cursor = 0
    for start, size in spans:
        if cursor > start or pristine[cursor:start] != elf.data[cursor:start]:
            raise ValueError(f'Change outside symbol metadata: {source}')
        cursor = start + size
    if pristine[cursor:] != elf.data[cursor:] or len(pristine) != len(elf.data):
        raise ValueError(f'ELF layout changed: {source}')
    elf.write(target)
    return {'parent_sha256': expected, 'sha256': sha(elf.data), 'symbols': len(rename)}


def prepare(foundation, staging):
    stock = Elf(foundation)
    aliases = {name: name.replace('7android', '7shgafx_') for _, index, name in stock.symbols
               if index and '7android' in name}
    records = {AUDIO: isolate(foundation, VNDK, aliases, ORIGINAL, staging / AUDIO)}
    exported = set(aliases.values())
    for name, expected in CLIENTS.items():
        source = HERE / name
        imports = {symbol: symbol.replace('7shgdap_', '7shgafx_') for _, index, symbol in Elf(source).symbols
                   if not index and '7shgdap_' in symbol}
        if not set(imports.values()).issubset(exported):
            raise ValueError(f'Missing VNDK export required by {name}')
        records[name] = isolate(source, expected, imports, VIDEO, staging / name)
    (staging / 'manifest.json').write_text(json.dumps(records, indent=2) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('foundation', type=Path, help='lib64/libstagefright_foundation.so from sheng OS3.0.303 VNDK v33')
    parser.add_argument('output', type=Path, help='new output directory')
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f'Output already exists: {args.output}')
    if sha(args.foundation.read_bytes()) != VNDK:
        parser.error('Expected the sheng OS3.0.303 ARM64 VNDK 33 foundation')
    with TemporaryDirectory(dir=args.output.parent) as temp:
        staging = Path(temp) / 'audio'
        staging.mkdir()
        prepare(args.foundation, staging)
        staging.rename(args.output)


if __name__ == '__main__':
    main()
