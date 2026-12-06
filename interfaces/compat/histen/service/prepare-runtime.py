#!/usr/bin/env python3
"""Recreate the private image inputs and renderer before the product build."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

here = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
inputs = parser.add_mutually_exclusive_group(required=True)
inputs.add_argument('--images', type=Path, help='parent of extracted systemimg and sys_prod')
inputs.add_argument('--bundle', type=Path, help='directory containing the verified stock layout')
parser.add_argument('--payload', type=Path, help='captured 96-byte SCENE_MUSIC parameter for --images')
parser.add_argument('--output', type=Path, default=here / 'runtime')
args = parser.parse_args()
if bool(args.images) != bool(args.payload):
    parser.error('--images and --payload must be supplied together')
manifest = (here.parent / 'stock.sha256').read_text().splitlines()
expected = {p: h for h, p in (line.split() for line in manifest)}
image_paths = dict(line.split() for line in (here / 'image-paths.txt').read_text().splitlines())
if image_paths.keys() != expected.keys() - {'payload.bin'}:
    raise ValueError('image path list differs from stock.sha256')
output = args.output.resolve()
with tempfile.TemporaryDirectory(dir=output.parent, prefix='.sheng-histen-') as temp:
    stage = Path(temp) / 'runtime'
    for path, digest in expected.items():
        if args.bundle:
            source = args.bundle / path
        elif path == 'payload.bin':
            source = args.payload
        else:
            source = args.images / image_paths[path]
        dest = stage / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
        if hashlib.sha256(dest.read_bytes()).hexdigest() != digest:
            raise ValueError(f'unexpected bytes from {source}')
    subprocess.run(['sh', here.parent / 'build.sh', './ld-musl-aarch64.so.1', '--render-only'], cwd=stage, check=True)
    # Remove GCC temporary object names from the adapter's local symbol table.
    subprocess.run(['aarch64-linux-gnu-strip', '--strip-all', 'render'], cwd=stage, check=True)
    for path in ('render', 'ld-musl-aarch64.so.1'):
        (stage / path).chmod(0o755)
    if output.exists():
        for path in [*expected, 'render']:
            if (output / path).read_bytes() != (stage / path).read_bytes():
                raise ValueError(f'{output / path} differs; use a new --output directory')
    else:
        os.rename(stage, output)
print(f'{output}: verified {len(expected)} stock inputs and built render')
