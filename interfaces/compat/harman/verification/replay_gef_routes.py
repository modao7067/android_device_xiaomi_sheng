#!/usr/bin/env python3
"""Execute the two stock MiSound GEF admission predicates. No DSP or Android calls."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


LIB = Path(__file__).resolve().parents[2] / 'misound/libmisoundfx.so'
SHA = '5856ef78d8207d575ea7c59dc470f61a248ae3f150ebce910f58d8a5d53789bd'
# Function bodies from the executable PT_LOAD whose file offset equals its VA.
PREDICATES = {
    'isSupportedDevice': (0x16c3c, 112, {2: 1, 0x80: 1, 0x04000000: 1, 0x82: 0, 0x10: 0}),
    'isSupportedStreamType': (0x179ac, 56, {1: 1, 8: 1, 16: 1, 0x40000: 1, 0: 0, 2: 0}),
}


def replay():
    if hashlib.sha256(LIB.read_bytes()).hexdigest() != SHA:
        raise ValueError('unexpected sheng MiSound GEF library')
    asm = ['.text', '.global _start', '_start:']
    cases = []
    for name, (_, _, inputs) in PREDICATES.items():
        for argument, expected in inputs.items():
            cases.append((name, argument, expected))
            # Leaf methods only inspect w1. Write the actual result to stdout.
            asm.extend(['mov x0, xzr', f'ldr w1, ={argument}', f'bl {name}',
                        'str w0, [sp, #-16]!', 'mov x0, #1', 'mov x1, sp',
                        'mov x2, #1', 'mov x8, #64', 'svc #0', 'add sp, sp, #16'])
    asm.extend(['mov x0, #0', 'mov x8, #93', 'svc #0', '.ltorg'])
    for name, (offset, size, _) in PREDICATES.items():
        asm.extend([name + ':', f'.incbin "{LIB}", {offset}, {size}'])
    with tempfile.TemporaryDirectory() as temp:
        (Path(temp) / 'route.S').write_text('\n'.join(asm) + '\n')
        subprocess.run(['aarch64-linux-gnu-as', 'route.S', '-o', 'route.o'], cwd=temp, check=True)
        subprocess.run(['aarch64-linux-gnu-ld', 'route.o', '-o', 'route'], cwd=temp, check=True)
        results = subprocess.check_output(['qemu-aarch64', './route'], cwd=temp)
    if results != bytes(case[2] for case in cases):
        raise ValueError(f'unexpected GEF route decisions: {results.hex()}')
    return {'library_sha256': SHA, 'scope': 'GEF route admission only', 'results': [
        {'method': name, 'argument': hex(arg), 'returned': value}
        for (name, arg, _), value in zip(cases, results)]}


if __name__ == '__main__':
    print(json.dumps(replay(), indent=2))
