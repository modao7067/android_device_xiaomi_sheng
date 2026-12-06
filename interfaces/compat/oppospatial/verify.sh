#!/usr/bin/env bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
reports=${1:?pass the OPPO reports parent directory}
reports=$(realpath "$reports")
offline=$reports/oppo-audio-offline-20261206-101657
evidence=$reports/oppo-sheng-speaker-route-20261206
top=${ANDROID_BUILD_TOP:-/root/sheng-pixelos/android}
prior=${SHENG_BUILD:-$top/out-sheng-pixel-final-20261205-r2}
product=$prior/target/product/sheng
out=$(mktemp -d "$src/out.XXXXXXXX")
cd "$out"
exec > >(tee run.log) 2>&1
printf 'OUT_DIR=%s\n' "$out"
export OUT_DIR=$out TMPDIR=$out/tmp
ulimit -c 0
mkdir -p tmp root/odm/etc/spatializer
ln -s "$offline/qemu-root/system" root/system
ln -s "$offline/qemu-root/apex" root/apex
ln -s "$offline/libs/odm" root/odm/lib64
cp "$evidence"/review/spatial-assets/SPK_MOVIE_lvl*.bin "$evidence/assets/SPAT_AUDIOX_ROOMMODEL_MUSIC_SPK.bin" root/odm/etc/spatializer/
(cd root/odm && sha256sum -c "$src/inputs.sha256")
clang=$top/prebuilts/clang/host/linux-x86/clang-r584948b/bin
headers=$top/bionic/libc
flags=(--target=aarch64-linux-android35 -nostdlibinc -std=c11 -Wall -Wextra -Werror -O2 -fPIC
       -isystem "$headers/include" -isystem "$headers/kernel/uapi/asm-arm64"
       -isystem "$headers/kernel/uapi" -isystem "$headers/kernel/android/uapi")
crt=$prior/soong/.intermediates/bionic/libc/crtbegin_dynamic/android_arm64_armv8-2a-dotprod_kryo/crtbegin_dynamic.o
"$clang/clang" "${flags[@]}" -c "$src/speaker.c" -o speaker.o
"$clang/clang" "${flags[@]}" -c "$src/stream.c" -o stream.o
"$clang/clang" "${flags[@]}" -c "$src/pcm_stream.c" -o pcm_stream.o
"$clang/clang" "${flags[@]}" -c "$src/headphones/headphones.c" -o headphones.o
"$clang/llvm-ar" rcs libsheng_oppo_spatial_speaker.a speaker.o stream.o pcm_stream.o headphones.o
"$clang/clang" "${flags[@]}" -nostdlib -pie -fuse-ld=lld "$crt" "$src/compare.c" "$src/compare_stream.c" libsheng_oppo_spatial_speaker.a -Lroot/odm/lib64 -Lroot/system/lib64 -lOplusSpatializerAidl -loplus_audiox -lc -o compare
libs=$out/root/odm/lib64:$out/root/system/lib64:$product/system/lib64:$product/system/lib64/bootstrap:$product/vendor/lib64:$product/system_ext/lib64
"$clang/clang" "${flags[@]}" -nostdlib -pie -fuse-ld=lld "$crt" "$src/compare_pcm_stream.c" libsheng_oppo_spatial_speaker.a -Lroot/odm/lib64 -Lroot/system/lib64 -lOplusSpatializerAidl -loplus_audiox -lc -o compare_pcm_stream
qemu-aarch64 -L "$out/root" -E "LD_LIBRARY_PATH=$libs" "$out/root/system/bin/linker64" "$out/compare_pcm_stream" "$out/root/odm/etc/spatializer" > pcm-stream.log 2>&1 || { tail -20 pcm-stream.log; exit 1; }
grep -a '^PASS: 48 streams' pcm-stream.log
run() {
    qemu-aarch64 -L "$out/root" -E "LD_LIBRARY_PATH=$libs" "$out/root/system/bin/linker64" "$out/compare" "$@" 3> "$1-$2-$3.pcm" > "$1-$2-$3.log" 2>&1 || { tail -15 "$1-$2-$3.log"; return 1; }
    test "$(stat -c %s "$1-$2-$3.pcm")" = 92160
}
for index in {0..16}; do run "$index" 0 -1; done
for index in 0 4 8 12 15; do run "$index" 1 -1; done
for slot in {0..4}; do run 8 0 "$slot"; done
sha256sum -- *.pcm > outputs.sha256
python3 - "$src/verification.json" <<'PY'
import json, sys
from pathlib import Path
expected = json.loads(Path(sys.argv[1]).read_text())['outputs_sha256']
actual = {}
for row in Path('outputs.sha256').read_text().splitlines():
    digest, name = row.split()
    actual[Path(name).stem] = digest
if actual != expected:
    sys.exit('PCM digests differ from recorded OEM reference')
PY
printf 'PASS %d streams, 23040 exact S32 samples per stream\n' "$(wc -l < outputs.sha256)"

mkdir stream-tests
run_stream() {
    local base="stream-tests/$1-$2-$3-$4"
    qemu-aarch64 -L "$out/root" -E "LD_LIBRARY_PATH=$libs" "$out/root/system/bin/linker64" "$out/compare" "$@" 3> "$base.pcm" > "$base.log" 2>&1 || { tail -15 "$base.log"; return 1; }
    test "$(stat -c %s "$base.pcm")" = "$(( $4 * 8 ))"
    if (( $4 == 11520 )); then cmp "$base.pcm" "$1-$2-$3.pcm"; fi
    grep -a 'PASS stream frames=' "$base.log"
}
for n in 0 1 479 480 481 2057 11520; do run_stream 8 0 -1 "$n"; done
for slot in {0..4}; do run_stream 8 0 "$slot" 11520; done
run_stream 15 1 -1 4703
(cd stream-tests && sha256sum -- *.pcm > reference.sha256)
