#!/bin/bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$(mktemp -d "$here/out.XXXXXXXX")
echo "$out"
export TMPDIR="$out" OUT_DIR="$out"
exec > >(tee "$out/run.log") 2>&1
ulimit -c 0
top=${ANDROID_BUILD_TOP:-/root/sheng-pixelos/android}
reports=${1:?read-only donor reports root}
ref=$reports/viper-sheng-legacy-20261206/arm64-bionic
pub=$reports/oppo-audio-offline-20261206-101657/qemu-root
src="$here/../../driver"
pin=eb65772bb01ef9040f8be034bd9315460f31394c
[[ $(git -C "$src" rev-parse HEAD) == "$pin" ]]
git -C "$src" diff --quiet "$pin" -- src
cc=$top/prebuilts/clang/host/linux-x86/clang-r584948b
base=$top/out-sheng-pixel-final-20261205-r2/soong
crt=$base/.intermediates/bionic/libc
variant=android_vendor_arm64_armv8-2a-dotprod_kryo
sys=$base/ndk/sysroot
"$cc/bin/clang++" --target=aarch64-linux-android35 --sysroot="$sys" \
    -isystem "$sys/usr/include/aarch64-linux-android" -nostdinc++ \
    -isystem "$cc/android_libc++/ndk/aarch64/include/c++/v1" -isystem "$cc/include/c++/v1" \
    -I"$src/src" -I"$src/src/include" -std=gnu++17 -fPIE -pie -nostdlib \
    "$crt/crtbegin_dynamic/$variant/crtbegin_dynamic.o" "$here/replay.cpp" \
    -L"$pub/system/lib64" -ldl -lc "$crt/crtend_android/$variant/crtend_android.o" -o "$out/replay"
python3 -B "$here/verify.py" "$ref" "$pub" "$out"
