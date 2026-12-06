#!/usr/bin/env bash
# Offline local build and replay. Argument: a completed mapping/replay.sh pcm directory.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
fixture=$(realpath -e "${1:?pass a verified PCM replay directory}")
domain=
if [[ -n ${2:-} ]]; then domain=$(realpath -e "$2"); fi
headphones=
if [[ -n ${3:-} ]]; then headphones=$(realpath -e "$3"); fi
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
tool=$top/prebuilts/clang/host/linux-x86/clang-r596125/bin
hdr=$top/bionic/libc
flags=(--target=aarch64-linux-android35 -std=gnu11 -mno-outline-atomics -O2 -Wall -Wextra -Werror -nostdlibinc -fPIC
       -isystem "$hdr/include" -isystem "$hdr/kernel/uapi/asm-arm64" -isystem "$hdr/kernel/uapi" -isystem "$hdr/kernel/android/uapi"
       -isystem "$top/hardware/libhardware/include_all" -isystem "$top/system/core/libcutils/include" -isystem "$top/system/media/audio/include")
link=(-nostdlib -fuse-ld=lld -Wl,-z,defs,-z,relro,-z,now,-z,max-page-size=16384,--build-id=sha1 -L"$odm" -L"$root/system/lib64")
lib=libsheng_oppo_spatializer.so
# Keep donor code mapped across handle release; late destructors can still refer to it.
cxx=$tool/../android_libc++/platform/aarch64/include/c++/v1
cxxflags=(-fno-exceptions -fno-rtti -fvisibility=hidden -nostdinc++ -isystem "$cxx" -isystem "$tool/../include/c++/v1"
          -isystem "$top/system/media/audio_utils/include" "${flags[@]/-std=gnu11/-std=gnu++20}")
"$tool/clang++" "${cxxflags[@]}" -c "$src/dry.cpp" -o dry.o
fastmath=$prior/soong/.intermediates/system/media/audio_utils/libaudioutils_fastmath/android_vendor_arm64_armv8-2a-dotprod_kryo_static/libaudioutils_fastmath.a
sha256sum "$fastmath"
"$tool/clang" "${flags[@]}" -fvisibility=hidden -shared -Wl,-z,nodelete,-soname,"$lib" "${link[@]}" "$src/effect.c" "$src/../pcm_stream.c" "$src/../speaker.c" "$src/../headphones/headphones.c" dry.o "$fastmath" -Wl,--exclude-libs,ALL,--gc-sections -lm -loplus_audiox -lc -o "$lib"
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

# Rebuild selected captures (the wide sweep retains hashes of its transient PCM).
if [[ -n $domain ]]; then
    echo "e83fa6f5c22548871622cccf730d24271e8cea95fbe5be9d2c33a82b37c98e22  $domain/pcm-results.json" | sha256sum -c -
    echo "014d31ca93eecf29c0451645f6de8ca7c45c1f48db2fc596710cee96d899c807  $domain/probe" | sha256sum -c -
    python3 -B - "$domain/pcm-results.json" > domain-cases.tsv <<'PY'
import json, sys
rows = [r for r in json.load(open(sys.argv[1])) if r['policy_step'] is not None]
assert len({(r['index'], r['bank'], r['policy_step']) for r in rows}) == 17*2*26
for r in rows:
    if r['index'] == r['policy_step'] % 17:
        print(r['index'], r['db'], r['bank'], r['sha256'])
PY
    runner=(qemu-aarch64 -L "$root" -E "LD_LIBRARY_PATH=$libs" "$root/system/bin/linker64")
    while read -r index db bank digest; do
        "${runner[@]}" "$domain/probe" 0x63f 6 3 "$index" "$db" "$bank" domain.pcm
        echo "$digest  domain.pcm" | sha256sum -c -
        "${runner[@]}" "$PWD/replay" "$PWD/$lib" domain.pcm 63f write 6 "$index" "$db" "$bank"
    done < domain-cases.tsv
    # Default 5.1 mixer carrying stereo at the observed nominal 1/25 setting.
    for bank in 0 1; do
        "${runner[@]}" "$domain/probe" 0x3f 2 3 1 -55.157894 "$bank" packed.pcm
        "${runner[@]}" "$PWD/replay" "$PWD/$lib" packed.pcm 3f write 2 1 -55.157894 "$bank"
    done
fi

# Reference PCM is captured through the unmodified c17 Bluetooth AIDL effect.
if [[ -n $headphones ]]; then
    echo "f1ae7c1a6130cbf05edfb1bf6d7301dc936b295a1d454f06deeb755c9054e8ba  $headphones/results.json" | sha256sum -c -
    python3 -B - "$headphones" > bluetooth-cases.tsv <<'PY'
import hashlib, json, sys
from pathlib import Path
folder = Path(sys.argv[1])
for row in json.loads((folder/'results.json').read_text())['rows']:
    device, mask = int(row['route'], 16), int(row['mask'], 16)
    cap = row['cap']
    pcm = folder / f'{device}-{mask}-{cap}.pcm'
    assert hashlib.sha256(pcm.read_bytes()).hexdigest() == row['sha256']
    print(pcm, format(mask, 'x'), device, cap, sep='\t')
PY
    while IFS=$'\t' read -r pcm mask device cap; do
        qemu-aarch64 -L "$root" -E "LD_LIBRARY_PATH=$libs" "$root/system/bin/linker64" \
            "$PWD/replay" "$PWD/$lib" "$pcm" "$mask" bt "$device" "$cap"
    done < bluetooth-cases.tsv
fi
