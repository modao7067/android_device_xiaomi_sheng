#!/usr/bin/env bash
# Offline local build and replay. Argument: a completed mapping/replay.sh pcm directory.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
fixture=$(realpath -e "${1:?pass a verified PCM replay directory}")
top=${ANDROID_BUILD_TOP:-$(realpath "$src/../../../../../../..")}
prior=${SHENG_BUILD:-$top/out-sheng-pixel-final-20261205-r2}
cd "$(mktemp -d "$src/out.XXXXXXXX")"
export OUT_DIR=$PWD TMPDIR=$PWD
ulimit -c 0
exec > >(tee run.log) 2>&1
set -x
root=$fixture/root
odm=$root/odm/lib64
(cd "$root/odm" && sha256sum -c "$src/../inputs.sha256")
echo "c9aada27bf513b6e02589c666b2365611a59d7f8e6be7ff1b8d9af6b5c881693  $fixture/pcm-results.json" | sha256sum -c -
tool=$top/prebuilts/clang/host/linux-x86/clang-r584948b/bin
hdr=$top/bionic/libc
flags=(--target=aarch64-linux-android35 -std=gnu11 -mno-outline-atomics -O2 -Wall -Wextra -Werror -nostdlibinc -fPIC
       -isystem "$hdr/include" -isystem "$hdr/kernel/uapi/asm-arm64" -isystem "$hdr/kernel/uapi" -isystem "$hdr/kernel/android/uapi"
       -isystem "$top/hardware/libhardware/include_all" -isystem "$top/system/core/libcutils/include" -isystem "$top/system/media/audio/include")
link=(-nostdlib -fuse-ld=lld -Wl,-z,defs,-z,relro,-z,now,-z,max-page-size=16384,--build-id=sha1 -L"$odm" -L"$root/system/lib64")
lib=libsheng_oppo_spatializer.so
# Keep donor code mapped across handle release; late destructors can still refer to it.
"$tool/clang" "${flags[@]}" -fvisibility=hidden -shared -Wl,-z,nodelete,-soname,"$lib" "${link[@]}" "$src/effect.c" "$src/../pcm_stream.c" "$src/../speaker.c" -loplus_audiox -lc -o "$lib"
"$tool/llvm-nm" -D --defined-only "$lib"
readelf -d "$lib"
crt=$prior/soong/.intermediates/bionic/libc/crtbegin_dynamic/android_arm64_armv8-2a-dotprod_kryo/crtbegin_dynamic.o
"$tool/clang" "${flags[@]}" -pie "${link[@]}" "$crt" "$src/replay.c" -ldl -lc -o replay
sha256sum "$lib" replay "$src/../"{speaker.c,speaker_pcm.h,pcm_stream.c,pcm_stream.h} > SHA256SUMS
p=$prior/target/product/sheng
libs=$odm:$root/system/lib64:$p/system/lib64:$p/system/lib64/bootstrap:$p/vendor/lib64:$p/system_ext/lib64
python3 -B - "$fixture" <<'PY'
import json,hashlib,sys
from pathlib import Path
base=Path(sys.argv[1])
for row in json.loads((base/'pcm-results.json').read_text()):
    if row['check']!='donor-stereo-bit-compare':continue
    name='{mask:x}-cap{cap}-out3-index{index}-db{db}.pcm'.format(**(row|{'mask':int(row['mask'],16)}))
    assert hashlib.sha256((base/name).read_bytes()).hexdigest()==row['sha256'],name
PY
run_replay() {
    local mask=$1 cap=$2 index=$3 db=$4 mode=$5
    qemu-aarch64 -L "$root" -E "LD_LIBRARY_PATH=$libs" "$root/system/bin/linker64" "$PWD/replay" "$PWD/$lib" \
        "$fixture/$mask-cap$cap-out3-index$index-db$db.pcm" "$mask" "$mode" "$cap" "$index" "$db"
}
for mask in 3 3f 63f 2d63f; do
    case $mask in 3) width=2;; 3f) width=6;; 63f) width=8;; 2d63f) width=12;; esac
    for cap in 2 4 6 8 12; do
        run_replay "$mask" "$cap" 8 -9 write
    done
    for mode in add inplace; do
        run_replay "$mask" "$width" 8 -9 "$mode"
    done
done
run_replay 63f 6 0 -18 write
run_replay 63f 6 16 0 write
