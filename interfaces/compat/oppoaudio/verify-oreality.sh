#!/usr/bin/env bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
input=$(realpath "${1:?input report required}")
mkdir "${2:?new OUT_DIR required}"
out=$(realpath "$2"); cd "$out"
exec > >(tee build-replay.log) 2>&1; set -x
ulimit -c 0; mkdir tmp; export TMPDIR="$PWD/tmp"
python3 -B "$src/extract.py" --profile oreality --input "$input" "$PWD/assets"
root="$input/qemu-root"; android=${ANDROID_BUILD_TOP:-/root/sheng-pixelos/android}
tools="$android/prebuilts/clang/host/linux-x86/clang-r584948b/bin"
crt=${SHENG_CRT:-$android/out-sheng-pixel-final-20261205-r2/soong/.intermediates/bionic/libc/crtbegin_dynamic/android_arm64_armv8-2a-dotprod_kryo/crtbegin_dynamic.o}
libc="$android/bionic/libc"; flags=(--target=aarch64-linux-android35 -std=c11 -O2 -Wall -Wextra -Werror -fPIC -isystem "$libc/include" -isystem "$libc/kernel/uapi/asm-arm64" -isystem "$libc/kernel/uapi" -isystem "$libc/kernel/android/uapi")
"$tools/clang" "${flags[@]}" -c "$src/oreality.c" -o oreality.o
"$tools/llvm-ar" rcs libsheng_oppo_oreality_core.a oreality.o
"$tools/clang" "${flags[@]}" -c "$src/oreality-replay.c" -o replay.o
"$tools/clang" --target=aarch64-linux-android35 -nostdlib -pie -fuse-ld=lld "$crt" replay.o libsheng_oppo_oreality_core.a -Lassets/libs/odm -L"$root/system/lib64" -loplus_audiox -lc -o replay
python3 -B - "$input/stereo" "$PWD/replay" "$root" <<'PY'
from pathlib import Path
import hashlib,random,struct,subprocess,sys
ref=Path(sys.argv[1]); replay=Path(sys.argv[2]); root=Path(sys.argv[3]); n=480*40; t=480*4+83
rng=random.Random(486); samples=[0]*(2*n)
for i in range(2*t,2*(n-8*480)): samples[i]=rng.randrange(-16384,16384)*2048
pcm=struct.pack('<%di'%len(samples),*samples)
Path('music-mix-input.pcm').write_bytes(pcm)
Path('music-mix-output.pcm').unlink(missing_ok=True)
p= subprocess.run(['qemu-aarch64','-L',str(root),'-E','LD_LIBRARY_PATH='+str(Path('assets/libs/odm').resolve())+':'+str(root/'system/lib64'),str(root/'system/bin/linker64'),str(replay),str(Path('assets/stereo/HP_MUSIC.bin').resolve()),str(Path('assets/data/SPAT_AUDIOX_ROOMMODEL_MUSIC.bin').resolve()),str(Path('music-mix-input.pcm').resolve()),str(Path('music-mix-output.pcm').resolve())],capture_output=True,check=True)
actual=Path('music-mix-output.pcm').read_bytes(); expected=(ref/'music-mix.pcm').read_bytes(); same=actual==expected
row={'bytes':len(actual),'sha256':hashlib.sha256(actual).hexdigest(),'baseline_sha256':hashlib.sha256(expected).hexdigest(),'byte_identical':same,'input':'same deterministic seed/frame as stereo/verify.py'}
Path('comparison.json').write_text(__import__('json').dumps(row,indent=2)+'\n')
if not same or len(actual)!=40*480*2*4: raise SystemExit('baseline PCM mismatch')
print('40 stereo blocks byte-identical to ordinary AudioX stereo baseline')
PY
