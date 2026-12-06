#!/bin/bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
: "${OUT_DIR:?set an empty isolated OUT_DIR}" "${ANDROID_LIB64:?point to the offline Android public lib64 directory}"
mkdir -p "$OUT_DIR"; out=$(realpath "$OUT_DIR"); test -z "$(ls -A "$out")"
export TMPDIR="$out/tmp"; mkdir "$TMPDIR"
root=${ANDROID_BUILD_TOP:-/root/sheng-pixelos/android}
stock=$(realpath "${HISTEN_RUNTIME:-$src/../service/runtime}")
base=${CRT_ROOT:-$root/out-sheng-pixel-final-20261205-r2/soong/.intermediates/bionic/libc}
a=android_vendor_arm64_armv8-2a-dotprod_kryo
cc="$root/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang"
cd "$out"
python3 "$src/assets.py" tables sheng_histen_tables.s "$src/stock.sha256" "$src/scene-music.scalar" "$stock"/etc/audio/sws/*.prm
python3 "$src/assets.py" core libhisten_z.so "$src/stock.sha256" "$stock/lib/libhisten_z.so"
inc="$root/bionic/libc"
flags=(--target=aarch64-linux-android35 -std=c11 -O2 -Wall -Wextra -Werror -fstack-protector-strong -nostdlib -nostdlibinc -isystem "$inc/include" -isystem "$inc/kernel/uapi" -isystem "$inc/kernel/uapi/asm-arm64" -isystem "$inc/kernel/android/uapi" -Wl,-z,relro,-z,now,-z,noexecstack,-z,max-page-size=16384,-z,defs -L"$ANDROID_LIB64")
"$cc" "${flags[@]}" -fPIC -shared -Wl,-soname,libsheng_histen_direct.so "$src/direct.c" sheng_histen_tables.s ./libhisten_z.so '-Wl,--enable-new-dtags,-rpath,$ORIGIN' -Wl,--no-as-needed -lm -lc -o libsheng_histen_direct.so
"$cc" "${flags[@]}" -fPIE -pie "$base/crtbegin_dynamic/$a/crtbegin_dynamic.o" "$src/replay.c" -L. -lsheng_histen_direct -lc "$base/crtend_android/$a/crtend_android.o" -o replay
