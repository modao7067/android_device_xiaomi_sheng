#!/usr/bin/env python3
"""Stage and verify the selected inputs from a mounted ODM root or the probe report."""
import argparse
import hashlib
import tempfile
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
source = parser.add_mutually_exclusive_group(required=True)
source.add_argument("--odm", type=Path)
source.add_argument("--input", type=Path)
parser.add_argument("--profile", choices=("spatializer", "oreality", "speaker"), default="spatializer")
parser.add_argument("destination", type=Path)
args = parser.parse_args()
dest = args.destination.resolve()
if dest.exists():
    parser.error("destination must be new")
with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
    stage = Path(tmp) / "verified"
    for line in Path(__file__).with_name("inputs.tsv").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        digest, size, odm_path, input_path, profile = line.split()
        if profile not in ("shared", args.profile):
            continue
        path = args.odm / odm_path if args.odm else args.input / input_path
        data = path.read_bytes()
        if len(data) != int(size) or hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit(f"identity mismatch: {path}")
        target = stage / input_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    stage.rename(dest)
