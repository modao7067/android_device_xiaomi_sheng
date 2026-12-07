#!/usr/bin/env bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
reports=$(realpath "${1:?pass OPPO reports directory}")
donor=$reports/oppo-audio-offline-20261206-101657
root=$donor/qemu-root
top=${ANDROID_BUILD_TOP:-/root/sheng-pixelos/android}
prior=${SHENG_BUILD:-$top/out-sheng-pixel-final-20261205-r2}
product=$prior/target/product/sheng
clang=$top/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang
crt=$prior/soong/.intermediates/bionic/libc/crtbegin_dynamic/android_arm64_armv8-2a-dotprod_kryo/crtbegin_dynamic.o
headers=$top/bionic/libc
out=$(mktemp -d "$src/out.XXXXXXXX")
cd "$out"
export OUT_DIR="$out" TMPDIR="$out"
exec > >(tee run.log) 2>&1
( cd "$donor"; grep ' lib64/' "$src/../inputs.sha256" | sed 's# lib64/# libs/odm/#' | sha256sum -c - )
"$clang" --target=aarch64-linux-android35 -nostdlibinc -std=c11 -Wall -Wextra -Werror \
    -isystem "$headers/include" -isystem "$headers/kernel/uapi/asm-arm64" \
    -isystem "$headers/kernel/uapi" -isystem "$headers/kernel/android/uapi" \
    -nostdlib -pie -fuse-ld=lld "$crt" "$src/mask_probe.c" \
    -L"$donor/libs/odm" -L"$root/system/lib64" -lOplusSpatializerAidl -lc -o mask_probe
libs=$donor/libs/odm:$root/system/lib64:$product/system/lib64:$product/system/lib64/bootstrap:$product/vendor/lib64:$product/system_ext/lib64
qemu-aarch64 -L "$root" -E "LD_LIBRARY_PATH=$libs" "$root/system/bin/linker64" "$out/mask_probe"
