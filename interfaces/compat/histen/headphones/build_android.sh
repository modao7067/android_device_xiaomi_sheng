#!/bin/bash
# Independent Android-target ABI build. It does not run Soong or write another repo.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
top=${ANDROID_BUILD_TOP:-/root/sheng-pixelos/android}
: "${OUT_DIR:?set a new empty isolated output directory}"
mkdir -p "$OUT_DIR"; out=$(realpath "$OUT_DIR")
[[ -z $(ls -A "$out") ]] || { echo 'OUT_DIR must be empty' >&2; exit 1; }
tools="$top/prebuilts/clang/host/linux-x86/clang-r584948b/bin"
libc="$top/bionic/libc"
public=${HISTEN_ANDROID_SYSTEM:-$top/device/xiaomi/sheng/interfaces/compat/histen/effect/inputs/android-system}
crt=${HISTEN_CRTBEGIN:-$top/out-sheng-pixel-final-20261205-r2/soong/.intermediates/bionic/libc/crtbegin_dynamic/android_vendor_arm64_armv8-2a-dotprod_kryo/crtbegin_dynamic.o}
for f in "$public/lib64/libc.so" "$public/lib64/libm.so" "$public/lib64/libdl.so" "$crt"; do [[ -f $f ]] || { echo "missing build input: $f" >&2; exit 2; }; done
public=$(realpath "$public"); crt=$(realpath "$crt"); tools=$(realpath "$tools"); libc=$(realpath "$libc"); top=$(realpath "$top")
export TMPDIR="$out/tmp"; mkdir "$TMPDIR"
flags=(--target=aarch64-linux-android35 -mno-outline-atomics -std=gnu11 -O2 -Wall -Wextra -Werror -fPIC -nostdlibinc
 -isystem "$libc/include" -isystem "$libc/kernel/uapi/asm-arm64" -isystem "$libc/kernel/uapi" -isystem "$libc/kernel/android/uapi"
 -isystem "$top/hardware/libhardware/include_all" -isystem "$top/system/core/libcutils/include" -isystem "$top/system/media/audio/include")
link=(-nostdlib -fuse-ld=lld -L"$public/lib64" -Wl,-z,defs,-z,relro,-z,now,-z,max-page-size=16384,--build-id=sha1)
cd "$out"
"$tools/clang" "${flags[@]}" -fvisibility=hidden -shared -Wl,-soname,libsheng_histen_headphone_effect.so "${link[@]}" "$src/bridge/effect.c" "$src/bridge/transport.c" -lm -lc -o libsheng_histen_headphone_effect.so
"$tools/clang" "${flags[@]}" -fPIE -pie "$src/bridge/server.c" "${link[@]}" "$crt" -lc -o sheng-histen-hpd
"$tools/clang" "${flags[@]}" -fPIE -pie "$src/bridge/launcher.c" "${link[@]}" "$crt" -lc -o sheng-histen-hp-launcher
"$tools/llvm-readelf" -d libsheng_histen_headphone_effect.so > effect.dynamic
"$tools/llvm-readelf" -d sheng-histen-hpd > server.dynamic
sha256sum libsheng_histen_headphone_effect.so sheng-histen-hpd sheng-histen-hp-launcher > SHA256SUMS
if [[ ${BUILD_PROBE:-0} == 1 ]]; then
    "$tools/clang" "${flags[@]}" -fPIE -pie "${link[@]}" "$crt" "$src/bridge/test/probe.c" -ldl -lc -o insert-probe
fi
