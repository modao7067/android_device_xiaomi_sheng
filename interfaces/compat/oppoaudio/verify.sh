#!/usr/bin/env bash
# bash verify.sh INPUT NEW_OUT_DIR; run inside WSL, on the sheng source host.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
input=$(realpath "${1:?INPUT report required}")
mkdir "${2:?new OUT_DIR required}"
export OUT_DIR=$(realpath "$2")
cd "$OUT_DIR"
exec > >(tee build-replay.log) 2>&1
set -x
ulimit -c 0
mkdir tmp
export TMPDIR="$PWD/tmp"
python3 -B "$src/extract.py" --input "$input" "$PWD/assets"
root="$input/qemu-root"
android=${ANDROID_BUILD_TOP:-/root/sheng-pixelos/android}
tools="$android/prebuilts/clang/host/linux-x86/clang-r584948b/bin"
crt=${SHENG_CRT:-$android/out-sheng-pixel-final-20261205-r2/soong/.intermediates/bionic/libc/crtbegin_dynamic/android_arm64_armv8-2a-dotprod_kryo/crtbegin_dynamic.o}
libc="$android/bionic/libc"
flags=(--target=aarch64-linux-android35 -std=c11 -O2 -Wall -Wextra -Werror -fPIC
       -isystem "$libc/include" -isystem "$libc/kernel/uapi/asm-arm64"
       -isystem "$libc/kernel/uapi" -isystem "$libc/kernel/android/uapi")
"$tools/clang" "${flags[@]}" -c "$src/spatializer.c" -o spatializer.o
"$tools/llvm-ar" rcs libsheng_oppo_spatializer_core.a spatializer.o
"$tools/clang" "${flags[@]}" -c "$src/replay.c" -o replay.o
"$tools/clang" --target=aarch64-linux-android35 -nostdlib -pie -fuse-ld=lld "$crt" replay.o \
    libsheng_oppo_spatializer_core.a -Lassets/libs/odm -L"$root/system/lib64" -loplus_audiox -lc -o replay
qemu-aarch64 -L "$root" -E "LD_LIBRARY_PATH=$PWD/assets/libs/odm:$root/system/lib64" \
    "$root/system/bin/linker64" "$PWD/replay"
python3 -B - "$input" <<'PY'
import hashlib, json, sys
from pathlib import Path
reference = Path(sys.argv[1]); known = json.loads((reference / 'pcm-results.json').read_text())
results = {}
for name in ('impulse', 'repeat', 'silence', 'default', 'hp-model', 'hp-repeat', 'hp-silence', 'hp-only'):
    path = Path(name + '.pcm'); pcm = path.read_bytes()
    digest = hashlib.sha256(pcm).hexdigest()
    results[name] = {'bytes': len(pcm), 'sha256': digest, 'equal': pcm == (reference/path).read_bytes()
                     and len(pcm) == 32*480*2*4 and digest == known[name]['sha256']}
Path('comparison.json').write_text(json.dumps(results, indent=2) + '\n')
if not all(row['equal'] for row in results.values()):
    sys.exit('PCM baseline mismatch')
print('Eight byte-identical PCM outputs')
PY
# Direct-reference differential for the other five input slots. Use the original
# probe with only its impulse slot changed; preserve and check the source edit.
for ch in 1 2 3 4 5; do
    python3 -B - "$input/probe.c" "$ch" <<'PYCH'
from pathlib import Path
import sys
s = Path(sys.argv[1]).read_text()
if s.count('input[0]=1<<24') != 1:
    sys.exit('unexpected reference probe impulse site')
Path('reference-' + sys.argv[2] + '.c').write_text(s.replace('input[0]=1<<24', 'input[' + sys.argv[2] + ']=1<<24'))
PYCH
    "$tools/clang" --target=aarch64-linux-android35 -nostdlib -fPIE -pie -fuse-ld=lld "$crt" \
        "reference-$ch.c" -Lassets/libs/odm -L"$root/system/lib64" -loplus_audiox -lc -o "reference-$ch"
    (cd assets && qemu-aarch64 -L "$root" -E "LD_LIBRARY_PATH=$PWD/libs/odm:$root/system/lib64" \
        "$root/system/bin/linker64" "$OUT_DIR/reference-$ch" impulse hm "$OUT_DIR/reference-$ch.pcm")
    qemu-aarch64 -L "$root" -E "LD_LIBRARY_PATH=$PWD/assets/libs/odm:$root/system/lib64" \
        "$root/system/bin/linker64" "$PWD/replay" "$ch"
    cmp "reference-$ch.pcm" "channel-$ch.pcm"
done
python3 -B - <<'PY'
from pathlib import Path
import hashlib, json, struct
rows = []
for channel in range(6):
    p = Path(f'channel-{channel}.pcm' if channel else 'hp-model.pcm').read_bytes()
    samples = struct.unpack('<30720i', p)
    rows.append(dict(channel=channel, sha256=hashlib.sha256(p).hexdigest(),
                     peak_L=max(map(abs,samples[0::2])), peak_R=max(map(abs,samples[1::2]))))
Path('channels.json').write_text(json.dumps(rows, indent=2) + '\n')
PY
