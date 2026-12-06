#!/usr/bin/env bash
# verify-speaker.sh OFFLINE_AUDIO_REPORT SPEAKER_ROUTE_REPORT NEW_OUT_DIR
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
input=$(realpath "$1"); route=$(realpath "$2"); mkdir "$3"; cd "$3"
exec > >(tee build.log) 2>&1
set -x
ulimit -c 0
mkdir tmp; export TMPDIR="$PWD/tmp"
top=${ANDROID_BUILD_TOP:-/root/sheng-pixelos/android}; system="$input/qemu-root/system"
tools="$top/prebuilts/clang/host/linux-x86/clang-r584948b/bin"; libc="$top/bionic/libc"
crt=${SHENG_CRT:-$top/out-sheng-pixel-final-20261205-r2/soong/.intermediates/bionic/libc/crtbegin_dynamic/android_arm64_armv8-2a-dotprod_kryo/crtbegin_dynamic.o}
flags=(--target=aarch64-linux-android35 -nostdlibinc -std=gnu11 -O2 -Wall -Wextra -Werror -fPIC
       -isystem "$libc/include" -isystem "$libc/kernel/uapi/asm-arm64" -isystem "$libc/kernel/uapi" -isystem "$libc/kernel/android/uapi"
       -isystem "$top/hardware/libhardware/include_all" -isystem "$top/system/core/libcutils/include" -isystem "$top/system/media/audio/include")
link=(-nostdlib -fuse-ld=lld -L"$system/lib64" -Wl,-z,defs,-z,relro,-z,now,-z,max-page-size=16384)
plugin=libsheng_oreality_speaker_effect.so
"$tools/clang" "${flags[@]}" -fvisibility=hidden -DSHENG_AUDIOX_DLOPEN -DSHENG_OREALITY_SPEAKER -shared -Wl,-soname,"$plugin" "${link[@]}" "$src/legacy_effect.c" "$src/oreality.c" -lc -ldl -o "$plugin"
"$tools/llvm-readelf" -h -d -l "$plugin" > elf.txt
"$tools/llvm-nm" -D --defined-only "$plugin"
"$tools/clang" "${flags[@]}" -pie "${link[@]}" "$crt" "$src/speaker-test.c" -ldl -lc -o harness
for fixture in full missing; do
  dir="$fixture/odm/etc/audio/audiox_param"; mkdir -p "$dir"; ln -s "$system" "$fixture/system"
  for level in {1..5}; do
    name="SPK_MUSIC_lvl$level.bin"
    if [[ $fixture == missing && $level == 5 ]]; then continue; fi
    ln -s "$route/assets/$name" "$dir/$name"
  done
  args=("$PWD/$plugin" "$route/input.pcm"); if [[ $fixture == missing ]]; then args+=(missing); fi
  timeout 90 qemu-aarch64 -L "$PWD/$fixture" -E "LD_LIBRARY_PATH=$input/libs/odm:$system/lib64" "$system/bin/linker64" "$PWD/harness" "${args[@]}"
done
python3 -B - "$route" <<'PY'
from pathlib import Path
from hashlib import sha256
import sys,json
route=Path(sys.argv[1]); sha=lambda data:sha256(data).hexdigest()
actual=Path('sequence.pcm').read_bytes(); assert actual[:3840]==bytes(3840)
pos=3840; rows=[]; stock=json.loads((route/'asset-smoke.json').read_text())
for level in range(1,6):
    ref=(route/f'lvl{level}.pcm').read_bytes(); data=actual[pos:pos+len(ref)]
    assert len(ref)==48000*8 and sha(ref)==stock[str(level)]['sha'] and data==ref,level
    rows.append(dict(level=level,frames=len(ref)//8,sha256=sha(data),unequal_bytes=0));pos+=len(ref)
assert pos==len(actual)
Path('comparison.json').write_text(json.dumps(rows,indent=2)+'\n')
PY
sha256sum "$plugin"
